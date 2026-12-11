-- =====================================================================
--  Globe géopolitique : base de données Supabase
--  À coller en entier dans Supabase → SQL Editor → New query → Run.
--  Avant d'exécuter : remplacez VOTRE_EMAIL@exemple.fr (tout en bas)
--  par l'adresse du compte administrateur que vous créerez.
--  Le script peut être relancé sans risque : il ne supprime aucune donnée.
-- =====================================================================

-- ---------- Tables ----------

create table if not exists public.proposals (
  id          bigint generated always as identity primary key,
  key         text unique not null,                -- jour|code CAMEO|lieu (GDELT)
  status      text not null default 'pending' check (status in ('pending','approved','rejected','expired')),
  data        jsonb not null,                      -- tout ce que le collecteur a trouvé
  sources     int  not null default 0,
  score       real not null default 0,
  first_seen  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  decided_at  timestamptz
);
create index if not exists proposals_status_score on public.proposals (status, score desc);

create table if not exists public.events (
  id           bigint generated always as identity primary key,
  proposal_id  bigint references public.proposals(id) on delete set null,
  title        text not null check (char_length(title) between 3 and 160),
  summary      text not null default '' check (char_length(summary) <= 2000),
  category     text not null check (category in ('conflit','diplo','elec','eco','cata','cyber','social')),
  severity     int  not null check (severity between 1 and 5),
  place        text not null default '' check (char_length(place) <= 160),
  lat          double precision not null check (lat between -90 and 90),
  lon          double precision not null check (lon between -180 and 180),
  occurred_at  timestamptz not null default now(),
  published_at timestamptz not null default now(),
  points       jsonb not null default '[]',
  urls         jsonb not null default '[]',
  status       text not null default 'published' check (status in ('published','archived'))
);
create index if not exists events_public on public.events (status, occurred_at desc);

create table if not exists public.country_notes (
  code        text primary key check (code ~ '^[A-Z]{2}(-[A-Z]{1,2})?$'),
  text        text not null check (char_length(text) between 1 and 4000),
  level       int  not null default 3 check (level between 1 and 5),
  updated_at  timestamptz not null default now()
);

create table if not exists public.polls (
  stamp  text primary key,
  at     timestamptz not null default now(),
  found  int not null default 0,
  error  text
);

-- Liste des administrateurs (par adresse e-mail du compte Supabase Auth)
create table if not exists public.admins (
  email text primary key
);

-- ---------- Qui est administrateur ? ----------

create or replace function public.is_admin() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.admins where lower(email) = lower(coalesce(auth.jwt() ->> 'email', '')));
$$;

-- ---------- Sécurité (Row Level Security) ----------
-- Visiteurs : lisent uniquement les événements publiés et les notes pays.
-- Administrateurs : tout. Le collecteur utilise la clé « service_role », qui passe outre ces règles.

alter table public.proposals     enable row level security;
alter table public.events        enable row level security;
alter table public.country_notes enable row level security;
alter table public.polls         enable row level security;
alter table public.admins        enable row level security;

drop policy if exists "lecture publique" on public.events;
create policy "lecture publique" on public.events for select to anon, authenticated
  using (status = 'published' or public.is_admin());
drop policy if exists "admin écrit" on public.events;
create policy "admin écrit" on public.events for all to authenticated
  using (public.is_admin()) with check (public.is_admin());

drop policy if exists "lecture publique" on public.country_notes;
create policy "lecture publique" on public.country_notes for select to anon, authenticated using (true);
drop policy if exists "admin écrit" on public.country_notes;
create policy "admin écrit" on public.country_notes for all to authenticated
  using (public.is_admin()) with check (public.is_admin());

drop policy if exists "admin seulement" on public.proposals;
create policy "admin seulement" on public.proposals for all to authenticated
  using (public.is_admin()) with check (public.is_admin());

drop policy if exists "admin seulement" on public.polls;
create policy "admin seulement" on public.polls for select to authenticated using (public.is_admin());

drop policy if exists "soi-même" on public.admins;
create policy "soi-même" on public.admins for select to authenticated using (public.is_admin());

-- Droits d'accès explicites (exigés pour les projets Supabase récents)
grant usage on schema public to anon, authenticated, service_role;
grant select on public.events, public.country_notes to anon;
grant select, insert, update, delete on public.events, public.country_notes, public.proposals to authenticated;
grant select on public.polls, public.admins to authenticated;
grant all on all tables in schema public to service_role;
grant usage, select on all sequences in schema public to authenticated, service_role;
-- Supabase accorde par défaut des droits techniques inutiles (vider une table, etc.) : on les retire
revoke truncate, references, trigger on all tables in schema public from anon, authenticated;

-- ---------- Calculs (mêmes règles que le collecteur) ----------

create or replace function public.suggest_severity(src int, gold real) returns int
language sql immutable as $$
  select greatest(1, least(5, round(
    1 + ln(greatest(src,1)) / ln(2) / 1.6
    + case when gold <= -9 then 1 when gold <= -6 then 0.5 else 0 end
  )))::int;
$$;

create or replace function public.proposal_score(d jsonb) returns real
language sql immutable as $$
  select ((d->>'sources')::real * 2 + (d->>'articles')::real * 0.2
          + greatest(0, -(d->>'goldstein')::real) * 3)::real;
$$;

-- ---------- Collecte : appelée par le collecteur (clé service_role) ----------
-- Reçoit un lot GDELT. Ajoute les nouvelles propositions, fusionne celles déjà en attente,
-- ignore celles déjà tranchées, et fait expirer les propositions trop anciennes.

