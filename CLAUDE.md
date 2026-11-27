Task 2: Multi-Agent Editorial & SEO Content Intelligence Engine
In progress
Objective:

Single-prompt AI content fails in production because it produces generic fluff, hallucinates facts, and ignores search intent. Modern digital media platforms and content agencies use Multi-Agent AI Pipelines where specialized AI agents collaborate—researching topics, structuring SEO outlines, drafting original articles, and critiquing editorial quality before publication. Your objective is to build a production-grade Multi-Agent Content Intelligence Engine & Editorial Studio using Python (FastAPI), LLM APIs (Gemini / OpenAI / Groq), and Supabase (PostgreSQL).

Core Technical Requirements:

1. 4-Stage Sequential Multi-Agent Pipeline (No Single-Prompt Shortcuts):

• Architect a modular multi-agent workflow (using LangGraph, CrewAI, or clean structured Python agent classes with JSON schema enforcement) consisting of four distinct roles:

• Agent 1 Topic & SERP Intent Researcher: Takes a target topic/keyword (and optional reference URLs), extracts key factual angles, identifies target search intent (Informational | Commercial | News Analysis), and generates a structured research brief with primary/secondary keywords.

• Agent 2 — SEO & Narrative Outliner: Converts the research brief into a logical, reader-first article outline (H1, H2, H3 hierarchy), meta title (under 60 chars), meta description (under 155 chars), and FAQ schema questions.

• Agent 3 — Long-Form Editorial Writer: Writes a cohesive, original, engaging article (1,000–1,500+ words) strictly grounded in Agent 1’s research brief—avoiding robotic AI clichés, enforcing clean formatting, and supporting both English and Roman Urdu / Bilingual summary modes.

• Agent 4 — Editorial Quality & SEO Critic (Self-Correction Loop): Audits the draft against a strict rubric (keyword placement, readability, factual consistency with the research brief, zero fluff) and assigns a Quality Score (0–100). If the score is below 80, it triggers 1 automated revision pass with specific critique feedback.

2. Mandatory Database: Supabase (PostgreSQL) Content & Agent Execution Logs:

• Persist all generated content and agent telemetry in Supabase (PostgreSQL) with clean relational tables:

• articles (id, topic, target_keyword, search_intent, meta_title, meta_description, outline_json, content_markdown, bilingual_summary, quality_score, status: draft | approved | published, created_at)

• agent_runs (id, article_id, agent_name, input_tokens, output_tokens, latency_ms, critic_feedback_json, created_at) tracking per-agent performance and token usage.

3. FastAPI Backend & Editorial Web Studio UI:

• Expose clean REST endpoints (POST /api/generate, GET /api/articles, GET /api/articles/{id}, PATCH /api/articles/{id}/status) with streaming or step-by-step progress tracking so the user can see which agent is currently running (Researching → Outlining → Drafting → Reviewing).

• Build a clean, distraction-free Editorial Web Dashboard (React/Next.js or FastAPI + Tailwind UI) allowing an editor to:

• Submit a topic + target audience/tone and watch the 4-agent pipeline execute.

• Inspect the Research Brief, SEO Metadata, Critic Score & Feedback, and edit/preview the final Markdown article.

• Export the approved article as Clean Markdown (.md), HTML, or JSON (ready for CMS/WordPress/Next.js publishing).

Submission Guidelines:
• Deadline: November 28, 2026, at 11:59 PM (PKT) (6 days from today).

• Repository Naming: Push your complete code (multi-agent pipeline, FastAPI backend, Supabase SQL schema, and frontend studio UI) to a public GitHub repository ending with \_AlchemistDigitalSolution (e.g., Multi-Agent-SEO-Content-Engine_AlchemistDigitalSolution).

• Documentation (README.md): Must include:

• Multi-agent workflow architecture diagram showing inputs, outputs, and the Critic self-correction loop.

• Supabase SQL schema + setup instructions (.env.example never commit real API keys).

• Sample generated article output (including Critic score & agent latency breakdown) and live deployment link (Render / Railway / Vercel / Hugging Face Spaces).

• Portal Submission: Submit your public GitHub repository URL and live app URL in the Submit Task section before the deadline.
