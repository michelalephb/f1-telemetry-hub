-- Off season, Michel 6 Dec 2026: one Reel a day at the hour our followers are most online, and breaking news
-- or F1 updates as stories with the website on every one. Service role only (RLS on, no policies).

-- ig_best_times: one row per day, Upload-Post best times (Instagram audience activity, else our own posts)
-- and the run hour (PT) picked for that day's Reel.
create table if not exists public.ig_best_times (
  day         date primary key,
  tz          text not null default 'America/Los_Angeles',
  source      text,
  hour        smallint not null check (hour between 0 and 23),
  raw         jsonb,
  fetched_at  timestamptz not null default now()
);
alter table public.ig_best_times enable row level security;

-- ig_news: one row per news story, written by the scheduled task after two outlets confirm it; the workflow
-- renders it (mode news, kind SPEC:<id>) and posts it as a story. Never edited after posting.
create table if not exists public.ig_news (
  id          text primary key,
  kicker      text not null default 'F1 UPDATE',
  headline    text not null,
  lines       jsonb not null default '[]'::jsonb,
  sources     jsonb not null default '[]'::jsonb,
  date        text,
  status      text not null default 'ready' check (status in ('ready', 'posted', 'failed', 'dropped')),
  created_at  timestamptz not null default now()
);
alter table public.ig_news enable row level security;
