CREATE TABLE glass_spans (
    code text PRIMARY KEY,
    park text NOT NULL,
    east_marker text NOT NULL,
    west_marker text NOT NULL,
    CHECK(east_marker<>west_marker)
);
CREATE TABLE dew_reference_windows (
    reference text PRIMARY KEY,
    span text NOT NULL REFERENCES glass_spans(code),
    surface_c numeric(5,2) NOT NULL,
    ambient_c numeric(5,2) NOT NULL,
    dew_c numeric(5,2) NOT NULL CHECK(dew_c<=ambient_c),
    wind_mps numeric(5,2) NOT NULL CHECK(wind_mps>=0),
    prior_wet boolean NOT NULL,
    wet_next boolean NOT NULL
);
CREATE TABLE span_checks (
    code text PRIMARY KEY,
    span text NOT NULL REFERENCES glass_spans(code),
    interval_start timestamptz NOT NULL,
    interval_end timestamptz NOT NULL CHECK(interval_end>interval_start),
    assigned_to text NOT NULL REFERENCES users(username)
);
CREATE TABLE field_humidity_windows (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    check_code text NOT NULL REFERENCES span_checks(code),
    sensor_ref text NOT NULL UNIQUE,
    observed_at timestamptz NOT NULL,
    surface_c numeric(5,2) NOT NULL,
    ambient_c numeric(5,2) NOT NULL,
    dew_c numeric(5,2) NOT NULL CHECK(dew_c<=ambient_c),
    wind_mps numeric(5,2) NOT NULL CHECK(wind_mps>=0),
    prior_wet boolean NOT NULL
);
