"""Regenerate packages/protocol/*.schema.json from the desktop agent's models.

Usage (from the repo root, with the desktop venv active):
    python scripts/gen_protocol_schemas.py
"""

from __future__ import annotations

from pathlib import Path

from jarvis_desktop.protocol.schemas import build_schemas, render

OUT = Path(__file__).resolve().parent.parent / "packages" / "protocol"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, schema in build_schemas().items():
        (OUT / name).write_text(render(schema), encoding="utf-8")
        print(f"wrote {OUT / name}")


if __name__ == "__main__":
    main()
