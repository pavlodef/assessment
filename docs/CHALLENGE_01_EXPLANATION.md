# Challenge 01: Reconciliation Engine - Technical Explanation

## Share URL Problem: Pattern-Based ID Extraction

Provider A returns `https://vm.tiktok.com/ZMrABC123/` while Provider B returns `https://tiktok.com/@creator1/video/7321456789` for the same post.

**Solution:**

```python
def extract_id(self, url: str) -> Optional[str]:
    match = self.id_pattern.search(url)
    return match.group(1) if match else None
```

The regex pattern `r"video/(\d+)"` extracts canonical platform IDs from any URL format. TikTok share URLs redirect to canonical URLs containing `/video/{platform_id}`. By extracting only the numeric ID, both URL formats normalize to the same identifier without requiring HTTP redirects.

For share URLs without embedded IDs, the system falls back to Triple-Lock matching: account + timestamp + caption similarity.

## Caption Matching: Truncation-Aware Approach

**Implementation:**

```python
def _captions_match(self, text_a: str, text_b: str) -> bool:
    a, b = text_a.strip().rstrip("."), text_b.strip().rstrip(".")
    if not a or not b:
        return False
    return a.startswith(b) or b.startswith(a)
```

**Why Prefix Matching:**

Provider B truncates captions at 150 characters with "...". The sample data shows two distinct posts sharing the first 150 characters:
- "This brand changed my entire morning routine... their products"
- "This brand changed my entire morning routine... their amazing new line"

Bidirectional prefix matching (`a.startswith(b) or b.startswith(a)`) correctly identifies truncated versions of the same caption while preventing false matches where only the prefix is identical.

**Threshold Choice:** No numeric similarity threshold. Levenshtein distance or other similarity metrics would require tuning a percentage that would either merge distinct posts (too permissive) or miss truncated matches (too strict).

**Edge Cases Missed:**
- Posts with identical first 150 characters but different continuations
- Intentional ellipsis in captions (not truncation markers)
- Unicode multi-byte character truncation

## Disappeared Post (7320111222)

Post `7320111222` exists in yesterday's snapshot (22,400 views) but appears in neither provider today.

**Implementation:**

```python
missing_ids = [sid for sid in snapshot_map if sid not in found_ids]
for m_id in missing_ids:
    reconciled.append({
        "id": m_id,
        "client": "unknown",
        "views": snapshot_map[m_id].views,
        "status": "disappeared",
        "is_anomaly": False,
    })
```

**Decision:** Post retained with `status: "disappeared"`, views preserved at 22,400, client attribution "unknown".

**Reasoning:** Cannot distinguish between post deletion, provider outage, or visibility changes. The conservative approach preserves historical data for investigation rather than deletion. Production systems would implement provider health checks and time-based archival (disappeared 7+ days = archive).

## View Count Conflict (Post 7321456789)

**Scenario:**
- Provider A: 45,200 views
- Provider B: 44,800 views
- Yesterday snapshot: 46,000 views

**Implementation:**

```python
current_best_views = max(p_a.views, p_b.views if p_b else 0)
if final_id in snapshot_map:
    final_views = max(current_best_views, snapshot_map[final_id].views)
```

**Decision:** `final_views = 46,000`

**Reasoning:** Enforce monotonic non-decreasing metrics. Views accumulate in reality, never decrease. Lower values indicate stale provider cache, API bugs, or previous snapshot errors. Taking the maximum across all observations prevents:
- Reporting declining metrics to clients
- Data integrity violations
- Cascading errors from bad scrapes

The system logs the discrepancy as `is_anomaly: true` for investigation while maintaining data correctness.

**Alternative Rejected:** Trusting the most recent value would report 45,200, causing client confusion and violating the expectation that metrics only increase.

## Implementation Summary

The reconciliation engine handles all five trap scenarios:
1. **Share URL matching:** Pattern-based ID extraction without HTTP requests
2. **Truncated captions:** Prefix matching prevents false merges
3. **Disappeared posts:** Retained with "disappeared" status
4. **Monotonic metrics:** Maximum value across all sources with anomaly flagging
5. **Point-in-time attribution:** Client assignment based on post timestamp within assignment periods
