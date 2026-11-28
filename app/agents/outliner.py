"""Agent 2: SEO & Narrative Outliner.

Turns the research brief into the article's skeleton (H1/H2/H3), SEO
metadata and FAQ questions. It plans; it does not write prose.
"""

from app.agents.base import AgentResult
from app.llm import call_json
from app.schemas import GenerateRequest, ResearchBrief, SEOOutline

SYSTEM_PROMPT = """You are an SEO content strategist who plans articles readers actually finish.
Build a reader-first outline from the research brief. You plan structure only; you do not write the article.

Rules:
- h1: compelling, specific, contains the primary keyword naturally.
- meta_title: UNDER 60 characters (59 at most); aim for about 50. Primary keyword near the start. No clickbait.
- meta_description: one or two short sentences, between 120 and 154 characters (under 155); aim for about 135 (roughly 20 words). Include the primary keyword and a clear reader benefit.
- url_slug: lowercase, hyphen-separated, 3-6 words, contains the primary keyword.
- sections: 5-8 H2 sections in a logical order that answers the reader's question step by step.
  The first H2 should deliver value immediately (no generic "Introduction" heading).
  At least one H2 contains the primary keyword or a close variant.
  Use H3s only where a section genuinely has sub-parts.
  key_points: 2-4 bullet notes per section saying what to cover, each traceable to the brief's facts or angles.
- Do NOT add an FAQ section to "sections"; put questions in "faq" instead.
- faq: 3-5 real questions people search for, phrased the way they would type them. Use secondary keywords where natural.
- Match the search intent: Informational = explain and teach; Commercial = compare and help decide; News Analysis = context, impact, what's next."""


class OutlinerAgent:
    name = "outliner"

    def run(self, request: GenerateRequest, brief: ResearchBrief) -> AgentResult[SEOOutline]:
        user_prompt = (
            f"Topic: {request.topic}\n"
            f"Target audience: {request.target_audience}\n"
            f"Tone: {request.tone}\n\n"
            f"Research brief (JSON):\n{brief.model_dump_json(indent=2)}\n\n"
            "Produce the outline as JSON."
        )
        outline, usage = call_json(SYSTEM_PROMPT, user_prompt, SEOOutline, temperature=0.4)
        return AgentResult(outline, usage)
