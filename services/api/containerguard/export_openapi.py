"""Export authoritative OpenAPI JSON schema without requiring live DB."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from containerguard.core.config import Settings
from containerguard.main import create_app


def main(argv: list[str] | None = None) -> int:
    """Write FastAPI OpenAPI JSON to the target path."""
    target = Path(argv[0]) if argv else Path("openapi.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    app = create_app(Settings(env="test"))
    schema = app.openapi()
    target.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote OpenAPI schema to {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
