"""REST endpoints under /api."""

import json
from collections.abc import Iterator
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.db import repository as db
from app.pipeline.graph import run_pipeline
from app.schemas import ContentUpdate, GenerateRequest, StatusUpdate

router = APIRouter(prefix="/api")


def _to_sse(events: Iterator[dict]) -> Iterator[str]:
    # Server-Sent Events format: "data: <json>" followed by a blank line.
    for event in events:
        yield f"data: {json.dumps(event)}\n\n"


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.post("/generate")
def generate(request: GenerateRequest) -> StreamingResponse:
    """Create the article row, then stream live progress while agents run.

    Event types: agent_started, tool, agent_finished, complete, error.
    """
    # Created before streaming so a database problem returns a normal error
    # response instead of a broken stream.
    article = db.create_article(
        request.topic,
        request.target_keyword or request.topic,
        target_audience=request.target_audience,
        tone=request.tone,
        summary_mode=request.summary_mode,
    )

    def stream() -> Iterator[dict]:
        yield {"type": "created", "article_id": article["id"]}
        yield from run_pipeline(article["id"], request)

    return StreamingResponse(
        _to_sse(stream()),
        media_type="text/event-stream",
        # Stop proxies (Render, Nginx) from buffering, so events arrive live.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/articles")
def list_articles() -> list[dict]:
    return db.list_articles()


@router.get("/articles/{article_id}")
def get_article(article_id: UUID) -> dict:
    article = db.get_article(str(article_id))
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return article


@router.patch("/articles/{article_id}/status")
def update_status(article_id: UUID, body: StatusUpdate) -> dict:
    _ensure_exists(article_id)
    return db.update_article_status(str(article_id), body.status)


@router.patch("/articles/{article_id}")
def update_content(article_id: UUID, body: ContentUpdate) -> dict:
    """Save the editor's changes to the Markdown article."""
    _ensure_exists(article_id)
    return db.update_article(str(article_id), {"content_markdown": body.content_markdown})


def _ensure_exists(article_id: UUID) -> None:
    if db.get_article(str(article_id)) is None:
        raise HTTPException(status_code=404, detail="Article not found")
