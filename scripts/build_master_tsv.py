#!/usr/bin/env python3
"""Build the ECLIPSE master TSV and its validation manifest."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eclipse_data import write_master


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build the ECLIPSE master table")
    parser.add_argument(
        "--data-dir",
        "--data-root",
        dest="data_dir",
        default=None,
        help="ECLIPSE data directory, or a repository root containing data/",
    )
    parser.add_argument("--out", default=None, help="Output master TSV path")
    parser.add_argument("--version", default=None, help="Data release version")
    args = parser.parse_args(argv)

    if args.data_dir:
        root = Path(args.data_dir).expanduser().resolve()
        data_dir = root / "data" if (root / "data").is_dir() else root
    else:
        data_dir = ROOT / "data"
    output = Path(args.out).expanduser().resolve() if args.out else None
    try:
        master, manifest, report = write_master(data_dir, output, args.version)
    except (OSError, ValueError) as error:
        print(f"eclipse master build failed: {error}", file=sys.stderr)
        return 1
    print(f"Written master: {master} ({report['rows']:,} rows × {report['columns']} columns)")
    print(f"Written manifest: {manifest}")
    print(f"Master SHA256: {report['master_sha256']}")
    stats = report["stats"]
    print(
        f"Metadata rows: {stats['metadata_rows']:,}; typing accessions: "
        f"{stats['typing_accessions']:,}; typing-only rows: {stats['typing_only_rows']:,}"
    )
    if stats["unresolved_typing_accessions"]:
        print(
            f"Unresolved typing accessions: {len(stats['unresolved_typing_accessions']):,}",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
