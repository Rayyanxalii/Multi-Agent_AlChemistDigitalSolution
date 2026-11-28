"""Agent 3: Long-Form Editorial Writer.

Writes the full article from the outline, using only the research brief's
facts. On a revision pass it also receives the Critic's feedback.

Unlike the other agents it returns plain text split by markers instead of
JSON: a 1,500-word Markdown article inside a JSON string often breaks on
quotes and newlines (see decision.md).
"""

from pydantic import ValidationError

from app.agents.base import AgentResult
from app.llm import LLMError, Usage, call_text
from app.schemas import ArticleDraft, Critique, GenerateRequest, ResearchBrief, SEOOutline
from app.tools.text_metrics import AI_CLICHES

ARTICLE_MARKER = "===ARTICLE==="
SUMMARY_MARKER = "===SUMMARY==="
MAX_ATTEMPTS = 2

SUMMARY_INSTRUCTIONS = {
    "english": "Write a 3-4 sentence summary in English.",
    "roman_urdu": (
        "Write a 3-4 sentence summary in Roman Urdu (Urdu written in English letters, "
        "e.g. 'Yeh article batata hai ke...'). Do not use Urdu script. Keep technical terms in English."
    ),
    "bilingual": (
        "Write two short paragraphs: first a 2-3 sentence summary starting with '**English:**', "
        "then the same summary in Roman Urdu (Urdu in English letters, no Urdu script) starting with '**Roman Urdu:**'."
    ),
}

SYSTEM_PROMPT = f"""You are an experienced magazine editor-writer. You write original, engaging, human-sounding long-form articles.

Hard rules:
1. Follow the outline exactly: one H1 (# ), the given H2s (## ) and H3s (### ) in order.
2. Length: 1,200-1,600 words for the article body.
3. Facts: use ONLY facts from the research brief. Do not invent statistics, prices, dates, names, studies or quotes. Never make any claim listed in "claims_to_avoid". When a detail is uncertain, describe it qualitatively.
4. SEO: the primary keyword appears in the H1, within the first 100 words, and in at least one H2. Use secondary keywords naturally, never stuffed.
5. Style: plain English a 14-year-old can follow (Flesch reading ease 50-70). Average sentence under 18 words; split long sentences. Prefer everyday words and explain any technical term in a few words. Short paragraphs (2-4 sentences), concrete examples, active voice. Use bullet or numbered lists where they help scanning. Bold sparingly.
6. Banned phrases (never use): {", ".join(f'"{phrase}"' for phrase in AI_CLICHES)}.
7. No filler: every paragraph must teach, show or decide something. No "In this article we will..." openings.
8. After the last outline section, add "## Frequently Asked Questions" with each FAQ question as an H3 (### ) followed by a direct 2-3 sentence answer.
9. Output clean Markdown only: no HTML, no code fences around the article, no notes to the editor.

Output format (exactly):
{ARTICLE_MARKER}
<the full Markdown article>
{SUMMARY_MARKER}
<the summary>"""


def _parse(text: str) -> ArticleDraft:
    if ARTICLE_MARKER not in text or SUMMARY_MARKER not in text:
        raise ValueError("The reply is missing the ===ARTICLE=== / ===SUMMARY=== markers.")
    after_article = text.split(ARTICLE_MARKER, 1)[1]
    article, summary = after_article.split(SUMMARY_MARKER, 1)
    return ArticleDraft(content_markdown=article.strip(), bilingual_summary=summary.strip())


class WriterAgent:
    name = "writer"

    def run(
        self,
        request: GenerateRequest,
        brief: ResearchBrief,
        outline: SEOOutline,
        keyword: str,
        previous_draft: ArticleDraft | None = None,
        critique: Critique | None = None,
    ) -> AgentResult[ArticleDraft]:
        prompt = (
            f"Primary keyword: {keyword}\n"
            f"Target audience: {request.target_audience}\n"
            f"Tone: {request.tone}\n"
            f"Search intent: {brief.search_intent}\n\n"
            f"Research brief (your ONLY source of facts):\n{brief.model_dump_json(indent=2)}\n\n"
            f"Outline to follow:\n{outline.model_dump_json(indent=2)}\n\n"
            f"Summary: {SUMMARY_INSTRUCTIONS[request.summary_mode]}\n"
        )
        if previous_draft and critique:
            prompt += (
                "\nREVISION PASS. An editor reviewed your previous draft. Rewrite the FULL article, "
                "fixing every issue below while keeping what already works. Do NOT shorten it: "
                "keep at least as many words and every section of the previous draft, and keep "
                "following all the hard rules above.\n"
                f"Issues:\n{_bullets(critique.issues)}\n"
                f"Unsupported claims to remove or soften:\n{_bullets(critique.unsupported_claims)}\n"
                f"Revision instructions:\n{_bullets(_body_only(critique.revision_instructions))}\n\n"
                f"Previous draft:\n{previous_draft.content_markdown}\n"
            )

        total = Usage()
        last_problem = ""
        for _ in range(MAX_ATTEMPTS):
            # Headroom: reasoning models count their "thinking" in this budget too.
            text, usage = call_text(SYSTEM_PROMPT, prompt, temperature=0.7, max_tokens=8000)
            total.input_tokens += usage.input_tokens
            total.output_tokens += usage.output_tokens
            total.latency_ms += usage.latency_ms
            try:
                return AgentResult(_parse(text), total)
            except (ValueError, ValidationError) as error:
                last_problem = str(error)
        raise LLMError(f"Writer could not produce a usable draft: {last_problem}")


def _body_only(instructions: list[str]) -> list[str]:
    # The Writer can't change the meta title/description (the Outliner owns
    # them), and the Critic sometimes asks anyway; drop those instructions.
    blocked = ("meta title", "meta description", "meta_title", "meta_description")
    return [item for item in instructions if not any(word in item.lower() for word in blocked)]


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) or "- (none)"
