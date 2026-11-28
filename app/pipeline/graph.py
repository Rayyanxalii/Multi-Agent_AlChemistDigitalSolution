"""The 4-agent pipeline, built as a LangGraph state graph.

    START -> researcher -> outliner -> writer -> critic --(score >= 80)--> END
                                         ^          |
                                         +----------+  (score < 80, only once)

Each node runs one agent, saves its output to Supabase, logs tokens/latency
to agent_runs, and emits progress events that the API streams to the browser.
"""

import logging
import time
from collections.abc import Iterator
from typing import Any, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from app.agents.critic import CriticAgent
from app.agents.outliner import OutlinerAgent
from app.agents.researcher import ResearcherAgent
from app.agents.writer import WriterAgent
from app.config import ConfigError, get_settings
from app.db import repository as db
from app.llm import LLMError, Usage
from app.schemas import ArticleDraft, Critique, GenerateRequest, ResearchBrief, SEOOutline
from app.tools import text_metrics
from app.tools.web_fetch import fetch_pages

logger = logging.getLogger(__name__)

# The UI shows these four stages: Researching -> Outlining -> Drafting -> Reviewing.
STAGES = {"researcher": "researching", "outliner": "outlining", "writer": "drafting", "critic": "reviewing"}


class PipelineState(TypedDict, total=False):
    article_id: str
    request: GenerateRequest
    keyword: str
    brief: ResearchBrief
    outline: SEOOutline
    draft: ArticleDraft
    critique: Critique
    quality_score: int
    revision_count: int
    # Kept during a revision so we can fall back if the rewrite scores lower.
    original_draft: ArticleDraft
    original_score: int


# ---------- helpers ----------

def _emit_started(agent: str, run_pass: int) -> None:
    get_stream_writer()(
        {"type": "agent_started", "agent": agent, "stage": STAGES[agent], "pass": run_pass}
    )


def _finish(state: PipelineState, agent: str, run_pass: int, usage: Usage,
            critic_feedback: dict | None = None, **details: Any) -> None:
    """Log the run to agent_runs and tell the browser this agent is done."""
    agent_name = agent if run_pass == 1 else f"{agent}_revision"
    db.log_agent_run(
        state["article_id"], agent_name,
        usage.input_tokens, usage.output_tokens, usage.latency_ms, critic_feedback,
    )
    get_stream_writer()({
        "type": "agent_finished",
        "agent": agent,
        "stage": STAGES[agent],
        "pass": run_pass,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "latency_ms": usage.latency_ms,
        **details,
    })


# ---------- nodes (one per agent) ----------

def research_node(state: PipelineState) -> dict:
    request = state["request"]
    _emit_started("researcher", 1)

    pages = fetch_pages([str(url) for url in request.reference_urls])
    if pages:
        fetched = sum(page.ok for page in pages)
        get_stream_writer()({
            "type": "tool", "agent": "researcher",
            "message": f"Fetched {fetched} of {len(pages)} reference URL(s)",
        })

    result = ResearcherAgent().run(request, pages)
    brief = result.output
    keyword = request.target_keyword or brief.primary_keyword

    db.update_article(state["article_id"], {
        "target_keyword": keyword,
        "search_intent": brief.search_intent,
        "research_brief_json": {
            **brief.model_dump(),
            # Kept so the editor can see which reference URLs actually worked.
            "sources": [
                {"url": page.url, "ok": page.ok, "title": page.title, "error": page.error}
                for page in pages
            ],
        },
    })
    _finish(state, "researcher", 1, result.usage,
            search_intent=brief.search_intent, primary_keyword=keyword)
    return {"brief": brief, "keyword": keyword}


def outline_node(state: PipelineState) -> dict:
    _emit_started("outliner", 1)
    result = OutlinerAgent().run(state["request"], state["brief"])
    outline = result.output

    db.update_article(state["article_id"], {
        "meta_title": outline.meta_title,
        "meta_description": outline.meta_description,
        "outline_json": outline.model_dump(),
    })
    _finish(state, "outliner", 1, result.usage,
            sections=len(outline.sections), meta_title=outline.meta_title)
    return {"outline": outline}


