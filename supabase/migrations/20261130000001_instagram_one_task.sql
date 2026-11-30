-- Applied 30 Nov 2026 via the Supabase connector (Michel: one scheduled task for all Instagram activity).
-- The pg_cron dispatches of the posting workflow are switched off, not removed (reversible with active := true).
select cron.alter_job(job_id := (select jobid from cron.job where jobname = 'ig-hourly-dispatch'), active := false);
select cron.alter_job(job_id := (select jobid from cron.job where jobname = 'ig-metrics'), active := false);
select cron.alter_job(job_id := (select jobid from cron.job where jobname = 'ig-optimize'), active := false);
