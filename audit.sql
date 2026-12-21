-- Input: clicks, with the four CSV columns read as VARCHAR.
-- Parse offsets before converting to UTC wall time for 24-hour arithmetic.
SET TimeZone = 'UTC';
CREATE OR REPLACE TEMP MACRO audit_utc(raw_value) AS (
    CASE WHEN regexp_full_match(trim(raw_value::VARCHAR),
        '[0-9]{4}-[0-9]{2}-[0-9]{2}[ T]([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9]([.][0-9]{1,6})?(Z|[+-]([01][0-9]|2[0-3])(:?[0-5][0-9])?)?')
    THEN try_cast(trim(raw_value::VARCHAR) AS TIMESTAMPTZ) AT TIME ZONE 'UTC'
    END
);

CREATE OR REPLACE TEMP TABLE audit_rows AS
SELECT
    nullif(trim(click_id::VARCHAR), '') AS click_id,
    audit_utc(clicked_at) AS clicked_at,
    audit_utc(observed_through) AS observed_through,
    audit_utc(label_received_at) AS received_at,
    nullif(trim(label_received_at::VARCHAR), '') IS NOT NULL AS receipt_supplied
FROM clicks;

-- Validate every row before filtering, including records with short follow-up.
SELECT CASE
    WHEN count(*) FILTER (WHERE click_id IS NULL) > 0 THEN error('Missing click_id')
    WHEN count(*) FILTER (WHERE clicked_at IS NULL) > 0 THEN error('Invalid clicked_at')
    WHEN count(*) FILTER (WHERE observed_through IS NULL) > 0 THEN error('Invalid observed_through')
    WHEN count(*) FILTER (WHERE observed_through < clicked_at) > 0 THEN error('Cutoff before click')
END FROM audit_rows;

CREATE OR REPLACE TEMP TABLE audit_clicks AS
SELECT
    click_id,
    min(clicked_at) AS clicked_at,
    min(observed_through) AS observed_through,
    min(received_at) FILTER (
        WHERE received_at BETWEEN clicked_at AND observed_through
    ) AS first_received_at,
    min(clicked_at) <> max(clicked_at)
        OR min(observed_through) <> max(observed_through) AS conflicting_times
FROM audit_rows
GROUP BY click_id;

SELECT CASE WHEN bool_or(conflicting_times)
    THEN error('Conflicting clicked_at or observed_through for the same click_id')
END FROM audit_clicks;

CREATE OR REPLACE TEMP TABLE audit_windows AS
SELECT * FROM (VALUES (1), (7), (14), (30)) AS w(window_days);

CREATE OR REPLACE TEMP TABLE click_windows AS
SELECT
    click_id,
    window_days,
    coalesce(first_received_at <= clicked_at + window_days * INTERVAL '1 day', false)
        AS labeled
FROM audit_clicks CROSS JOIN audit_windows
WHERE clicked_at + INTERVAL '30 days' <= observed_through;

-- Preserve all four deadlines even when no clicks qualify.
SELECT
    window_days,
    count(click_id) AS eligible_clicks,
    count(*) FILTER (WHERE labeled) AS labeled_clicks
FROM audit_windows LEFT JOIN click_windows USING (window_days)
GROUP BY window_days
ORDER BY window_days;
