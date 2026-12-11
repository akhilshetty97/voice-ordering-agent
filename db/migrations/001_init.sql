-- Orders the agent submits, and one record per call for debugging and evals.

-- One row per submitted order. The agent inserts it inside submit_order.
create table orders (
  id               uuid primary key,              -- Order.id
  short_number     text not null,                 -- "B270C6", what the caller hears
  status           text not null default 'submitted'
                   check (status in ('submitted', 'ready', 'picked_up', 'cancelled')),
  customer_name    text not null,
  callback_number  text not null,
  subtotal_cents   integer not null,
  tax_cents        integer not null,
  total_cents      integer not null,
  flags            jsonb not null default '[]',   -- allergy / callback notes for the kitchen
  created_at       timestamptz not null default now(),
  ready_at         timestamptz not null           -- created_at + pickup_minutes
);

-- One row per line, named and priced at the time of the order,
-- so a later menu change doesn't rewrite old orders.
create table order_lines (
  order_id          uuid not null references orders(id) on delete cascade,
  line_id           text not null,                -- "L1"
  item_id           text not null,
  item_name         text not null,                -- "Margherita"
  size_id           text not null,
  modifier_ids      text[] not null default '{}',
  removals          text[] not null default '{}',
  quantity          integer not null check (quantity between 1 and 20),
  notes             text not null default '',
  unit_price_cents  integer not null,
  primary key (order_id, line_id)
);

-- One row per call, written when the call ends. The columns are copies of what evals
-- filter and sort on; the full session report is kept untouched in `report`.
create table call_records (
  session_id        text primary key,             -- LiveKit room id (RM_...), as on the dashboard
  job_id            text not null,
  order_id          uuid references orders(id),   -- null if nothing was submitted
  environment       text not null check (environment in ('cloud', 'console')),
  agent_version     text,                         -- which deployment handled the call
  sdk_version       text not null,                -- the report format can change between SDK versions
  started_at        timestamptz not null,
  ended_at          timestamptz not null,
  end_reason        text not null,                -- end_call / silence / time_limit / llm_failure / caller_hung_up
  close_reason      text,                         -- LiveKit's own close reason
  order_status      text not null check (order_status in ('draft', 'read_back', 'submitted')),
  llm_model         text not null,
  stt_model         text not null,
  tts_model         text not null,
  user_turns        integer not null,
  e2e_latency_p50   real,                         -- seconds, end of speech to agent speaking
  e2e_latency_p95   real,
  usage             jsonb,                        -- tokens, TTS characters, STT seconds
  errors            jsonb not null default '[]',
  report            jsonb not null                -- the whole session report
);

create index orders_created_at on orders (created_at);
create index call_records_started_at on call_records (started_at);
