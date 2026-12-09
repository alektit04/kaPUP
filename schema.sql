-- KaPUP database. Paste this whole file into Supabase > SQL Editor and click Run.

create table if not exists students (
  id          text primary key,                 -- student number
  name        text not null,
  pw_salt     text not null,
  pw_hash     text not null,
  role        text not null default 'student',  -- 'owner' = class monitor
  last_login  timestamptz,
  subjects    jsonb not null default '{}'::jsonb,
  events      jsonb not null default '[]'::jsonb,
  extras      jsonb not null default '{}'::jsonb,
  created_at  timestamptz not null default now()
);

-- Lock the table so nobody can read it from outside the app.
-- The app uses the service key on the server, which is still allowed.
alter table students enable row level security;
