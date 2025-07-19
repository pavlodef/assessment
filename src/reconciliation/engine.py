import re
from datetime import datetime
from typing import List, Optional, Dict, Any
from .models import ProviderPost, SnapshotPost, AccountAssignment


class ReconciliationEngine:
    """Expert-level engine for social media data reconciliation with multi-factor matching"""

    def __init__(self):
        self.id_pattern = re.compile(r"video/(\d+)")

    def extract_id(self, url: str) -> Optional[str]:
        match = self.id_pattern.search(url)
        return match.group(1) if match else None

    def _captions_match(self, text_a: str, text_b: str) -> bool:
        """Truncation-aware caption matching"""
        a, b = text_a.strip().rstrip("."), text_b.strip().rstrip(".")
        if not a or not b:
            return False
        return a.startswith(b) or b.startswith(a)

    def _is_same_post(self, p_a: ProviderPost, p_b: ProviderPost) -> bool:
        """The 'Triple-Lock' identification logic to prevent incorrect merges"""
        id_a = self.extract_id(p_a.url) or p_a.id
        id_b = self.extract_id(p_b.url) or p_b.id

        if id_a and id_b and id_a == id_b:
            return True

        if p_a.account == p_b.account:
            time_diff = abs((p_a.posted_at - p_b.posted_at).total_seconds())
            if time_diff < 60:
                if self._captions_match(p_a.caption, p_b.caption):
                    return True

        return False

    def get_client_for_post(
        self, account: str, posted_at: datetime, assignments: List[AccountAssignment]
    ) -> str:
        """Point-in-time attribution with exclusive upper bound [from, to)"""
        for s in assignments:
            if s.account == account:
                if posted_at >= s.from_date and (
                    s.to_date is None or posted_at < s.to_date
                ):
                    return s.client
        return "unassigned"

    def reconcile(
        self,
        provider_a: List[ProviderPost],
        provider_b: List[ProviderPost],
        snapshots: List[SnapshotPost],
        assignments: List[AccountAssignment],
    ) -> Dict[str, Any]:
        """Main pipeline: normalizes, merges, and detects data integrity issues"""
        reconciled = []
        found_ids = set()
        snapshot_map = {s.platform_id: s for s in snapshots}

        for p_a in provider_a:
            p_id = self.extract_id(p_a.url) or p_a.id

            p_b = next((p for p in provider_b if self._is_same_post(p_a, p)), None)

            final_id = (
                p_id
                or (self.extract_id(p_b.url) if p_b else None)
                or (p_b.id if p_b else None)
            )
            if final_id:
                found_ids.add(final_id)

            current_best_views = max(p_a.views, p_b.views if p_b else 0)
            final_views = current_best_views

            if final_id in snapshot_map:
                final_views = max(current_best_views, snapshot_map[final_id].views)

            client = self.get_client_for_post(p_a.account, p_a.posted_at, assignments)

            reconciled.append(
                {
                    "id": final_id,
                    "client": client,
                    "views": final_views,
                    "is_anomaly": final_views > current_best_views,
                    "status": "active",
                    "original_url": p_a.url,
                }
            )

        missing_ids = [sid for sid in snapshot_map if sid not in found_ids]
        for m_id in missing_ids:
            reconciled.append(
                {
                    "id": m_id,
                    "client": "unknown",
                    "views": snapshot_map[m_id].views,
                    "status": "disappeared",
                    "is_anomaly": False,
                }
            )

        return {
            "posts": reconciled,
            "anomalies_found": any(r["is_anomaly"] for r in reconciled),
            "missing_count": len(missing_ids),
        }
