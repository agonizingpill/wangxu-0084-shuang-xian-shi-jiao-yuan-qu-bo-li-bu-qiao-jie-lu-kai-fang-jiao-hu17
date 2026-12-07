CREATE TABLE wiped_panels (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    check_code text NOT NULL REFERENCES span_checks(code),
    cloth_card text NOT NULL UNIQUE,
    wiped_at timestamptz NOT NULL,
    checked_at timestamptz NOT NULL CHECK(checked_at>=wiped_at+interval '8 minutes'),
    water_marks integer NOT NULL CHECK(water_marks>=0),
    wiped_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE gate_head_checks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    wipe bigint NOT NULL REFERENCES wiped_panels(id),
    side text NOT NULL CHECK(side IN ('east','west')),
    marker text NOT NULL,
    gate_state text NOT NULL CHECK(gate_state IN ('clear','closed')),
    inspected_at timestamptz NOT NULL,
    head_ref text NOT NULL UNIQUE,
    checked_by text NOT NULL REFERENCES users(username)
);
CREATE TABLE span_openings (
    check_code text PRIMARY KEY REFERENCES span_checks(code),
    model_job bigint NOT NULL REFERENCES jobs(id),
    wipe bigint NOT NULL REFERENCES wiped_panels(id),
    east_check bigint NOT NULL REFERENCES gate_head_checks(id),
    west_check bigint NOT NULL REFERENCES gate_head_checks(id),
    handoff_ref text NOT NULL UNIQUE,
    signed_by text NOT NULL REFERENCES users(username),
    signed_at timestamptz NOT NULL DEFAULT now()
);