create or replace function public.ingest_proposals(p_stamp text, p_props jsonb, p_ttl_hours int default 72)
returns jsonb language plpgsql security definer set search_path = public as $$
declare
  p jsonb; cur record; merged jsonb; n_new int := 0; n_merged int := 0;
begin
  if coalesce(auth.role(), '') <> 'service_role' and coalesce(current_setting('role', true), '') <> 'service_role' then
    raise exception 'réservé au collecteur';
  end if;
  if exists (select 1 from polls where stamp = p_stamp) then
    return jsonb_build_object('stamp', p_stamp, 'skipped', true, 'new', 0);
  end if;

  for p in select * from jsonb_array_elements(p_props) loop
    select id, status, data into cur from proposals where key = p->>'key' for update;
    if not found then
      insert into proposals(key, data, sources, score, first_seen)
      values (p->>'key', p, (p->>'sources')::int, proposal_score(p), coalesce((p->>'first_seen')::timestamptz, now()));
      n_new := n_new + 1;
    elsif cur.status = 'pending' then
      merged := cur.data
        || jsonb_build_object(
             'sources',   (cur.data->>'sources')::int  + (p->>'sources')::int,
             'articles',  (cur.data->>'articles')::int + (p->>'articles')::int,
             'mentions',  (cur.data->>'mentions')::int + (p->>'mentions')::int,
             'goldstein', least((cur.data->>'goldstein')::real, (p->>'goldstein')::real),
             'urls',   (select coalesce(jsonb_agg(u), '[]') from (
                          select u from (select u, min(o) o from (
                            select value u, ordinality o from jsonb_array_elements(cur.data->'urls') with ordinality
                            union all
                            select value, 1000 + ordinality from jsonb_array_elements(p->'urls') with ordinality) a
                          group by u) b order by o limit 12) c),
             'actors', (select coalesce(jsonb_agg(a), '[]') from (
                          select a from (select a, min(o) o from (
                            select value a, ordinality o from jsonb_array_elements(cur.data->'actors') with ordinality
                            union all
                            select value, 1000 + ordinality from jsonb_array_elements(p->'actors') with ordinality) x
                          group by a) y order by o limit 4) z));
      merged := merged || jsonb_build_object('severity',
                  suggest_severity((merged->>'sources')::int, (merged->>'goldstein')::real));
      update proposals set data = merged, sources = (merged->>'sources')::int,
             score = proposal_score(merged), updated_at = now()
       where id = cur.id;
      n_merged := n_merged + 1;
    end if;
  end loop;

  update proposals set status = 'expired'
   where status = 'pending' and updated_at < now() - make_interval(hours => p_ttl_hours);
  insert into polls(stamp, found) values (p_stamp, n_new);
  return jsonb_build_object('stamp', p_stamp, 'new', n_new, 'merged', n_merged);
end $$;

create or replace function public.log_poll_error(p_error text) returns void
language plpgsql security definer set search_path = public as $$
begin
  if coalesce(auth.role(), '') <> 'service_role' and coalesce(current_setting('role', true), '') <> 'service_role' then raise exception 'réservé au collecteur'; end if;
  insert into polls(stamp, found, error) values ('err-' || extract(epoch from now())::bigint, 0, left(p_error, 300))
  on conflict (stamp) do nothing;
end $$;

-- ---------- Console : validation d'une proposition (atomique) ----------

create or replace function public.approve_proposal(p_id bigint, ev jsonb) returns bigint
language plpgsql security invoker set search_path = public as $$
declare cur record; new_id bigint;
begin
  if not is_admin() then raise exception 'réservé aux administrateurs'; end if;
  select * into cur from proposals where id = p_id for update;
  if not found then raise exception 'Proposition introuvable'; end if;
  if cur.status <> 'pending' then raise exception 'Déjà traitée (%)', cur.status; end if;
  insert into events(proposal_id, title, summary, category, severity, place, lat, lon, occurred_at, points, urls)
  values (p_id, ev->>'title', coalesce(ev->>'summary',''), ev->>'category', (ev->>'severity')::int,
          coalesce(ev->>'place',''), (ev->>'lat')::float8, (ev->>'lon')::float8,
          coalesce((ev->>'occurred_at')::timestamptz, cur.first_seen),
          coalesce(ev->'points','[]'),
          case when jsonb_array_length(coalesce(ev->'urls','[]')) > 0 then ev->'urls'
               else coalesce((select jsonb_agg(u) from (select u from jsonb_array_elements(cur.data->'urls') u limit 5) s), '[]') end)
  returning id into new_id;
  update proposals set status = 'approved', decided_at = now() where id = p_id;
  return new_id;
end $$;

-- ---------- Console : chiffres du bandeau ----------

create or replace function public.admin_stats() returns jsonb
language plpgsql stable security invoker set search_path = public as $$
begin
  if not is_admin() then raise exception 'réservé aux administrateurs'; end if;
  return jsonb_build_object(
    'proposals', (select coalesce(jsonb_object_agg(status, n), '{}') from (select status, count(*) n from proposals group by status) s),
    'published', (select count(*) from events where status = 'published'),
    'last_poll', (select to_jsonb(p) from (select * from polls order by at desc limit 1) p));
end $$;

revoke all on function public.ingest_proposals(text, jsonb, int), public.log_poll_error(text) from public, anon, authenticated;
grant execute on function public.ingest_proposals(text, jsonb, int), public.log_poll_error(text) to service_role;
revoke all on function public.approve_proposal(bigint, jsonb), public.admin_stats() from public, anon;
grant execute on function public.approve_proposal(bigint, jsonb), public.admin_stats() to authenticated;
grant execute on function public.is_admin() to anon, authenticated;

-- ---------- Votre compte administrateur ----------
insert into public.admins(email) values ('VOTRE_EMAIL@exemple.fr') on conflict do nothing;
