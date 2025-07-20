# Challenge 07: The 1.3M View Gap Investigation

## Executive Summary
Client dashboard shows 2.1M views vs 3.4M actual platform count - 1.3M gap growing over weeks. Evidence points to dashboard API "optimization" as primary suspect.

## Ranked Root Causes (7 total)

### #1: Dashboard API Optimization (1 week ago)
**Evidence:** Gap appeared/worsened after API "optimization" last week. Incorrect SQL aggregation is most probable cause for sudden massive discrepancy.

**Mechanism:** Faulty JOIN or missing COALESCE in optimized query excludes recent snapshots or double-counts exclusions. Common anti-patterns:
- `LEFT JOIN` instead of `INNER JOIN` returning NULLs
- `GROUP BY` on wrong columns causing duplicate exclusion
- Window function with incorrect `PARTITION BY` clause

**Probability:** 85% - Timing matches perfectly, query optimization is classic source of aggregation errors.

### #2: Account Reassignment Logic (6 weeks ago)
**Evidence:** 3 accounts reassigned 6 weeks ago, gap growing since.

**Mechanism:** Attribution query doesn't correctly handle assignment log timestamps. Posts published during assignment gaps fall into attribution black holes.

**Probability:** 70% - Logic errors in temporal joins are common, especially with overlapping assignments.

### #3: Banned/Unbanned Account Recovery (3 weeks ago)
**Evidence:** 2 accounts banned then unbanned 3 weeks ago.

**Mechanism:** Scraper stopped for banned accounts and never automatically resumed. Manual recovery missed, causing silent data loss.

**Probability:** 60% - Silent failures in automated systems are frequent, especially after status changes.

### #4: Cron Migration (4 weeks ago)
**Evidence:** Cron server migrated 4 weeks ago.

**Mechanism:** New cron environment missing environment variables or has different timezone handling, causing partial runs.

**Probability:** 45% - Migration issues are common but usually cause immediate failures, not gradual gaps.

### #5: Redis/BullMQ Job Loss
**Evidence:** Task queue system could be losing jobs.

**Mechanism:** Redis memory pressure or BullMQ configuration causing job expiration before processing.

**Probability:** 30% - Would cause random gaps, not systematic 1.3M discrepancy.

### #6: Provider API Rate Limiting
**Evidence:** External scraping providers might be throttling.

**Mechanism:** Rate limits causing partial data returns, system treating partial as complete.

**Probability:** 25% - Would affect all clients equally, not specific to this client.

### #7: Database Connection Pool Exhaustion
**Evidence:** High concurrent load might be dropping connections.

**Mechanism:** Failed writes silently ignored, system reports success.

**Probability:** 15% - Would cause widespread issues, not client-specific.

## Diagnostic Queries (Top 3)

### Query #1: API Optimization Verification
```sql
-- Compare raw snapshots vs dashboard optimized query
WITH raw_views AS (
  SELECT 
    client_id,
    SUM(COALESCE(metric_value, 0)) as total_raw_views
  FROM metric_snapshots 
  WHERE metric_name = 'views'
    AND scraped_at >= '2026-02-17'  -- 4 weeks back
  GROUP BY client_id
),
dashboard_views AS (
  -- Replicate the optimized dashboard query
  SELECT 
    client_id,
    SUM(views) as total_dashboard_views
  FROM client_view_summary  -- Or whatever the optimized view uses
  WHERE date >= '2026-02-17'
  GROUP BY client_id
)
SELECT 
  r.client_id,
  r.total_raw_views,
  d.total_dashboard_views,
  r.total_raw_views - d.total_dashboard_views as gap_size
FROM raw_views r
LEFT JOIN dashboard_views d ON r.client_id = d.client_id
WHERE ABS(r.total_raw_views - d.total_dashboard_views) > 1000
ORDER BY gap_size DESC;
```

### Query #2: Account Reassignment Gap Detection
```sql
-- Find posts in assignment attribution gaps
WITH assignment_periods AS (
  SELECT 
    account,
    client,
    "from" as valid_from,
    COALESCE("to", '9999-12-31') as valid_to,
    LAG("to") OVER (PARTITION BY account ORDER BY "from") as prev_to
  FROM account_assignment_log
),
assignment_gaps AS (
  SELECT 
    account,
    prev_to as gap_start,
    "from" as gap_end
  FROM assignment_periods
  WHERE prev_to IS NOT NULL 
    AND "from" > prev_to
    AND "from" - prev_to > INTERVAL '1 minute'
)
SELECT 
  p.account,
  p.posted_at,
  g.gap_start,
  g.gap_end,
  p.views
FROM posts p
JOIN assignment_gaps g ON p.account = g.account
WHERE p.posted_at BETWEEN g.gap_start AND g.gap_end
ORDER BY p.views DESC;
```

