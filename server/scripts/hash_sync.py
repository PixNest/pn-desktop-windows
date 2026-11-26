#!/usr/bin/env python3
"""Utility to sync per-user media hashes from the PixNest server.

The script calls the `/api/media/hashes` endpoint repeatedly until `next_cursor`
becomes `None`, then writes the aggregated list to disk so clients can check for
existing content before uploading.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib import parse, request


def _fetch_page(base_url: str, token: str, limit: int, cursor: str | None) -> dict[str, Any]:
    params = {"limit": str(limit)}
    if cursor:
        params["cursor"] = cursor
    query = parse.urlencode(params)
    url = f"{base_url.rstrip('/')}/api/media/hashes?{query}"

    req = request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with request.urlopen(req) as resp:  # noqa: S310 - user-provided trusted URL
        return json.load(resp)


def sync_hashes(base_url: str, token: str, limit: int, output_path: Path) -> Path:
    cursor: str | None = None
    aggregated: list[dict[str, Any]] = []

    while True:
        page = _fetch_page(base_url, token, limit, cursor)
        aggregated.extend(page.get("items", []))
        cursor = page.get("next_cursor")
        if not cursor:
            break

    payload = {
        "synced_at": datetime.now(timezone.utc).isoformat(),
        "total": len(aggregated),
        "items": aggregated,
    }
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return output_path

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sync per-user media hashes")
    parser.add_argument("--base-url", required=True, help="Server base URL, e.g. https://host")
    parser.add_argument("--token", required=True, help="User access token")
    parser.add_argument(
        "--limit",
        type=int,
        default=1000,
        help="Number of hashes to request per page (max 5000)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("media_hashes.json"),
        help="Path to write the synced hash cache",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_path = sync_hashes(args.base_url, args.token, args.limit, args.output)
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
