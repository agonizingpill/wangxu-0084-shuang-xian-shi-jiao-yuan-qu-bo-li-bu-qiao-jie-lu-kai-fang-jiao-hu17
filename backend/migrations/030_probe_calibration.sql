-- A glass span may change its physical humidity probe once.  Historical
-- reference windows belong to the probe that recorded them, and readings
-- from a retired probe are not comparable with the active probe.
CREATE TABLE probes (
    ref text PRIMARY KEY,
    span text NOT NULL REFERENCES glass_spans(code),
    probe_version text NOT NULL,
    calibration_offset_c numeric(5,2) NOT NULL DEFAULT 0,
    registered_at timestamptz NOT NULL DEFAULT now(),
    retired_at timestamptz,
    UNIQUE(span, probe_version)
);
CREATE UNIQUE INDEX probes_one_active ON probes(span) WHERE retired_at IS NULL;

CREATE TABLE probe_switches (
    span text PRIMARY KEY REFERENCES glass_spans(code),
    from_ref text NOT NULL,
    from_probe_version text NOT NULL,
    to_ref text NOT NULL,
    to_probe_version text NOT NULL,
    switched_at timestamptz NOT NULL,
    recorded_by text NOT NULL REFERENCES users(username),
    recorded_at timestamptz NOT NULL DEFAULT now()
);

-- Note: from_ref/to_ref are plain text (not FKs) because an old probe may be
-- retired yet still referenced by the historical evidence trail.

-- Existing spans keep their historical archive under a legacy probe version.
INSERT INTO probes(ref, span, probe_version, calibration_offset_c)
SELECT 'LEGACY-' || code, code, 'legacy-' || code, 0
FROM glass_spans
ON CONFLICT (ref) DO NOTHING;

ALTER TABLE dew_reference_windows ADD COLUMN probe_version text;
UPDATE dew_reference_windows SET probe_version = 'legacy-' || span;
ALTER TABLE dew_reference_windows ALTER COLUMN probe_version SET NOT NULL;

ALTER TABLE field_humidity_windows ADD COLUMN probe_ref text;
ALTER TABLE field_humidity_windows ADD COLUMN probe_version text;
UPDATE field_humidity_windows AS w
SET probe_ref = p.ref, probe_version = p.probe_version
FROM span_checks AS c, probes AS p
WHERE c.code = w.check_code AND p.span = c.span AND p.retired_at IS NULL;

-- Signed openings keep the probability, archive digest and probe version that
-- were true at signing time; later probe changes never rewrite them.
ALTER TABLE span_openings ADD COLUMN wet_probability numeric(7,6);
ALTER TABLE span_openings ADD COLUMN probe_version text;
ALTER TABLE span_openings ADD COLUMN archive_sha256 text;
ALTER TABLE span_openings ADD COLUMN model_result jsonb;

UPDATE span_openings AS o
SET wet_probability = (j.result->>'wet_probability')::numeric,
    archive_sha256 = j.result->>'archive_sha256',
    model_result = j.result
FROM jobs AS j
WHERE j.id = o.model_job AND j.result IS NOT NULL AND j.result ? 'wet_probability';

UPDATE span_openings AS o
SET probe_version = w.probe_version
FROM jobs AS j
JOIN field_humidity_windows AS w ON w.id = (j.result->>'sample')::bigint
WHERE j.id = o.model_job AND j.result IS NOT NULL AND j.result ? 'sample'
  AND o.probe_version IS NULL;

-- One evaluation row per check and field reading: a retried report reuses the
-- queued/succeeded job instead of appending a duplicate.
ALTER TABLE jobs ADD COLUMN dedupe_key text;
CREATE UNIQUE INDEX jobs_dedupe_key ON jobs(dedupe_key);

-- Reports built on a retired probe are retained as evidence but flagged.
ALTER TABLE jobs ADD COLUMN invalidated_at timestamptz;
ALTER TABLE jobs ADD COLUMN invalid_reason text;
