from datetime import datetime
from src.reconciliation.models import ProviderPost, SnapshotPost


def test_monotonicity_snapshot_wins(engine):
    pa = [
        ProviderPost(
            id="1",
            url="u",
            views=45000,
            likes=0,
            comments=0,
            caption="c",
            account="a",
            posted_at=datetime.now(),
        )
    ]
    sn = [
        SnapshotPost(
            platform_id="1",
            views=46000,
            likes=0,
            scraped_at=datetime.now(),
            source="db",
        )
    ]

    report = engine.reconcile(pa, [], sn, [])
    assert report["posts"][0]["views"] == 46000
    assert report["posts"][0]["is_anomaly"] is True


def test_disappeared_post_retention(engine, fixtures):
    pa, pb, sn, asg = fixtures
    report = engine.reconcile(pa, pb, sn, asg)
    missing = next(p for p in report["posts"] if p["id"] == "7320111222")
    assert missing["status"] == "disappeared"
    assert "is_anomaly" in missing
