-- BuildControl Africa V3. Run ONCE in your own Supabase SQL Editor.
-- Never run against CRCEG/MKICC or employer databases.
create extension if not exists pgcrypto;

create table if not exists public.projects (
 id uuid primary key default gen_random_uuid(),
 owner_id uuid not null references auth.users(id) on delete cascade,
 name text not null check (length(name) between 1 and 120),
 description text not null default '',
 created_at timestamptz not null default now()
);
create index if not exists projects_owner_idx on public.projects(owner_id);

create table if not exists public.project_files (
 id uuid primary key default gen_random_uuid(),
 owner_id uuid not null references auth.users(id) on delete cascade,
 project_id uuid not null references public.projects(id) on delete cascade,
 storage_path text not null unique,
 original_name text not null,
 file_size bigint not null check (file_size between 0 and 52428800),
 created_at timestamptz not null default now()
);
create index if not exists files_owner_project_idx on public.project_files(owner_id,project_id);

create table if not exists public.usage_events (
 id uuid primary key default gen_random_uuid(),
 owner_id uuid not null references auth.users(id) on delete cascade,
 project_id uuid references public.projects(id) on delete set null,
 event_type text not null check(event_type in ('analysis','excel_report','pdf_report')),
 files_count int not null default 0 check(files_count between 0 and 100),
 bytes_processed bigint not null default 0 check(bytes_processed between 0 and 1073741824),
 created_at timestamptz not null default now()
);
create index if not exists usage_owner_date_idx on public.usage_events(owner_id,created_at desc);

create table if not exists public.plans (
 code text primary key check (code ~ '^[a-z0-9_-]{2,32}$'),
 name text not null,
 description text not null default '',
 price_tzs bigint not null check(price_tzs > 0),
 period_days int not null check (period_days between 1 and 366),
 is_active boolean not null default false,
 created_at timestamptz not null default now()
);
-- No prices are inserted. Owner sets approved prices through SQL editor.

create table if not exists public.billing_orders (
 id uuid primary key default gen_random_uuid(),
 user_id uuid not null references auth.users(id) on delete cascade,
 plan_code text not null references public.plans(code),
 amount_tzs bigint not null check (amount_tzs > 0),
 currency text not null default 'TZS' check(currency = 'TZS'),
 status text not null default 'pending' check(status in ('pending','completed','failed','reversed')),
 gateway_tracking_id text unique,
 gateway_reference text unique,
 confirmation_code text,
 created_at timestamptz not null default now(),
 verified_at timestamptz
);
create index if not exists billing_owner_idx on public.billing_orders(user_id,created_at desc);

create table if not exists public.subscriptions (
 user_id uuid primary key references auth.users(id) on delete cascade,
 plan_code text not null references public.plans(code),
 valid_until timestamptz not null,
 last_order_id uuid not null unique references public.billing_orders(id),
 updated_at timestamptz not null default now()
);

create table if not exists public.app_admins (
 user_id uuid primary key references auth.users(id) on delete cascade,
 created_at timestamptz not null default now()
);

alter table public.projects enable row level security;
alter table public.project_files enable row level security;
alter table public.usage_events enable row level security;
alter table public.plans enable row level security;
alter table public.billing_orders enable row level security;
alter table public.subscriptions enable row level security;
alter table public.app_admins enable row level security;

-- Client may only access own project and file METADATA; files themselves are in private bucket.
drop policy if exists "my projects select" on public.projects;
create policy "my projects select" on public.projects for select to authenticated using (owner_id = (select auth.uid()));
drop policy if exists "my projects insert" on public.projects;
create policy "my projects insert" on public.projects for insert to authenticated with check (owner_id = (select auth.uid()));
drop policy if exists "my projects update" on public.projects;
create policy "my projects update" on public.projects for update to authenticated using (owner_id=(select auth.uid())) with check (owner_id=(select auth.uid()));
drop policy if exists "my projects delete" on public.projects;
create policy "my projects delete" on public.projects for delete to authenticated using (owner_id=(select auth.uid()));

drop policy if exists "own file metadata read" on public.project_files;
create policy "own file metadata read" on public.project_files for select to authenticated
 using (owner_id=(select auth.uid()) and exists(select 1 from public.projects p where p.id=project_id and p.owner_id=(select auth.uid())));
drop policy if exists "own file metadata insert" on public.project_files;
create policy "own file metadata insert" on public.project_files for insert to authenticated
 with check (owner_id=(select auth.uid()) and exists(select 1 from public.projects p where p.id=project_id and p.owner_id=(select auth.uid()))
 and split_part(storage_path,'/',1)=auth.uid()::text and split_part(storage_path,'/',2)=project_id::text);

drop policy if exists "my usage read" on public.usage_events;
create policy "my usage read" on public.usage_events for select to authenticated using(owner_id=(select auth.uid()));
drop policy if exists "my usage insert" on public.usage_events;
create policy "my usage insert" on public.usage_events for insert to authenticated
 with check(owner_id=(select auth.uid()) and (project_id is null or exists(select 1 from public.projects p where p.id=project_id and p.owner_id=(select auth.uid()))));

drop policy if exists "published plans" on public.plans;
create policy "published plans" on public.plans for select to authenticated using(is_active);
drop policy if exists "own billing read" on public.billing_orders;
create policy "own billing read" on public.billing_orders for select to authenticated using(user_id=(select auth.uid()));
drop policy if exists "own subscription read" on public.subscriptions;
create policy "own subscription read" on public.subscriptions for select to authenticated using(user_id=(select auth.uid()));
-- No user UPDATE/INSERT policy for billing, subscriptions or admin roles.
revoke all on public.billing_orders,public.subscriptions,public.app_admins from anon;
revoke insert,update,delete on public.billing_orders,public.subscriptions,public.app_admins from authenticated;
revoke insert,update,delete on public.plans from authenticated;
grant select on public.plans,public.billing_orders,public.subscriptions to authenticated;

