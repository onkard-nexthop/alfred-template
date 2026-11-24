"""Print the app's OpenAPI schema as JSON. Run from service/: python -m app.openapi_dump

It builds the schema from the route table. The app reads its data and state roots on import,
so both point at temp dirs. Nothing here reads the live repo or queue.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

box = Path(tempfile.mkdtemp(prefix="alfred-openapi-"))
(box / "data").mkdir()
os.environ["ALFRED_DATA_ROOT"] = str(box / "data")
os.environ["ALFRED_STATE_ROOT"] = str(box / "queue")

from .main import app


def main() -> None:
    json.dump(app.openapi(), sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
