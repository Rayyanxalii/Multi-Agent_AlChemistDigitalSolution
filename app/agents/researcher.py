"""Agent 1: Topic & SERP Intent Researcher.

Turns a topic (and optional reference pages) into a structured research
brief. Everything later agents write must trace back to this brief.
"""

from app.agents.base import AgentResult
from app.llm import call_json
from app.schemas import GenerateRequest, ResearchBrief
from app.tools.web_fetch import FetchedPage

SYSTEM_PROMPT = """You are a senior SEO research analyst at a digital media company.
Your job is to produce a factual research brief that a writer will use as their ONLY source.

Search intent definitions (pick exactly one):
- "Informational": the reader wants to learn or understand something (how, what, why, guides).
- "Commercial": the reader is comparing or evaluating products/services before buying (best, vs, review, pricing).
- "News Analysis": the reader wants context on a recent event, trend or announcement.

Rules:
- If a target keyword is given, use it EXACTLY as primary_keyword. Otherwise choose the short phrase people most likely type into Google: usually 2-5 words, never the whole topic sentence (e.g. topic "How to start freelancing as a graphic designer in Pakistan" -> "graphic design freelancing Pakistan").
- secondary_keywords: 4-8 realistic related search phrases (long-tail variations, questions, synonyms).
- key_facts: 6-12 specific, checkable facts. When reference material is provided, prefer facts from it and set "source" to that URL. Otherwise set "source" to "general knowledge".
- Never invent statistics, prices, dates, quotes or study names. If you are not certain of a number, state the fact qualitatively instead.
- claims_to_avoid: list tempting claims the writer must NOT make because they are uncertain, outdated or unverifiable.
- key_angles: the distinct angles a strong article should cover, ordered by importance to the reader.
- content_gaps: what typical articles on this topic miss that we can cover better.
Write concisely. No marketing language."""


def _format_references(pages: list[FetchedPage]) -> str:
    usable = [page for page in pages if page.ok]
    if not usable:
        return "No reference material provided. Use well-established general knowledge only."
    blocks = [
        f"--- SOURCE: {page.url}\nTITLE: {page.title}\n{page.text}\n--- END SOURCE"
        for page in usable
    ]
    return "Reference material (prefer these facts and cite the URL as source):\n\n" + "\n\n".join(blocks)


class ResearcherAgent:
    name = "researcher"

    def run(self, request: GenerateRequest, pages: list[FetchedPage]) -> AgentResult[ResearchBrief]:
        user_prompt = (
            f"Topic: {request.topic}\n"
            f"Target keyword: {request.target_keyword or '(not given - choose one)'}\n"
            f"Target audience: {request.target_audience}\n"
            f"Tone: {request.tone}\n\n"
            f"{_format_references(pages)}\n\n"
            "Produce the research brief as JSON."
        )
        brief, usage = call_json(SYSTEM_PROMPT, user_prompt, ResearchBrief, temperature=0.2)
        return AgentResult(brief, usage)
