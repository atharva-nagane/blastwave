create table operators (
    id text primary key,
    name text not null unique,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

create table incidents (
    id text primary key,
    title text not null,
    started_at text not null,
    ended_at text,
    alert_name text not null,
    source text not null check (source in ('injected', 'observed')),
    fault_kind text,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

create table investigations (
    id text primary key,
    incident_id text not null references incidents(id),
    root_cause text,
    confidence real,
    evidence_chain text not null default '[]',
    status text not null check (status in ('running', 'concluded', 'failed')) default 'running',
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    completed_at text
);

create table drills (
    id text primary key,
    title text not null,
    difficulty text not null check (difficulty in ('easy', 'medium', 'hard')),
    scenario_env text not null,
    fault_kind text not null,
    fault_params text not null default '{}',
    rubric text not null,
    narrative text not null,
    source_incident_id text references incidents(id),
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

create table sessions (
    id text primary key,
    drill_id text not null references drills(id),
    operator_id text not null references operators(id),
    started_at text not null,
    submitted_at text,
    root_cause_submitted text,
    mitigation_action text,
    evidence_cited text not null default '[]',
    score_correctness real,
    score_evidence real,
    score_speed real,
    score_method real,
    score_total real,
    created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

create table schedule (
    operator_id text not null references operators(id),
    fault_category text not null,
    ease real not null default 2.5,
    interval_days integer not null default 1,
    due_date text not null,
    reps integer not null default 0,
    primary key (operator_id, fault_category)
);

create table fault_verifications (
    id text primary key,
    fault_kind text not null,
    target_project text not null,
    expected_signature text not null,
    observed_signature text,
    passed integer not null default 0,
    run_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);

create index idx_investigations_incident on investigations(incident_id);
create index idx_sessions_drill on sessions(drill_id);
create index idx_sessions_operator on sessions(operator_id);
create index idx_drills_fault_kind on drills(fault_kind);