def write_node(state: PipelineState) -> dict:
    # A critique in the state means we are here because of the revision loop.
    is_revision = "critique" in state
    revision_count = state.get("revision_count", 0) + (1 if is_revision else 0)
    run_pass = revision_count + 1
    _emit_started("writer", run_pass)

    result = WriterAgent().run(
        state["request"], state["brief"], state["outline"], state["keyword"],
        previous_draft=state.get("draft") if is_revision else None,
        critique=state.get("critique") if is_revision else None,
    )
    draft = result.output

    db.update_article(state["article_id"], {
        "content_markdown": draft.content_markdown,
        "bilingual_summary": draft.bilingual_summary,
    })
    word_count = len(draft.content_markdown.split())
    _finish(state, "writer", run_pass, result.usage, word_count=word_count)
    update = {"draft": draft, "revision_count": revision_count}
    if is_revision:
        update["original_draft"] = state["draft"]
        update["original_score"] = state["quality_score"]
    return update


def critic_node(state: PipelineState) -> dict:
    run_pass = state.get("revision_count", 0) + 1
    _emit_started("critic", run_pass)

    outline = state["outline"]
    metrics = text_metrics.analyze(
        state["draft"].content_markdown, state["keyword"],
        outline.meta_title, outline.meta_description,
    )
    result = CriticAgent().run(state["brief"], outline, state["draft"], metrics)
    critique = result.output
    score = critique.quality_score

    settings = get_settings()
    will_revise = score < settings.quality_threshold and state.get("revision_count", 0) < settings.max_revisions

    # Safety net: in testing, a rewrite once scored lower than the original
    # (96 -> 86). The editor should get the better of the two versions.
    original_draft = state.get("original_draft")
    kept_original = original_draft is not None and score < state["original_score"]
    if kept_original:
        db.update_article(state["article_id"], {
            "content_markdown": original_draft.content_markdown,
            "bilingual_summary": original_draft.bilingual_summary,
            "quality_score": state["original_score"],
        })
    else:
        db.update_article(state["article_id"], {"quality_score": score})

    _finish(
        state, "critic", run_pass, result.usage,
        critic_feedback={
            **critique.model_dump(),
            "quality_score": score,
            "pass": run_pass,
            "revision_triggered": will_revise,
            "kept_original": kept_original,
            "metrics": metrics.as_dict(),
        },
        quality_score=score, will_revise=will_revise, kept_original=kept_original,
    )
    if kept_original:
        return {"critique": critique, "quality_score": state["original_score"], "draft": original_draft}
    return {"critique": critique, "quality_score": score}


def route_after_review(state: PipelineState) -> str:
    """The self-correction rule: below the threshold gets ONE rewrite."""
    settings = get_settings()
    needs_work = state["quality_score"] < settings.quality_threshold
    can_revise = state.get("revision_count", 0) < settings.max_revisions
    return "writer" if needs_work and can_revise else END


def build_graph():
    graph = StateGraph(PipelineState)
    graph.add_node("researcher", research_node)
    graph.add_node("outliner", outline_node)
    graph.add_node("writer", write_node)
    graph.add_node("critic", critic_node)

    graph.add_edge(START, "researcher")
    graph.add_edge("researcher", "outliner")
    graph.add_edge("outliner", "writer")
    graph.add_edge("writer", "critic")
    graph.add_conditional_edges("critic", route_after_review, {"writer": "writer", END: END})
    return graph.compile()


PIPELINE = build_graph()


def run_pipeline(article_id: str, request: GenerateRequest) -> Iterator[dict]:
    """Run all agents and yield progress events. Never raises: failures are
    reported as an "error" event so the browser can show them."""
    started = time.perf_counter()
    final_state: dict = {}
    try:
        initial: PipelineState = {"article_id": article_id, "request": request, "revision_count": 0}
        for mode, chunk in PIPELINE.stream(initial, stream_mode=["custom", "values"]):
            if mode == "custom":
                yield chunk
            else:
                final_state = chunk
    except (LLMError, db.DatabaseError, ConfigError) as error:
        yield {"type": "error", "article_id": article_id, "message": str(error)}
        return
    except Exception as error:  # unexpected bug: log full details, show a short message
        logger.exception("Pipeline crashed for article %s", article_id)
        yield {"type": "error", "article_id": article_id, "message": f"Unexpected error: {error}"}
        return

    yield {
        "type": "complete",
        "article_id": article_id,
        "quality_score": final_state.get("quality_score"),
        "revisions": final_state.get("revision_count", 0),
        "total_ms": int((time.perf_counter() - started) * 1000),
    }
