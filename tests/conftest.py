import pytest
import json
from src.reconciliation.engine import ReconciliationEngine
from src.reconciliation.models import ProviderPost, SnapshotPost, AccountAssignment


@pytest.fixture
def engine():
    return ReconciliationEngine()


@pytest.fixture
def fixtures():
    """Loads test data from JSON files"""
    with open("tests/fixtures/provider_a.json") as f:
        pa = [ProviderPost(**i) for i in json.load(f)]
    with open("tests/fixtures/provider_b.json") as f:
        pb = [ProviderPost(**i) for i in json.load(f)]
    with open("tests/fixtures/snapshot.json") as f:
        sn = [SnapshotPost(**i) for i in json.load(f)]
    with open("tests/fixtures/assignments.json") as f:
        asg = [AccountAssignment(**i) for i in json.load(f)]
    return pa, pb, sn, asg
