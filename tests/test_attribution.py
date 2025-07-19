import pytest
from datetime import datetime, timezone


@pytest.mark.parametrize(
    "ts, expected",
    [
        (datetime(2025, 3, 14, 14, 59, 59, tzinfo=timezone.utc), "client_a"),
        (datetime(2025, 3, 14, 15, 0, 0, tzinfo=timezone.utc), "client_b"),
        (datetime(2025, 3, 14, 15, 0, 1, tzinfo=timezone.utc), "client_b"),
    ],
)
def test_attribution_cutoff(engine, fixtures, ts, expected):
    _, _, _, asg = fixtures
    assert engine.get_client_for_post("@creator1", ts, asg) == expected