### Query #3: Monotonicity Failure Detection
```sql
-- Find posts with decreasing view counts (violates monotonicity)
WITH view_changes AS (
  SELECT 
    post_id,
    scraped_at,
    metric_value as views,
    LAG(metric_value) OVER (PARTITION BY post_id ORDER BY scraped_at) as prev_views,
    LAG(metric_value) OVER (PARTITION BY post_id ORDER BY scraped_at) - metric_value as decrease_amount
  FROM metric_snapshots
  WHERE metric_name = 'views'
)
SELECT 
  post_id,
  scraped_at,
  views,
  prev_views,
  decrease_amount
FROM view_changes
WHERE decrease_amount > 0
ORDER BY decrease_amount DESC
LIMIT 100;
```

## Permanent Fixes

### Data Integrity Constraints
```sql
-- Add monotonicity constraint
ALTER TABLE metric_snapshots 
ADD CONSTRAINT metric_monotonic_check 
CHECK (
  metric_value >= (
    COALESCE(
      LAG(metric_value) OVER (
        PARTITION BY post_id, metric_name 
        ORDER BY scraped_at
      ), 
      metric_value
    )
  )
);

-- Add client attribution constraint
ALTER TABLE posts 
ADD CONSTRAINT client_assignment_check 
CHECK (
  EXISTS (
    SELECT 1 FROM account_assignment_log 
    WHERE account = posts.account 
      AND posted_at BETWEEN "from" AND COALESCE("to", '9999-12-31')
  )
);
```

### Observability: Daily Reconciliation Report
```sql
-- Automated daily check
CREATE OR REPLACE VIEW daily_reconciliation_report AS
WITH daily_totals AS (
  SELECT 
    DATE(scraped_at) as scrape_date,
    SUM(CASE WHEN metric_name = 'views' THEN metric_value ELSE 0 END) as raw_views,
    COUNT(DISTINCT post_id) as posts_scraped
  FROM metric_snapshots
  WHERE scraped_at >= CURRENT_DATE - INTERVAL '7 days'
  GROUP BY DATE(scraped_at)
),
dashboard_comparison AS (
  SELECT 
    date as dashboard_date,
    total_views as dashboard_views
  FROM client_daily_metrics  -- Dashboard optimized view
  WHERE date >= CURRENT_DATE - INTERVAL '7 days'
)
SELECT 
  COALESCE(d.scrape_date, c.dashboard_date) as date,
  d.raw_views,
  c.dashboard_views,
  d.raw_views - COALESCE(c.dashboard_views, 0) as discrepancy,
  CASE 
    WHEN ABS(d.raw_views - COALESCE(c.dashboard_views, 0)) > 10000 
    THEN 'ALERT'
    ELSE 'OK'
  END as status
FROM daily_totals d
FULL OUTER JOIN dashboard_comparison c ON d.scrape_date = c.dashboard_date
ORDER BY date DESC;
```

### Schema Change: Immutable Client Attribution
```sql
-- Add client_id snapshot at scrape time
ALTER TABLE metric_snapshots 
ADD COLUMN client_id_snapshot VARCHAR(50) NOT NULL DEFAULT 'unknown';

-- Update existing records
UPDATE metric_snapshots ms
SET client_id_snapshot = al.client
FROM account_assignment_log al
WHERE ms.account = al.account
  AND ms.posted_at BETWEEN al."from" AND COALESCE(al."to", '9999-12-31');

-- Create trigger for future scrapes
CREATE OR REPLACE FUNCTION set_client_snapshot()
RETURNS TRIGGER AS $$
BEGIN
  NEW.client_id_snapshot = (
    SELECT client 
    FROM account_assignment_log 
    WHERE account = NEW.account
      AND NEW.posted_at BETWEEN "from" AND COALESCE("to", '9999-12-31')
    LIMIT 1
  );
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trigger_set_client_snapshot
BEFORE INSERT ON metric_snapshots
FOR EACH ROW EXECUTE FUNCTION set_client_snapshot();
```

## Immediate Action Plan

1. **Run Query #1** immediately to confirm API optimization is the culprit
2. **Roll back** to previous dashboard query if gap confirmed
3. **Implement monotonicity constraints** to prevent future regressions  
4. **Deploy daily reconciliation alert** to catch gaps within 24 hours
5. **Audit account reassignment logic** for temporal join correctness

## First Diagnostic to Run

Execute Query #1 (API Optimization Verification) - this will immediately confirm or eliminate the #1 suspect based on the timing evidence from last week's deployment.
