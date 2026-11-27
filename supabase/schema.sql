-- Multi-Agent SEO Content Engine: database schema
-- Run this once in Supabase: Dashboard > SQL Editor > New query > paste > Run.
-- Safe to re-run: every statement uses "if not exists".

-- One row per generated article. The row is created when the pipeline starts,
-- and each agent fills in its part, so most columns start empty (nullable).
create table if not exists public.articles (
    id                  uuid primary key default gen_random_uuid(),
    topic               text not null,
    target_keyword      text not null,
    search_intent       text check (search_intent in ('Informational', 'Commercial', 'News Analysis')),
    -- Not in the original column list, but the dashboard must show the
    -- Research Brief, so we keep Agent 1's full output here.
    research_brief_json jsonb,
    meta_title          text,
    meta_description    text,
    outline_json        jsonb,
    content_markdown    text,
    bilingual_summary   text,
    quality_score       integer check (quality_score between 0 and 100),
    status              text not null default 'draft'
                        check (status in ('draft', 'approved', 'published')),
    created_at          timestamptz not null default now()
);

-- One row per agent execution. The writer and critic can appear twice for
-- one article when the critic triggers the single revision pass.
create table if not exists public.agent_runs (
    id                   uuid primary key default gen_random_uuid(),
    article_id           uuid not null references public.articles (id) on delete cascade,
    agent_name           text not null,
    input_tokens         integer not null default 0,
    output_tokens        integer not null default 0,
    latency_ms           integer not null default 0,
    critic_feedback_json jsonb,
    created_at           timestamptz not null default now()
);

-- Speeds up "newest articles first" and "all runs for one article".
create index if not exists articles_created_at_idx on public.articles (created_at desc);
create index if not exists agent_runs_article_id_idx on public.agent_runs (article_id);

-- Row Level Security ON with no policies = the public "anon" key can't read
-- or write anything. Our backend uses the service_role key, which bypasses
-- RLS, so only the server can touch the data.
alter table public.articles enable row level security;
alter table public.agent_runs enable row level security;

-- Newer Supabase projects don't auto-grant table access to API roles, so we
-- grant it to service_role (our backend's secret key) only. anon and
-- authenticated get nothing, so browsers can never touch these tables.
grant usage on schema public to service_role;
grant select, insert, update, delete on public.articles, public.agent_runs to service_role;
