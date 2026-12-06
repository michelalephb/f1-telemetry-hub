-- ig_dms: Michel approves each recipient. Only rows in 'approved' are ever sent (6 Dec 2026).
alter table public.ig_dms drop constraint if exists ig_dms_status_check;
alter table public.ig_dms add constraint ig_dms_status_check
  check (status in ('planned', 'approved', 'sending', 'sent', 'failed', 'skipped'));
