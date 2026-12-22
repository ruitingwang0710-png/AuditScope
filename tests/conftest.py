import os
import shutil
import sys

import pytest

# Allow tests to import modules from the parent directory.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# V4.5: a fixed master key for every test, so no key file is ever written
# into the project folder (protect.py reads AUDITSCOPE_MASTER_KEY first).
os.environ.setdefault("AUDITSCOPE_MASTER_KEY",
                      "YXVkaXRzY29wZS10ZXN0cy1vbmx5LWtleS0zMmJ5dGU=")


# V5.0 / V5.1: the 华辰 demo imported once per module, and a fresh copy of it per test
@pytest.fixture(scope="module")
def agents_master(tmp_path_factory):
    import db
    import demo_cn as D
    tmp = tmp_path_factory.mktemp("v50")
    path = str(tmp / "demo.db")
    db.init_db(path)
    c = db.connect(path)
    eid = D.import_demo(c, "tester", D.build_files(str(tmp / "files")))["engagement_id"]
    c.close()
    return path, eid


@pytest.fixture
def agents_demo(agents_master, tmp_path):
    import agents
    import db
    path = str(tmp_path / "e.db")
    shutil.copyfile(agents_master[0], path)
    c = db.connect(path)
    yield path, agents_master[1], c
    c.close()
    agents.JOBS.pop(path, None)
