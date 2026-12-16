-- All timestamps are UTC. The same mature cohort feeds every window.
CREATE TEMP TABLE click_windows AS
WITH cohort AS (
    SELECT click_id, clicked_at, label_received_at
    FROM clicks
    WHERE clicked_at + INTERVAL '30 days' <= observed_through
),
windows(window_days) AS (VALUES (1), (7), (14), (30))
SELECT
    click_id,
    window_days,
    label_received_at IS NOT NULL
        AND label_received_at >= clicked_at
        AND label_received_at <= clicked_at + window_days * INTERVAL '1 day'
        AS labeled
FROM cohort CROSS JOIN windows;

SELECT
    window_days,
    count(*) AS eligible_clicks,
    count(*) FILTER (WHERE labeled) AS labeled_clicks
FROM click_windows
GROUP BY window_days
ORDER BY window_days;
