"""All reads and writes to Supabase live here.

The rest of the app calls these small functions instead of talking to
Supabase directly, so table/column names are only written in one place.
"""

from functools import lru_cache
from typing import Any

from postgrest.exceptions import APIError
from supabase import Client, create_client

from app.config import get_settings

ARTICLES = "articles"
AGENT_RUNS = "agent_runs"
ALLOWED_STATUSES = ("draft", "approved", "published")

# The list view doesn't need the full article body, which can be large.
ARTICLE_SUMMARY_COLUMNS = (
    "id, topic, target_keyword, search_intent, meta_title, quality_score, status, created_at"
)


class DatabaseError(Exception):
    """Raised when a Supabase call fails, with a readable message."""


@lru_cache
def get_client() -> Client:
    settings = get_settings()
    return create_client(settings.supabase_url, settings.supabase_key)


def _run(query, action: str) -> list[dict[str, Any]]:
    """Execute a query and turn low-level errors into one clear error type."""
    try:
        return query.execute().data or []
    except APIError as error:
        raise DatabaseError(f"Could not {action}: {error.message}") from error
    except Exception as error:  # network problems, bad URL, etc.
        raise DatabaseError(f"Could not {action}: {error}") from error


# ---------- articles ----------

def create_article(topic: str, target_keyword: str, **extra_fields: Any) -> dict[str, Any]:
    """extra_fields: optional columns known at start (audience, tone, summary_mode)."""
    rows = _run(
        get_client()
        .table(ARTICLES)
        .insert({"topic": topic, "target_keyword": target_keyword, **extra_fields}),
        "create article",
    )
    return rows[0]


def update_article(article_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    rows = _run(
        get_client().table(ARTICLES).update(fields).eq("id", article_id),
        "update article",
    )
    if not rows:
        raise DatabaseError(f"Article {article_id} not found")
    return rows[0]


def update_article_status(article_id: str, status: str) -> dict[str, Any]:
    # Checked here too so the API can return a clean error before hitting the DB.
    if status not in ALLOWED_STATUSES:
        raise ValueError(f"Status must be one of {ALLOWED_STATUSES}, got '{status}'")
    return update_article(article_id, {"status": status})


def list_articles(limit: int = 50) -> list[dict[str, Any]]:
    return _run(
        get_client()
        .table(ARTICLES)
        .select(ARTICLE_SUMMARY_COLUMNS)
        .order("created_at", desc=True)
        .limit(limit),
        "list articles",
    )


def get_article(article_id: str) -> dict[str, Any] | None:
    """Return one article with its agent runs (oldest first), or None."""
    articles = _run(
        get_client().table(ARTICLES).select("*").eq("id", article_id).limit(1),
        "load article",
    )
    if not articles:
        return None
    article = articles[0]
    article["agent_runs"] = _run(
        get_client()
        .table(AGENT_RUNS)
        .select("*")
        .eq("article_id", article_id)
        .order("created_at"),
        "load agent runs",
    )
    return article


def delete_article(article_id: str) -> None:
    # agent_runs rows are removed automatically ("on delete cascade").
    _run(get_client().table(ARTICLES).delete().eq("id", article_id), "delete article")


# ---------- agent_runs ----------

def log_agent_run(
    article_id: str,
    agent_name: str,
    input_tokens: int,
    output_tokens: int,
    latency_ms: int,
    critic_feedback: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rows = _run(
        get_client().table(AGENT_RUNS).insert(
            {
                "article_id": article_id,
                "agent_name": agent_name,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "latency_ms": latency_ms,
                "critic_feedback_json": critic_feedback,
            }
        ),
        "log agent run",
    )
    return rows[0]
