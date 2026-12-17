import os
import sys

# Allow tests to import modules from the parent directory.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# V4.5: a fixed master key for every test, so no key file is ever written
# into the project folder (protect.py reads AUDITSCOPE_MASTER_KEY first).
os.environ.setdefault("AUDITSCOPE_MASTER_KEY",
                      "YXVkaXRzY29wZS10ZXN0cy1vbmx5LWtleS0zMmJ5dGU=")
