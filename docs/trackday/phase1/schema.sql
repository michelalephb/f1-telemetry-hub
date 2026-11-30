-- Phase 1 (paying customers) schema proposal for the track day platform. NOT applied anywhere yet.
-- Review, then copy into supabase/migrations/ with a dated name when phase 1 starts.
-- Recommendation: a separate Supabase project for paying customers' personal data, apart from the F1 site.

-- Riders: one row per signed in person (Supabase Auth user).
create table if not exists public.riders (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text,
  units text not null default 'mph' check (units in ('mph', 'kmh')),
  stripe_customer_id text unique,
  created_at timestamptz not null default now()
);

-- Organizers and coaches (B2B). A rider can belong to several.
create table if not exists public.orgs (
  id uuid primary key default gen_random_uuid(),
  kind text not null check (kind in ('organizer', 'coach')),
  name text not null,
  logo_path text,                -- in the private bucket, shown on that org's reports
  created_at timestamptz not null default now()
);
create table if not exists public.org_members (
  org_id uuid references public.orgs(id) on delete cascade,
  rider_id uuid references public.riders(id) on delete cascade,
  role text not null check (role in ('admin', 'coach', 'rider')),
  primary key (org_id, rider_id)
);
create table if not exists public.events (
  id uuid primary key default gen_random_uuid(),
  org_id uuid references public.orgs(id) on delete cascade,
  track text not null,
  day date not null,
  bundle_included boolean not null default false   -- organizer bundle: every rider of this event gets the pass
);

-- A session = one uploaded file. The raw file lives in storage; results are a compact JSON summary.
create table if not exists public.sessions (
  id uuid primary key default gen_random_uuid(),
  rider_id uuid not null references public.riders(id) on delete cascade,
  event_id uuid references public.events(id) on delete set null,
  file_path text not null,                         -- trackday-files/<rider_id>/<session_id>/<name>
  file_format text,
  track_name text,
  started_at timestamptz,
  best_lap_s double precision,
  ideal_lap_s double precision,
  summary jsonb,                                   -- laps, corners, debrief (same shape as the browser Session, minus points)
  start_line jsonb,                                -- lat, lon, heading: reused across a rider's days at one track
  created_at timestamptz not null default now()
);
create index if not exists sessions_rider_idx on public.sessions (rider_id, started_at desc);

-- Who may use paid features, written only by the Stripe webhook (service role).
create table if not exists public.entitlements (
  id uuid primary key default gen_random_uuid(),
  rider_id uuid not null references public.riders(id) on delete cascade,
  kind text not null check (kind in ('day_pass', 'season', 'coach', 'event_bundle')),
  event_id uuid references public.events(id),
  valid_from timestamptz not null default now(),
  valid_until timestamptz,                         -- null = until the subscription ends
  stripe_ref text,                                 -- checkout session or subscription id
  status text not null default 'active' check (status in ('active', 'cancelled', 'refunded'))
);
create index if not exists entitlements_rider_idx on public.entitlements (rider_id, status);

-- Row level security: a rider sees only their own rows; coaches see sessions of their org's riders who opted in.
alter table public.riders enable row level security;
alter table public.sessions enable row level security;
alter table public.entitlements enable row level security;
alter table public.orgs enable row level security;
alter table public.org_members enable row level security;
alter table public.events enable row level security;

create policy riders_self on public.riders for all using (id = auth.uid()) with check (id = auth.uid());
create policy sessions_own on public.sessions for all using (rider_id = auth.uid()) with check (rider_id = auth.uid());
create policy sessions_coach on public.sessions for select using (
  exists (select 1 from public.org_members me join public.org_members them on me.org_id = them.org_id
          where me.rider_id = auth.uid() and me.role in ('admin', 'coach') and them.rider_id = sessions.rider_id)
);
create policy entitlements_read_own on public.entitlements for select using (rider_id = auth.uid());
create policy orgs_members_read on public.orgs for select using (exists (select 1 from public.org_members m where m.org_id = orgs.id and m.rider_id = auth.uid()));
create policy org_members_read on public.org_members for select using (rider_id = auth.uid());
create policy events_read on public.events for select using (true);

-- Private bucket for uploaded files: a rider can only read and write under their own folder.
insert into storage.buckets (id, name, public) values ('trackday-files', 'trackday-files', false) on conflict (id) do nothing;
create policy trackday_files_own_read on storage.objects for select using (bucket_id = 'trackday-files' and (storage.foldername(name))[1] = auth.uid()::text);
create policy trackday_files_own_write on storage.objects for insert with check (bucket_id = 'trackday-files' and (storage.foldername(name))[1] = auth.uid()::text);
create policy trackday_files_own_delete on storage.objects for delete using (bucket_id = 'trackday-files' and (storage.foldername(name))[1] = auth.uid()::text);

-- One helper the front end calls: does this rider have a paid feature right now?
create or replace function public.has_access(kind_wanted text default null)
returns boolean language sql stable security definer set search_path = public as $$
  select exists (
    select 1 from public.entitlements e
    where e.rider_id = auth.uid() and e.status = 'active'
      and (kind_wanted is null or e.kind = kind_wanted)
      and e.valid_from <= now() and (e.valid_until is null or e.valid_until > now())
  )
$$;
