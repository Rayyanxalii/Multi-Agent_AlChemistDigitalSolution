# Multi-Agent SEO Content Engine & Editorial Studio

A production-style content pipeline where four specialised AI agents research, outline, write and critique long-form SEO articles, with a self-correction loop, full telemetry in Supabase (PostgreSQL), and a distraction-free editorial dashboard.

**Live demo:** https://multi-agent-seo-content-engine.onrender.com (free plan: the first visit after 15 idle minutes takes about a minute to wake up)

**Stack:** Python 3.14 · FastAPI · LangGraph · Groq (openai/gpt-oss-120b) · Pydantic · Supabase (PostgreSQL) · Tailwind CSS

---

## Why multi-agent?

Single-prompt AI content tends to be generic, invents facts and ignores search intent. This engine splits the job the way an editorial team does. Each agent has one job, a strict JSON output schema, and the facts flow in one direction: **research → outline → draft → review**. The writer may only use facts from the research brief, and the critic checks the draft against that same brief.

## Architecture

```mermaid
flowchart TD
    U([Editor: topic, keyword, audience, tone,<br/>summary mode, reference URLs]) --> API[POST /api/generate]
    API --> R

    subgraph Pipeline [LangGraph state graph]
        R[Agent 1: Researcher<br/>search intent, keywords, key facts]
        O[Agent 2: Outliner<br/>H1/H2/H3, meta title &lt;60, meta description &lt;155, FAQ]
        W[Agent 3: Writer<br/>1,200-1,600 word Markdown article + summary]
        C[Agent 4: Critic<br/>rubric score 0-100 + actionable feedback]
        R -->|research brief| O
        O -->|SEO outline| W
        W -->|draft| C
        C -->|score below 80<br/>and no revision yet| W
    end

    T1[[Tool: reference URL fetcher]] -.-> R
    T2[[Tool: text metrics<br/>word count, Flesch, keyword placement, clichés]] -.-> C

    C -->|score 80+ or revision used| DONE([Final article])
    R & O & W & C -->|output + tokens + latency| DB[(Supabase<br/>articles, agent_runs)]
    Pipeline -->|Server-Sent Events| UI[Editorial Studio<br/>live progress]
    DB --> UI
    UI -->|export| EX([.md / .html / .json])
```

### The agents

| # | Agent | Input | Output (Pydantic-validated) | Tools |
|---|---|---|---|---|
| 1 | **Topic & SERP Intent Researcher** | Topic, optional keyword, audience, tone, reference URLs | `ResearchBrief`: search intent (Informational / Commercial / News Analysis) with reasoning, primary + secondary keywords, key facts with sources, angles, pain points, content gaps, claims to avoid | URL fetcher (downloads reference pages as plain text; blocks private/internal addresses, also after redirects) |
| 2 | **SEO & Narrative Outliner** | Research brief | `SEOOutline`: H1, 4-10 H2 sections with H3s and key points, meta title (≤60 chars), meta description (≤155 chars), URL slug, FAQ questions | – |
| 3 | **Long-Form Editorial Writer** | Brief + outline (+ critique and previous draft on revision) | `ArticleDraft`: Markdown article and a summary in English, Roman Urdu or bilingual mode | – |
| 4 | **Editorial Quality & SEO Critic** | Brief, outline, draft, measured metrics | `Critique`: rubric scores, issues, unsupported claims, revision instructions | Text metrics (word count, Flesch reading ease, keyword placement and density, AI-cliché detection) |

### Critic rubric and self-correction loop

| Category | Points |
|---|---|
| Keyword placement (H1, first 100 words, H2, meta title, meta description, density) | 20 |
| Readability (Flesch score, sentence length, paragraphing) | 20 |
| Factual consistency with the research brief | 30 |
| Structure & formatting (outline followed, FAQ present, 1,000+ words) | 15 |
| Zero fluff (clichés, filler, repetition) | 15 |

The quality score is **computed in code** as the sum of the category scores, so it always matches the breakdown. If it is **below 80**, the graph routes back to the Writer **once** with the critic's issues and instructions, then the Critic re-scores the revision. Both reviews are stored. If the rewrite scores *lower* than the original, the original draft is kept, so the editor always gets the better version.

