import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def warehouse():
    """Integration tests need the built warehouse (python run_all.py)."""
    from analysis.common import WAREHOUSE
    if not WAREHOUSE.exists():
        pytest.skip("warehouse not built; run `python run_all.py` first")
    return WAREHOUSE
