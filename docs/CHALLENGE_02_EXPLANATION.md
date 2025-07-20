# Challenge 02: Schema Design - Append-Only Enforcement

## Structural Append-Only Constraint (200 words)

The schema enforces append-only metrics at the database level through PostgreSQL RULE objects:

```sql
CREATE RULE no_update_metrics AS ON UPDATE TO metric_snapshots DO INSTEAD NOTHING;
CREATE RULE no_delete_metrics AS ON DELETE TO metric_snapshots DO INSTEAD NOTHING;
```

**How This Works:**

Rules intercept DML statements before execution. When application code attempts `UPDATE metric_snapshots SET views = 50000 WHERE id = 123`, PostgreSQL:
1. Matches the UPDATE statement against defined rules
2. Executes `DO INSTEAD NOTHING` (silently discards the operation)
3. Returns success to the application (no error thrown)

This prevents accidental metric overwrites even if application code is buggy. Updates and deletes are structurally impossible, not just discouraged by convention.

**Why Not Triggers:**

Triggers execute AFTER statement evaluation and can be bypassed with `DISABLE TRIGGER`. Rules execute BEFORE and cannot be disabled without ALTER TABLE privileges. For append-only enforcement, rules provide stronger guarantees.

**Alternative:** Check constraints cannot enforce "no updates" (only validate data values). Row-level security policies could work but add complexity. Rules are the simplest solution for this specific requirement.

**Limitations:** Superusers can still modify data directly. Production systems should combine rules with restricted database credentials where workers have INSERT-only grants on metric_snapshots.

## High Water Mark Query Design

The schema supports "best-known value" reporting through aggregation:

```sql
SELECT
    c.name AS client_name,
    SUM(max_metrics.peak_views) AS total_views
FROM clients c
JOIN account_assignments aa ON c.id = aa.client_id
JOIN posts p ON aa.account_id = p.account_id
JOIN (
    SELECT post_id, MAX(views) AS peak_views
    FROM metric_snapshots
    GROUP BY post_id
) max_metrics ON p.id = max_metrics.post_id
WHERE p.posted_at >= aa.assigned_at
  AND (aa.unassigned_at IS NULL OR p.posted_at < aa.unassigned_at)
GROUP BY c.name;
```

This correctly attributes posts to clients based on account ownership at post time, using the highest recorded view count for each post.

## Immutable Post-Account Linking

Posts are linked to accounts via `account_id` foreign key at creation. Account reassignments create new rows in `account_assignments` but never modify `posts.account_id`. Historical metrics remain attributed to the correct client through temporal join conditions on `posted_at`.
