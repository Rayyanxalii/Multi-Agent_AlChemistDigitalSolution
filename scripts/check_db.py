"""Quick check that Supabase is set up correctly.

Run from the project root:  .venv\\Scripts\\python -m scripts.check_db
It creates a test article, logs a fake agent run, reads both back, then
deletes the test data so your tables stay clean.
"""

from app.config import ConfigError
from app.db import repository as db


def main() -> None:
    try:
        article = db.create_article("Test topic", "test keyword")
    except ConfigError as error:
        print(f"Config problem: {error}")
        return
    except db.DatabaseError as error:
        print(f"Database problem: {error}")
        print("Did you run supabase/schema.sql in the Supabase SQL editor?")
        return

    article_id = article["id"]
    try:
        print(f"1. Created article {article_id} (status = {article['status']})")

        db.log_agent_run(article_id, "researcher", 120, 340, 850)
        db.log_agent_run(article_id, "critic", 900, 200, 1200, {"score": 72, "issues": ["test"]})
        print("2. Logged 2 agent runs")

        db.update_article_status(article_id, "approved")
        loaded = db.get_article(article_id)
        print(f"3. Read back: status = {loaded['status']}, agent runs = {len(loaded['agent_runs'])}")

        print(f"4. list_articles() returned {len(db.list_articles())} article(s)")
        print("All database checks passed.")
    finally:
        db.delete_article(article_id)
        print("Test data deleted.")


if __name__ == "__main__":
    main()
