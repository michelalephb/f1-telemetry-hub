-- ig_dms also queues replies to people who DM us (Michel, 6 Dec 2026). source 'comment' or 'dm';
-- for a DM, comment_id is 'dm_<message id>', post_permalink is 'dm' and their_text keeps the first
-- 200 characters of their message so Michel can judge the reply. Instagram: reply within 24 h.
alter table public.ig_dms add column if not exists source text not null default 'comment'
  check (source in ('comment', 'dm'));
alter table public.ig_dms add column if not exists their_text text;
