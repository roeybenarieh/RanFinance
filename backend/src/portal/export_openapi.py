"""Write the API contract to backend/openapi.json (run after changing endpoints)."""

import json
import sys
from pathlib import Path

from portal.main import create_app

CONTRACT_PATH = Path(__file__).resolve().parents[2] / "openapi.json"


def render() -> str:
    schema = create_app(allowed_origin="https://example.invalid").openapi()
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def main() -> None:
    CONTRACT_PATH.write_text(render())
    print(f"Wrote {CONTRACT_PATH}", file=sys.stderr)


if __name__ == "__main__":
    main()
