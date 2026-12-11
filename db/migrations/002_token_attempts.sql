-- Every request for a call token, so /api/token can limit wrong passcodes and calls.
-- The IP address is stored only as a hash.
create table token_attempts (
  id          bigint generated always as identity primary key,
  ip_hash     text not null,
  succeeded   boolean not null,
  created_at  timestamptz not null default now()
);

create index token_attempts_ip_hash_created_at on token_attempts (ip_hash, created_at);
create index token_attempts_created_at on token_attempts (created_at);
