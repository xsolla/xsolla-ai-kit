#!/usr/bin/env python3
"""Save the site's structure, data connections and localization before any plan or write.

It is the backup and the plan's source: reference pages are read from it. Shop Builder's
version history is not a backup, because restoring a version drops the data connections.

    python3 -I backup.py --out-dir .xsolla/xla-<UTC time>/backup [--config .xsolla/xla-pages.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xla_common as common  # noqa: E402


def load_backup(directory: Path) -> tuple[dict, dict, dict]:
    """(structure, connections, backup.json) of a saved backup, checked against its own hash."""
    directory = Path(directory)
    meta = common.load_json(directory / "backup.json", "backup")
    structure = common.load_json(directory / "structure.json", "backup structure")
    connections = common.load_json(directory / "connections.json", "backup connections")
    if common.site_fingerprint(structure, connections) != meta.get("fingerprint"):
        raise ValueError(f"{directory} was changed after it was saved")
    return structure, connections, meta


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=common.DEFAULT_CONFIG)
    args = parser.parse_args()
    try:
        config = common.load_config(args.config)
        common.check_cli_context(config)
        structure, connections = common.read_site(config["site_slug"])
        common.check_target(structure, config, for_write=False)
        localization = common.run_json("shopbuilder", "get-localization", "--slug", config["site_slug"])
    except (ValueError, common.CliError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    args.out_dir.mkdir(parents=True, exist_ok=True)
    common.write_json(args.out_dir / "structure.json", structure)
    common.write_json(args.out_dir / "connections.json", connections)
    common.write_json(args.out_dir / "localization.json", localization)
    meta = {
        "merchant_id": config["merchant_id"],
        "project_id": config["project_id"],
        "site_slug": config["site_slug"],
        "taken_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "published": common.is_published(structure),
        "pages": len(structure["pages"]),
        "connections": len(connections),
        "fingerprint": common.site_fingerprint(structure, connections),
    }
    common.write_json(args.out_dir / "backup.json", meta)
    print(json.dumps({"ok": True, "backup_dir": str(args.out_dir.resolve()), **meta}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
