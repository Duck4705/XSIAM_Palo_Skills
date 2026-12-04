import os
from pathlib import Path


def storage_root():
    return Path(os.environ.get("XSIAM_HOME", str(Path.home() / ".xsiam"))).resolve()


MAX_ROWS = 1000
MAX_BYTES = 512 * 1024
MAX_TIMEOUT = 120
MAX_RANGE_DAYS = 31