Example from a real run: first draft **78/100** (keyword missing from H2s, long sentences) → revision triggered → rewrite **84/100**, length kept (1,188 → 1,185 words).

### How JSON is enforced

`app/llm.py` sends each agent's Pydantic schema to Groq in JSON mode, validates the reply, and if it doesn't match (missing field, meta title too long…) sends the exact validation errors back and asks for a corrected answer (up to 3 attempts). The Writer is the one exception: long Markdown inside a JSON string breaks easily, so it returns text between `===ARTICLE===` / `===SUMMARY===` markers, which is then validated with the same Pydantic model.

## Project structure

```
app/
  main.py              FastAPI app, serves the Studio UI
  config.py            settings from environment variables
  schemas.py           Pydantic models for API input and every agent's output
  llm.py               Groq wrapper: JSON enforcement, retries, token + latency tracking
  agents/              researcher.py, outliner.py, writer.py, critic.py
  tools/               web_fetch.py (Researcher), text_metrics.py (Critic)
  pipeline/graph.py    LangGraph state graph + revision loop + progress events
  api/routes.py        REST endpoints
  db/repository.py     all Supabase reads/writes
static/                Editorial Studio (index.html + app.js)
supabase/schema.sql    database schema
scripts/check_db.py    database connection check
```

## Setup

### 1. Clone and install

```bash
git clone https://github.com/Rayyanxalii/Multi-Agent-SEO-Content-Engine_AlchemistDigitalSolution.git
cd Multi-Agent-SEO-Content-Engine_AlchemistDigitalSolution
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Create the database (Supabase)

1. Create a project at [supabase.com](https://supabase.com).
2. Open **SQL Editor → New query**, paste [`supabase/schema.sql`](supabase/schema.sql) and click **Run**. The script is safe to re-run.

<details>
<summary>Schema overview</summary>

**`articles`**: `id`, `topic`, `target_keyword`, `search_intent` (Informational | Commercial | News Analysis), `meta_title`, `meta_description`, `outline_json`, `content_markdown`, `bilingual_summary`, `quality_score` (0-100), `status` (draft | approved | published), `created_at`, plus `research_brief_json`, `target_audience`, `tone`, `summary_mode`.

**`agent_runs`**: `id`, `article_id` → `articles.id` (cascade delete), `agent_name` (`researcher`, `outliner`, `writer`, `critic`, `writer_revision`, `critic_revision`), `input_tokens`, `output_tokens`, `latency_ms`, `critic_feedback_json`, `created_at`.

Row Level Security is enabled with no policies, and table access is granted only to `service_role`, so the public (publishable) key cannot read or write anything. Only the backend, using the secret key, can.
</details>

### 3. Configure environment variables

```bash
cp .env.example .env
```

| Variable | Where to find it |
|---|---|
| `GROQ_API_KEY` | [console.groq.com/keys](https://console.groq.com/keys) |
| `GROQ_MODEL` | Optional, default `openai/gpt-oss-120b` |
| `GROQ_REASONING_EFFORT` | Optional, default `low` (`none` for models without reasoning) |
| `SUPABASE_URL` | `https://<project-id>.supabase.co` (Settings → General → Project ID) |
| `SUPABASE_KEY` | Settings → API Keys → **Secret key** (`sb_secret_…`). Server-side only |

Never commit `.env`; it is in `.gitignore`.

### 4. Run

```bash
python -m scripts.check_db          # optional: verifies the database setup
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 for the Studio and http://127.0.0.1:8000/docs for interactive API docs.

## API

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/generate` | Start the pipeline. Responds with a **Server-Sent Events** stream of progress |
| `GET` | `/api/articles` | List articles (newest first) |
| `GET` | `/api/articles/{id}` | Full article with research brief, outline, and all agent runs |
| `PATCH` | `/api/articles/{id}/status` | Set status: `draft`, `approved` or `published` |
| `PATCH` | `/api/articles/{id}` | Save editor changes to `content_markdown` |
| `GET` | `/api/health` | Health check |

Example:

```bash
curl -N -X POST http://127.0.0.1:8000/api/generate \
  -H "Content-Type: application/json" \
  -d '{"topic": "How solar net metering works in Pakistan", "summary_mode": "bilingual"}'
```

