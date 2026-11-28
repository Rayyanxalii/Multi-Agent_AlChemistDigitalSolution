"""Data shapes used across the app.

Every agent's output is a Pydantic model. The LLM must return JSON matching
the model, and Pydantic rejects anything missing, mistyped or too long. That
is the "JSON schema enforcement" that keeps agents from returning loose text.
"""

from typing import Literal

from pydantic import BaseModel, Field, HttpUrl

SearchIntent = Literal["Informational", "Commercial", "News Analysis"]
SummaryMode = Literal["english", "roman_urdu", "bilingual"]
ArticleStatus = Literal["draft", "approved", "published"]


# ---------- API input ----------

class GenerateRequest(BaseModel):
    topic: str = Field(min_length=3, max_length=200)
    # Optional: when empty, the Researcher picks the primary keyword itself.
    target_keyword: str | None = Field(default=None, max_length=100)
    target_audience: str = Field(default="General readers", max_length=200)
    tone: str = Field(default="Clear, friendly and authoritative", max_length=100)
    summary_mode: SummaryMode = "english"
    reference_urls: list[HttpUrl] = Field(default_factory=list, max_length=3)


class StatusUpdate(BaseModel):
    status: ArticleStatus


class ContentUpdate(BaseModel):
    content_markdown: str = Field(min_length=1)


# ---------- Agent 1: Researcher ----------

class KeyFact(BaseModel):
    fact: str
    # Where the fact comes from: a reference URL, or "general knowledge".
    source: str


class ResearchBrief(BaseModel):
    search_intent: SearchIntent
    intent_reasoning: str
    primary_keyword: str
    secondary_keywords: list[str] = Field(min_length=3, max_length=10)
    audience_pain_points: list[str] = Field(min_length=2)
    key_angles: list[str] = Field(min_length=3)
    key_facts: list[KeyFact] = Field(min_length=4)
    content_gaps: list[str] = Field(default_factory=list)
    # Facts the writer must NOT state as certain (avoid hallucinated numbers).
    claims_to_avoid: list[str] = Field(default_factory=list)


# ---------- Agent 2: Outliner ----------

class OutlineSection(BaseModel):
    h2: str
    h3s: list[str] = Field(default_factory=list)
    key_points: list[str] = Field(min_length=1)


class FAQItem(BaseModel):
    question: str


class SEOOutline(BaseModel):
    h1: str
    # The brief says "under 60" and "under 155" characters, read strictly as
    # less-than. Enforced here so a too-long reply is rejected and fixed.
    meta_title: str = Field(max_length=59)
    meta_description: str = Field(min_length=70, max_length=154)
    url_slug: str
    sections: list[OutlineSection] = Field(min_length=4, max_length=10)
    faq: list[FAQItem] = Field(min_length=3, max_length=6)


# ---------- Agent 3: Writer ----------

class ArticleDraft(BaseModel):
    content_markdown: str = Field(min_length=500)
    bilingual_summary: str = Field(min_length=50)


# ---------- Agent 4: Critic ----------

class RubricScores(BaseModel):
    # Max points per category add up to 100.
    keyword_placement: int = Field(ge=0, le=20)
    readability: int = Field(ge=0, le=20)
    factual_consistency: int = Field(ge=0, le=30)
    structure_and_formatting: int = Field(ge=0, le=15)
    zero_fluff: int = Field(ge=0, le=15)

    def total(self) -> int:
        return (
            self.keyword_placement
            + self.readability
            + self.factual_consistency
            + self.structure_and_formatting
            + self.zero_fluff
        )


class Critique(BaseModel):
    scores: RubricScores
    strengths: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    unsupported_claims: list[str] = Field(default_factory=list)
    revision_instructions: list[str] = Field(default_factory=list)

    @property
    def quality_score(self) -> int:
        # Computed from the rubric instead of trusting a separate LLM number,
        # so the total always matches the category scores.
        return self.scores.total()
