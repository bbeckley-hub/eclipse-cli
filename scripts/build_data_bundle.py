#!/usr/bin/env python3
"""Build a deterministic ECLIPSE data archive and its independent SHA256 sidecar."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import zipfile
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VERSION = "0.1.0"
FIXED_TIMESTAMP = (1980, 1, 1, 0, 0, 0)
EXCLUDED_SUFFIXES = {".zip", ".sha256", ".pyc", ".tmp", ".bak"}


def _files(data_dir: Path) -> list[Path]:
    return sorted(
        path for path in data_dir.rglob("*")
        if path.is_file()
        and path.suffix not in EXCLUDED_SUFFIXES
        and not path.name.endswith("~")
        and not any(part.startswith(".") for part in path.relative_to(data_dir).parts)
    )


def _version(data_dir: Path, requested: Optional[str]) -> str:
    version_file = data_dir / "DATA_VERSION"
    installed = version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else ""
    version = requested or installed or DEFAULT_VERSION
    version = version.lstrip("v")
    if installed and installed.lstrip("v") != version:
        raise ValueError(f"DATA_VERSION is '{installed}', expected '{version}'")
    return version


def build_bundle(data_dir: Path, output: Path, version: Optional[str] = None) -> tuple[Path, Path, str]:
    data_dir = Path(data_dir).resolve()
    output = Path(output).resolve()
    if not data_dir.is_dir():
        raise ValueError(f"Data directory not found: {data_dir}")
    release_version = _version(data_dir, version)
    files = _files(data_dir)
    if not files and not (data_dir / "DATA_VERSION").is_file():
        raise ValueError(f"No data files found in {data_dir}")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        if not (data_dir / "DATA_VERSION").is_file():
            info = zipfile.ZipInfo("DATA_VERSION", date_time=FIXED_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            archive.writestr(info, release_version + "\n")
        for path in files:
            relative = path.relative_to(data_dir)
            info = zipfile.ZipInfo(str(relative), date_time=FIXED_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            with path.open("rb") as source, archive.open(info, "w") as target:
                shutil.copyfileobj(source, target, length=1024 * 1024)
    temporary.replace(output)
    digest = hashlib.sha256()
    with output.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    sidecar = Path(str(output) + ".sha256")
    temporary_sidecar = sidecar.with_name(sidecar.name + ".tmp")
    temporary_sidecar.write_text(f"{digest.hexdigest()}  {output.name}\n", encoding="utf-8")
    temporary_sidecar.replace(sidecar)
    return output, sidecar, digest.hexdigest()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build the ECLIPSE data bundle")
    parser.add_argument("--data-dir", default=str(ROOT / "data"))
    parser.add_argument("--output", default=str(ROOT / "eclipse_data_all.zip"))
    parser.add_argument("--version", default=None)
    args = parser.parse_args(argv)
    try:
        output, sidecar, digest = build_bundle(
            Path(args.data_dir), Path(args.output), args.version
        )
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(f"ECLIPSE bundle build failed: {error}", file=sys.stderr)
        return 1
    print(f"ECLIPSE data bundle: {output}")
    print(f"SHA256 sidecar: {sidecar}")
    print(f"{digest}  {output.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
