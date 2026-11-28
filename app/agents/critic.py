"""Agent 4: Editorial Quality & SEO Critic.

Scores the draft against a fixed rubric (0-100). It receives measured
metrics from the text_metrics tool so its judgement starts from facts, and
its feedback is specific enough for the Writer to act on.
"""

import json

from app.agents.base import AgentResult
from app.llm import call_json
from app.schemas import ArticleDraft, Critique, ResearchBrief, SEOOutline
from app.tools.text_metrics import TextMetrics

SYSTEM_PROMPT = """You are a strict senior editor and SEO auditor. You decide whether an article is ready to publish.
Score the draft with this rubric. Be strict: a decent first draft usually lands between 65 and 85.

1. keyword_placement (0-20): primary keyword in H1, first 100 words, at least one H2, meta title and meta description; density roughly 0.5%-2.5%; secondary keywords used naturally. Deduct 4 for each missing placement and for stuffing.
2. readability (0-20): Flesch reading ease 50-70 is ideal for general audiences; average sentence length under 20 words; short paragraphs; lists where useful. Deduct for walls of text and jargon left unexplained.
3. factual_consistency (0-30): every specific claim (numbers, dates, names, cause-effect statements) must be supported by the research brief's key_facts. Any claim from claims_to_avoid is a serious error. Deduct 5 per unsupported claim and list each one in unsupported_claims.
4. structure_and_formatting (0-15): follows the outline's H1/H2/H3 order; exactly one H1; FAQ section present answering the planned questions; 1,000+ words (deduct 8 if under 1,000); clean Markdown.
5. zero_fluff (0-15): deduct 3 for each cliche found; deduct for filler intros, repetition, vague generalities and padding.

Feedback rules:
- issues: concrete problems, each pointing to where it happens (quote a short phrase or name the section).
- revision_instructions: specific, actionable edits the writer can apply directly to the ARTICLE BODY (e.g. "Add the primary keyword to the H2 'Choosing a plan'"). The writer cannot change the meta title or meta description, so never ask for that (still score them under keyword_placement). Give at least 3 when any category lost points.
- strengths: what must be kept in a revision.
Use the measured metrics as ground truth for counts and placements; do not recount yourself."""


class CriticAgent:
    name = "critic"

    def run(
        self,
        brief: ResearchBrief,
        outline: SEOOutline,
        draft: ArticleDraft,
        metrics: TextMetrics,
    ) -> AgentResult[Critique]:
        user_prompt = (
            f"Measured metrics (computed by code, treat as facts):\n{json.dumps(metrics.as_dict(), indent=2)}\n\n"
            f"Research brief:\n{brief.model_dump_json(indent=2)}\n\n"
            f"Planned outline and metadata:\n{outline.model_dump_json(indent=2)}\n\n"
            f"Draft article:\n{draft.content_markdown}\n\n"
            "Return your audit as JSON."
        )
        critique, usage = call_json(SYSTEM_PROMPT, user_prompt, Critique, temperature=0.1)
        return AgentResult(critique, usage)