-- Secure private file store. Objects live at {auth.uid()}/{project_id}/{random-uuid}.{ext}
insert into storage.buckets(id,name,public,file_size_limit,allowed_mime_types)
 values('project-files','project-files',false,52428800,ARRAY['application/octet-stream'])
on conflict (id) do update set public=false,file_size_limit=52428800,allowed_mime_types=ARRAY['application/octet-stream'];

drop policy if exists "user private storage read" on storage.objects;
create policy "user private storage read" on storage.objects for select to authenticated
 using (bucket_id='project-files' and (storage.foldername(name))[1]=(select auth.uid())::text
 and exists(select 1 from public.projects p where p.id::text=(storage.foldername(name))[2] and p.owner_id=(select auth.uid())));
drop policy if exists "user private storage insert" on storage.objects;
create policy "user private storage insert" on storage.objects for insert to authenticated
 with check (bucket_id='project-files' and (storage.foldername(name))[1]=(select auth.uid())::text
 and exists(select 1 from public.projects p where p.id::text=(storage.foldername(name))[2] and p.owner_id=(select auth.uid())));
drop policy if exists "user private storage delete" on storage.objects;
create policy "user private storage delete" on storage.objects for delete to authenticated
 using (bucket_id='project-files' and (storage.foldername(name))[1]=(select auth.uid())::text
 and exists(select 1 from public.projects p where p.id::text=(storage.foldername(name))[2] and p.owner_id=(select auth.uid())));

create or replace function public.is_app_admin()
 returns boolean language sql stable security definer set search_path = '' as $$
 select exists(select 1 from public.app_admins where user_id=auth.uid());
 $$;
revoke all on function public.is_app_admin() from public,anon;
grant execute on function public.is_app_admin() to authenticated;

create or replace function public.admin_overview()
 returns jsonb language plpgsql security definer set search_path = '' as $$
begin
 if not public.is_app_admin() then raise exception 'Administrator access required'; end if;
 return jsonb_build_object('users',(select count(*) from auth.users),
                           'projects',(select count(*) from public.projects),
                           'payments',(select count(*) from public.billing_orders),
                           'analyses',(select count(*) from public.usage_events));
end $$;
revoke all on function public.admin_overview() from public,anon;
grant execute on function public.admin_overview() to authenticated;

-- AFTER the owner signs up and verifies email, manually grant admin in SQL Editor ONLY:
-- insert into public.app_admins(user_id)
-- select id from auth.users where email = 'YOUR_VERIFIED_OWNER_EMAIL';
-- Do NOT put real email, passwords, API keys or service-role keys in GitHub.

-- Explicit table privileges; RLS still decides which rows are visible.
grant select,insert,update,delete on public.projects to authenticated;
grant select,insert on public.project_files to authenticated;
grant select,insert on public.usage_events to authenticated;
revoke all on public.projects,public.project_files,public.usage_events from anon;

-- Atomic and idempotent subscription activation. Only service_role is allowed.
create or replace function public.finalize_verified_order(p_order_id uuid,p_confirmation_code text)
 returns boolean language plpgsql security definer set search_path = '' as $$
declare
 v_order public.billing_orders%rowtype;
 v_days int;
 v_existing timestamptz;
 v_new_until timestamptz;
begin
 select * into v_order from public.billing_orders where id = p_order_id for update;
 if not found then raise exception 'Unknown order'; end if;
 if v_order.status = 'completed' then return false; end if;
 if v_order.status <> 'pending' then raise exception 'Order not pending'; end if;
 select period_days into v_days from public.plans where code = v_order.plan_code;
 if v_days is null then raise exception 'Invalid plan'; end if;
 select valid_until into v_existing from public.subscriptions where user_id = v_order.user_id for update;
 v_new_until = greatest(now(),coalesce(v_existing,now())) + make_interval(days => v_days);
 update public.billing_orders set status='completed', confirmation_code=left(coalesce(p_confirmation_code,''),100),
    verified_at=now() where id=p_order_id;
 insert into public.subscriptions(user_id,plan_code,valid_until,last_order_id,updated_at)
  values(v_order.user_id,v_order.plan_code,v_new_until,v_order.id,now())
 on conflict(user_id) do update set plan_code=excluded.plan_code, valid_until=excluded.valid_until,
      last_order_id=excluded.last_order_id,updated_at=now();
 return true;
end $$;
revoke all on function public.finalize_verified_order(uuid,text) from public,anon,authenticated;
grant execute on function public.finalize_verified_order(uuid,text) to service_role;

-- On a later reversal of the most recent payment, freeze entitlement.
create or replace function public.reverse_verified_order(p_order_id uuid)
 returns boolean language plpgsql security definer set search_path = '' as $$
declare v_order public.billing_orders%rowtype;
begin
 select * into v_order from public.billing_orders where id=p_order_id for update;
 if not found then raise exception 'Unknown order'; end if;
 if v_order.status='reversed' then return false; end if;
 update public.billing_orders set status='reversed',verified_at=now() where id=p_order_id;
 update public.subscriptions set valid_until=now(),updated_at=now()
  where user_id=v_order.user_id and last_order_id=v_order.id;
 return true;
end $$;
revoke all on function public.reverse_verified_order(uuid) from public,anon,authenticated;
grant execute on function public.reverse_verified_order(uuid) to service_role;