Stream events (one JSON object per `data:` line):

```
{"type": "created", "article_id": "…"}
{"type": "agent_started", "agent": "researcher", "stage": "researching", "pass": 1}
{"type": "agent_finished", "agent": "researcher", "latency_ms": 3120, "input_tokens": 812, "output_tokens": 950, …}
…
{"type": "agent_finished", "agent": "critic", "quality_score": 74, "will_revise": true, …}
{"type": "agent_started", "agent": "writer", "stage": "drafting", "pass": 2}
…
{"type": "complete", "article_id": "…", "quality_score": 86, "revisions": 1, "total_ms": 48210}
```

## Editorial Studio

- **New article:** topic, keyword, audience, tone, summary language (English / Roman Urdu / Bilingual) and up to 3 reference URLs; live 4-stage progress with per-agent latency, tokens and the critic's score.
- **Article workspace:** Markdown preview and editor, research brief, SEO metadata with length checks and a search-result preview, outline and FAQ, critic scores and feedback for each review pass, and a per-agent telemetry table.
- **Workflow:** draft → approved → published. Approved and published articles export as clean **Markdown**, standalone **HTML** (with title and meta description tags) or CMS-ready **JSON**.

## Sample output

A real run (model `openai/gpt-oss-120b` on Groq's free tier).

**Input:** topic *"How solar net metering works in Pakistan"*, audience *"Pakistani homeowners considering solar"*, summary mode *bilingual*.

**Result:** search intent **Informational** · 1,462 words · 6 H2 sections + FAQ · **Critic score 88/100** (no revision needed)

| Field | Output |
|---|---|
| Meta title (58 chars) | How Solar Net Metering Works in Pakistan – Homeowner Guide |
| Meta description (152 chars) | Learn how solar net metering works in Pakistan, from eligibility and tariffs to the step-by-step application process, boosting home electricity savings. |

**Critic breakdown:** keyword placement 20/20 · readability 8/20 · factual consistency 30/30 · structure 15/15 · zero fluff 15/15. Main feedback: Flesch reading ease 32.4, below the 50-70 target, so simplify dense sentences. (The Writer's prompt was tightened afterwards to target plain English.)

**Agent latency & token breakdown**

| Agent | Input tokens | Output tokens | Latency |
|---|---|---|---|
| researcher | 1,014 | 797 | 2.1s |
| outliner | 7,318 | 3,565 | 44.1s |
| writer | 2,077 | 2,133 | 18.1s |
| critic | 4,587 | 695 | 50.4s |
| **Total** | **14,996** | **7,190** | **122.0s** |

Latency includes waiting on Groq's free-tier rate limit (HTTP 429 back-off), which made up most of the Outliner and Critic time. The Outliner's extra tokens come from schema-validation retries (e.g. fixing meta length limits).

**Article excerpt:**

> # How Solar Net Metering Works in Pakistan – A Homeowner's Guide
>
> Understanding **how solar net metering works in Pakistan** is the first step for any homeowner who wants to turn sunshine into savings. The system lets you generate electricity, feed any surplus back to the grid, and receive a credit that reduces your next bill. …

**Bilingual summary:**

> **English:** This guide explains how solar net metering works in Pakistan, covering benefits, technical basics, eligibility, the application process, financial impacts, and common pitfalls for homeowners. …
>
> **Roman Urdu:** Ye rehnuma batata hai ke Pakistan mein solar net metering kaise kaam karta hai, faide, bunyadi usool, eligibility, darkhwast ka amal, maali asraat aur aam galtiyon ko samjhaata hai. …

## Deployment (Render)

The repo includes a Render Blueprint ([`render.yaml`](render.yaml)):

1. Render dashboard → **New → Blueprint** → select this repository.
2. Enter the three secrets when prompted: `GROQ_API_KEY`, `SUPABASE_URL`, `SUPABASE_KEY`.
3. Deploy. Render installs `requirements.txt`, starts `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, and checks `/api/health`.

Why Render: one service hosts both the Studio and the API, and a generation streams for 1-3 minutes. Serverless platforms cut long requests off (Netlify after 10-26 s; Vercel at its function duration limit). On the free plan the service sleeps after 15 minutes idle, so the first visit after a pause takes about a minute to wake up.
