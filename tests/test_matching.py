from datetime import datetime
from src.reconciliation.models import ProviderPost


def test_url_id_extraction(engine):
    assert (
        engine.extract_id("https://www.tiktok.com/@u/video/7321456789") == "7321456789"
    )
    assert engine.extract_id("https://vm.tiktok.com/ZMrABC123/") is None


def test_caption_truncation_match(engine):
    full = "This is a long text with many dots..."
    truncated = "This is a long text with many..."
    assert engine._captions_match(full, truncated) is True


def test_is_same_post_collision_prevention(engine):
    p1 = ProviderPost(
        url="u1",
        caption="Text",
        account="@c1",
        posted_at=datetime(2025, 1, 1, 10, 0),
        views=10,
        likes=0,
        comments=0,
    )
    p2 = ProviderPost(
        url="u2",
        caption="Text",
        account="@c1",
        posted_at=datetime(2025, 1, 1, 11, 0),
        views=20,
        likes=0,
        comments=0,
    )
    assert engine._is_same_post(p1, p2) is False


def test_strict_account_match(engine):
    p1 = ProviderPost(
        url="u1",
        caption="C",
        account="@user",
        posted_at=datetime(2025, 1, 1),
        views=1,
        likes=0,
        comments=0,
    )
    p2 = ProviderPost(
        url="u2",
        caption="C",
        account="user",
        posted_at=datetime(2025, 1, 1),
        views=1,
        likes=0,
        comments=0,
    )
    assert engine._is_same_post(p1, p2) is False
