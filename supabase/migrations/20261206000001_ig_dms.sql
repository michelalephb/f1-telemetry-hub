-- Private replies (one DM per commenter) for @f1telemetryhub, Michel 6 Dec 2026.
-- ig_dms: one row per comment we planned or answered. Instagram allows one private reply per comment,
-- within 7 days; we also send at most one DM per person, ever. Service role only (RLS on, no policies):
-- commenter names never reach the site, the public repo, or the Actions logs.
-- social_settings.dms_enabled is the kill switch: live sends only when it is true (set by hand).

create table if not exists public.ig_dms (
  id                  bigint generated always as identity primary key,
  comment_id          text not null unique,
  commenter_id        text not null,
  commenter_username  text,
  post_permalink      text not null,
  commented_at        timestamptz,
  status              text not null check (status in ('planned', 'sending', 'sent', 'failed', 'skipped')),
  message             text,
  message_id          text,
  error               text,
  created_at          timestamptz not null default now(),
  sent_at             timestamptz
);
create index if not exists ig_dms_commenter on public.ig_dms (commenter_id);
alter table public.ig_dms enable row level security;

alter table public.social_settings add column if not exists dms_enabled boolean not null default false;
