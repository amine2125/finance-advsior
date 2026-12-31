import os
import tempfile

import pytest

os.environ.setdefault("ULYSSE_RECHERCHE_WEB", "0")   # no network in tests: research tools say « données insuffisantes »

# deterministic tests: the datapack built from the kit, a fixed « today », no refresh of the data
os.environ["ULYSSE_LIVE_DIR"] = os.path.join(tempfile.gettempdir(), "ulysse-tests-no-live-data")
os.environ["ULYSSE_ASOF"] = "2026-11-14"
os.environ["ULYSSE_ACTUALISATION"] = "0"

from ulysse.config import DATAPACK_DIR


def pytest_collection_modifyitems(config, items):
    if not (DATAPACK_DIR / "meta.json").exists():
        skip = pytest.mark.skip(reason="datapack not built (run `make data`)")
        for item in items:
            if "datapack" in item.keywords:
                item.add_marker(skip)


@pytest.fixture(scope="session")
def dp():
    from ulysse.data.datapack import Datapack
    return Datapack()
