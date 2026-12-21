#!/usr/bin/env python3
"""Command-line interface for the ECLIPSE Escherichia coli database."""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Optional

import pandas as pd

from eclipse_data import (
    BASE_COLUMNS,
    MANIFEST_NAME,
    MASTER_NAME,
    NA_VALUES,
    TYPING_COLUMNS,
    accession_key,
    build_master_rows,
    find_data_file,
    is_assembly_accession,
    metadata_file,
    module_file,
    normalize_accession,
    pair_key,
    read_table,
    sha256_file,
)

if sys.platform != "win32" and hasattr(signal, "SIGPIPE"):
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)

__version__ = "0.1.0"
__author__ = "Brown Beckley"
__affiliation__ = "University of Ghana Medical School, Accra, Ghana"
__license__ = "MIT"

DATA_REPO = "bbeckley-hub/argus-data"
DATA_ASSET_NAME = "eclipse_data_all.zip"
DATA_TAG_PREFIX = "eclipse-data-"

EXT_MAP = {
    "tsv": ".tsv",
    "csv": ".csv",
    "json": ".json",
    "accession": ".txt",
    "sra": "_sra_runs.txt",
    "biosample": "_biosamples.txt",
    "bioproject": "_bioprojects.txt",
}
VALID_FORMATS = set(EXT_MAP)
SRA_FORMATS = {"sra", "biosample", "bioproject"}

LINEAGE_SIGNATURES = {
    "ST131": {"st": "131", "phylogroup": "B2", "fimh": "30", "serotype": "O25b:H4"},
    "ST10": {"st": "10", "phylogroup": "A", "fimh": "1"},
    "ST73": {"st": "73", "phylogroup": "B2"},
    "ST95": {"st": "95", "phylogroup": "B2"},
    "ST127": {"st": "127", "phylogroup": "B2"},
    "ST69": {"st": "69", "phylogroup": "D"},
    "ST38": {"st": "38", "phylogroup": "D"},
    "ST405": {"st": "405", "phylogroup": "D"},
    "ST58": {"st": "58", "phylogroup": "B1"},
    "ST410": {"st": "410", "phylogroup": "A"},
}


class _Palette:
    CODES = {
        "RESET": "\033[0m",
        "BOLD": "\033[1m",
        "DIM": "\033[2m",
        "ITALIC": "\033[3m",
        "UNDER": "\033[4m",
        "RED": "\033[91m",
        "GREEN": "\033[92m",
        "YELLOW": "\033[93m",
        "BLUE": "\033[94m",
        "MAGENTA": "\033[95m",
        "CYAN": "\033[96m",
        "GOLD": "\033[33m",
        "GRAY": "\033[90m",
    }

    def __init__(self, enabled: bool):
        self.enabled = enabled

    def __getattr__(self, name: str) -> str:
        return self.CODES.get(name, "") if self.enabled else ""


def _supports_color(stream) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False


C = _Palette(_supports_color(sys.stderr))
CO = _Palette(_supports_color(sys.stdout))

ECLIPSE_ASCII = r"""
  _____ _   _ _____ _   _ ___
 |_   _| \ | |_   _| \ | |_ _|
   | |  \ \| | | | |  \\| || |
   | | | |\\  | | | | |\\  || |
   |_| |_| \_| |_| |_| \_|___|
"""


def print_banner(quiet: bool = False) -> None:
    if quiet or not _supports_color(sys.stderr):
        return
    print(f"{C.GOLD}{C.BOLD}{ECLIPSE_ASCII}{C.RESET}", file=sys.stderr)
    print(
        f"{C.CYAN}  ECLIPSE  ·  E. coli Library for Integrated Pathogen Surveillance and Epidemiology  ·  v{__version__}{C.RESET}",
        file=sys.stderr,
    )
    print(f"{C.DIM}  {__affiliation__}  ·  MIT License{C.RESET}", file=sys.stderr)
    print("", file=sys.stderr)


def log_loading(message: str) -> None:
    print(f"{C.CYAN}🔍  {message}{C.RESET}", file=sys.stderr)


def log_found(count: int) -> None:
    print(f"{C.GREEN}{C.BOLD}✨  Found {count:,} matching accessions{C.RESET}", file=sys.stderr)


def log_debug(message: str) -> None:
    print(f"{C.GRAY}    [debug] {message}{C.RESET}", file=sys.stderr)


def log_error(message: str) -> None:
    print(f"{C.RED}{C.BOLD}❌  {message}{C.RESET}", file=sys.stderr)


def log_warn(message: str) -> None:
    print(f"{C.YELLOW}⚠️   {message}{C.RESET}", file=sys.stderr)


def log_info(message: str) -> None:
    print(f"{C.CYAN}ℹ️   {message}{C.RESET}", file=sys.stderr)


def log_write(path: Path, rows: int, fmt: str) -> None:
    print(
        f"{C.GREEN}💾{C.RESET}  {C.CYAN}{path}{C.RESET}  "
        f"{C.DIM}({rows:,} rows · {fmt.upper()}){C.RESET}",
        file=sys.stderr,
    )


def debug_step(label: str, frame: pd.DataFrame, enabled: bool) -> None:
    if enabled:
        log_debug(f"{label}: {len(frame):,} rows")


def print_footer(quiet: bool = False, count_mode: bool = False) -> None:
    if quiet:
        return
    line = f"{C.GRAY}{'─' * 76}{C.RESET}"
    print("", file=sys.stderr)
    print(line, file=sys.stderr)
    if count_mode:
        print(
            f"{C.CYAN}  🧬  https://argus-db.org/eclipse/  ·  eclipse --about  ·  eclipse --help{C.RESET}",
            file=sys.stderr,
        )
    else:
        print(f"{C.GOLD}{C.BOLD}  🧬  ECLIPSE-CLI{C.RESET}", file=sys.stderr)
        print(f"{C.CYAN}  🌐  Web     {C.RESET}https://argus-db.org/eclipse/", file=sys.stderr)
        print(f"{C.GOLD}  ⭐  Star    {C.RESET}https://github.com/bbeckley-hub/eclipse-cli", file=sys.stderr)
        print(f"{C.RED}  🐛  Bugs    {C.RESET}https://github.com/bbeckley-hub/eclipse-cli/issues", file=sys.stderr)
    print(line, file=sys.stderr)


def _xdg_data_home() -> Optional[Path]:
    if sys.platform == "win32":
        value = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        return Path(value) / "eclipse" if value else None
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "eclipse"
    value = os.environ.get("XDG_DATA_HOME")
    return Path(value) / "eclipse" if value else Path.home() / ".local" / "share" / "eclipse"


def _get_data_dir_candidates(explicit: Optional[str] = None) -> list[Path]:
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser().resolve())
    environment = os.environ.get("ECLIPSE_DATA_DIR")
    if environment:
        candidates.append(Path(environment).expanduser().resolve())
    xdg = _xdg_data_home()
    if xdg:
        candidates.append(xdg)
    candidates.extend([
        Path.home() / ".eclipse" / "data",
        Path.cwd() / "data",
        Path.cwd(),
        Path(sys.prefix) / "share" / "eclipse" / "data",
    ])
    return candidates


def _is_data_dir(path: Path) -> bool:
    try:
        if find_data_file(path, "master/eclipse_all.tsv", "eclipse_all.tsv"):
            return True
        return metadata_file(path) is not None
    except (OSError, PermissionError):
        return False


def find_data_dir(explicit: Optional[str] = None) -> Optional[Path]:
    for candidate in _get_data_dir_candidates(explicit):
        if _is_data_dir(candidate):
            return candidate
        for child in (candidate / "eclipse-data", candidate / "eclipse_data", candidate / "eclipse_data_all"):
            if _is_data_dir(child):
                return child
    return None


def read_tsv(path: Path) -> pd.DataFrame:
    rows, header, _ = read_table(path, repair_mlst=Path(path).name.startswith("mlst_all"))
    return pd.DataFrame(rows, columns=header, dtype=str).fillna("")


def read_manifest(data_dir: Path) -> dict:
    path = find_data_file(data_dir, f"master/{MANIFEST_NAME}", MANIFEST_NAME)
    if path is None:
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_master(data_dir: Path) -> pd.DataFrame:
    path = find_data_file(data_dir, f"master/{MASTER_NAME}", MASTER_NAME)
    if path is not None:
        frame = read_tsv(path)
    else:
        rows, columns, _ = build_master_rows(data_dir)
        frame = pd.DataFrame(rows, columns=columns, dtype=str).fillna("")
    for column in BASE_COLUMNS + TYPING_COLUMNS:
        if column not in frame.columns:
            frame[column] = ""
    frame["accession"] = frame["accession"].map(normalize_accession)
    if "canonical_accession" not in frame.columns or not frame["canonical_accession"].astype(str).str.strip().any():
        frame["canonical_accession"] = frame["accession"]
    else:
        canonical = _series(frame, "canonical_accession")
        frame["canonical_accession"] = [
            normalize_accession(value) if str(value).strip() else accession
            for value, accession in zip(canonical, frame["accession"])
        ]
    return frame


def _series(frame: pd.DataFrame, column: str) -> pd.Series:
    if column not in frame.columns:
        return pd.Series("", index=frame.index, dtype=str)
    return frame[column].fillna("").astype(str)


def _parts(value: object) -> list[str]:
    return [part.strip() for part in str(value).split(",") if part.strip()]


def _apply_or(
    frame: pd.DataFrame,
    value: object,
    predicate,
    label: str,
    debug: bool,
) -> pd.DataFrame:
    mask = pd.Series(False, index=frame.index, dtype=bool)
    for part in _parts(value):
        part_mask = predicate(frame, part).fillna(False).astype(bool)
        mask = mask.astype(bool) | part_mask.astype(bool)
    result = frame[mask]
    debug_step(label, result, debug)
    return result


def _norm_st(value: object) -> str:
    return re.sub(r"^ST[\s_-]*", "", str(value).strip(), flags=re.IGNORECASE).strip()


def _norm_phylogroup(value: object) -> str:
    text = re.sub(r"^CLERMONT[\s_-]*", "", str(value).strip(), flags=re.IGNORECASE)
    return re.sub(r"\s+", "", text).upper()


def _canonical_o_text(text: str) -> str:
    if text == "O25B" or text.startswith("O25B:"):
        return "O25" + text[4:]
    return text


def _norm_serotype(value: object) -> str:
    text = re.sub(r"\s+", "", str(value).strip()).upper()
    if ":" in text and not text.startswith(("O", "UNKNOWN")):
        text = "O" + text
    return _canonical_o_text(text)


def _norm_o(value: object) -> str:
    text = re.sub(r"\s+", "", str(value).strip()).upper()
    if text and not text.startswith(("O", "UNKNOWN")):
        text = "O" + text
    return _canonical_o_text(text)


def _norm_h(value: object) -> str:
    text = re.sub(r"\s+", "", str(value).strip()).upper()
    if text and not text.startswith(("H", "UNKNOWN")):
        text = "H" + text
    return text


def _norm_fumc(value: object) -> str:
    text = re.sub(r"\s+", "", str(value).strip()).upper()
    text = re.sub(r"^FUMC", "", text)
    return "FUMC" + text if text else ""


def _norm_fimh(value: object) -> str:
    text = re.sub(r"\s+", "", str(value).strip()).upper()
    text = re.sub(r"^FIMH", "", text)
    return "FIMH" + text if text else ""


def _exact_predicate(column: str, normalizer):
    def predicate(frame: pd.DataFrame, value: object) -> pd.Series:
        target = normalizer(value)
        return _series(frame, column).map(lambda item: normalizer(item) == target)
    return predicate


def _country_predicate(frame: pd.DataFrame, value: object) -> pd.Series:
    query = str(value).strip().lower()
    country = _series(frame, "country").str.strip().str.lower()
    raw = _series(frame, "country_raw").str.strip().str.lower()
    mask = (country == query) | (raw == query)
    mask |= raw.str.startswith(query + ":") | raw.str.startswith(query + ",")
    if query in {"usa", "us", "united states"}:
        mask |= country.isin({"usa", "us", "united states"}) | raw.isin({"usa", "us", "united states"})
    if query in {"uk", "united kingdom"}:
        mask |= country.isin({"uk", "united kingdom"}) | raw.isin({"uk", "united kingdom"})
    return mask


def _contains_predicate(column: str, raw_column: Optional[str] = None):
    def predicate(frame: pd.DataFrame, value: object) -> pd.Series:
        query = str(value).strip().lower()
        mask = _series(frame, column).str.lower().str.contains(query, regex=False, na=False)
        if raw_column:
            mask |= _series(frame, raw_column).str.lower().str.contains(query, regex=False, na=False)
        return mask
    return predicate


def _year_predicate(frame: pd.DataFrame, value: object) -> pd.Series:
    text = str(value).strip()
    years = _series(frame, "year").str.extract(r"^(\d{4})", expand=False).fillna("")
    match = re.fullmatch(r"(\d{4})\s*-\s*(\d{4})", text)
    if match:
        start, end = match.groups()
        if start > end:
            raise ValueError(f"Invalid year range: {text}")
        return (years >= start) & (years <= end)
    if not re.fullmatch(r"\d{4}", text):
        raise ValueError(f"Invalid year or year range: {text}")
    return years == text


def _gene_column(frame: pd.DataFrame, module: str) -> str:
    aliases = {
        "amr": ("gene", "Gene", "gene_name", "Element symbol"),
        "vfdb": ("gene", "Gene", "gene_name"),
        "plasmid": ("gene", "replicon", "Replicon", "plasmid", "Plasmid"),
        "mutation": ("gene_symbol", "gene", "Mutation", "mutation"),
    }[module]
    for alias in aliases:
        if alias in frame.columns:
            return alias
    lowered = {column.lower(): column for column in frame.columns}
    for alias in aliases:
        if alias.lower() in lowered:
            return lowered[alias.lower()]
    raise ValueError(f"No gene-name column found in the {module} table")


def _gene_normalize(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def _gene_hit_sets(frame: pd.DataFrame, module: str, genes: list[str]) -> list[set[str]]:
    column = _gene_column(frame, module)
    if "accession" not in frame.columns:
        raise ValueError(f"No accession column found in the {module} table")
    vocabulary = _series(frame, column)
    normalized_vocabulary = vocabulary.map(_gene_normalize)
    normalized_genes = [_gene_normalize(gene) for gene in genes]
    if any(not gene for gene in normalized_genes):
        raise ValueError(f"Gene names in --{module} must contain letters or digits")
    unknown = [
        gene for gene, normalized in zip(genes, normalized_genes)
        if not normalized_vocabulary.str.contains(normalized, regex=False, na=False).any()
    ]
    if unknown:
        examples = sorted({value for value in vocabulary if value})[:8]
        raise ValueError(
            f"Unknown gene(s) in {module}_all.tsv: {', '.join(unknown)}. "
            f"Examples: {', '.join(examples)}"
        )
    accessions = _series(frame, "accession").map(normalize_accession)
    result = []
    for normalized in normalized_genes:
        mask = normalized_vocabulary.str.contains(normalized, regex=False, na=False)
        result.append({
            normalize_accession(accession)
            for accession in accessions[mask]
            if is_assembly_accession(accession)
        })
    return result


def _combine_hit_sets(sets: list[set[str]], match_all: bool) -> set[str]:
    if not sets:
        return set()
    if not match_all:
        return set().union(*sets)
    keys = [{accession_key(accession) for accession in values} for values in sets]
    common = set.intersection(*keys) if keys else set()
    return {
        accession
        for values in sets
        for accession in values
        if accession_key(accession) in common
    }


def _row_key_mask(frame: pd.DataFrame, accessions: set[str]) -> pd.Series:
    if not accessions:
        return pd.Series(False, index=frame.index)
    normalized = _series(frame, "accession").map(normalize_accession)
    exact = normalized.isin(accessions)
    present = set(normalized)
    exact_pairs = {
        pair_key(accession) for accession in accessions
        if accession in present and pair_key(accession)
    }
    fallback_pairs = {
        pair_key(accession) for accession in accessions if pair_key(accession)
    } - exact_pairs
    mask = exact
    if fallback_pairs:
        for column in ("canonical_accession", "gca_accession", "gcf_accession"):
            if column in frame.columns:
                keys = _series(frame, column).map(pair_key)
                mask |= keys.isin(fallback_pairs)
    return mask


def _apply_gene_filters(
    frame: pd.DataFrame,
    data_dir: Path,
    args: argparse.Namespace,
) -> pd.DataFrame:
    active = [
        (module, _parts(getattr(args, module)))
        for module in ("amr", "vfdb", "plasmid", "mutation")
        if getattr(args, module)
    ]
    if not active:
        return frame
    hit_sets = {}
    for module, genes in active:
        path = module_file(data_dir, module, gene=True)
        if path is None:
            raise FileNotFoundError(
                f"The {module} table was not found in {data_dir}; install a complete ECLIPSE data bundle"
            )
        gene_frame = read_tsv(path)
        hit_sets[module] = _gene_hit_sets(gene_frame, module, genes)
        debug_step(
            f"--{module} {','.join(genes)} ({len(gene_frame):,} annotation rows)",
            frame,
            args.debug,
        )
    if args.any:
        accessions = set().union(*(set().union(*sets) for sets in hit_sets.values()))
        result = frame[_row_key_mask(frame, accessions)]
        debug_step("--any gene union", result, args.debug)
        return result
    for module, sets in hit_sets.items():
        accessions = _combine_hit_sets(sets, match_all=True)
        result = frame[_row_key_mask(frame, accessions)]
        debug_step(f"--{module} ALL", result, args.debug)
        frame = result
    return frame


def serialize(frame: pd.DataFrame, fmt: str) -> str:
    if fmt == "accession":
        return "".join(f"{value}\n" for value in _series(frame, "accession"))
    if fmt == "tsv":
        return frame.to_csv(sep="\t", index=False, lineterminator="\n")
    if fmt == "csv":
        return frame.to_csv(index=False, lineterminator="\n")
    if fmt == "json":
        return frame.to_json(orient="records", indent=2, force_ascii=False)
    if fmt in SRA_FORMATS:
        columns = {
            "sra": ("sra_run", "sra", "run", "sra_accession"),
            "biosample": ("biosample",),
            "bioproject": ("bioproject",),
        }[fmt]
        values = set()
        for column in columns:
            for value in _series(frame, column):
                for piece in str(value).split(","):
                    piece = piece.strip()
                    if piece and piece.upper() not in NA_VALUES and piece not in {"—", "-"}:
                        values.add(piece)
        return "".join(f"{value}\n" for value in sorted(values))
    raise ValueError(f"Unknown format: {fmt}")


def resolve_output_paths(base_output: str, formats: list[str]) -> dict[str, Path]:
    path = Path(base_output)
    text = str(path)
    for extension in sorted(EXT_MAP.values(), key=len, reverse=True):
        if text.endswith(extension):
            text = text[: -len(extension)]
            break
    else:
        if path.suffix in {".txt", ".tsv", ".csv", ".json"}:
            text = str(path.with_suffix(""))
    return {fmt: Path(text + EXT_MAP[fmt]) for fmt in formats}


def _version_str() -> str:
    base = f"ECLIPSE-CLI v{__version__} — {__affiliation__}"
    try:
        data_dir = find_data_dir()
        if data_dir:
            manifest = read_manifest(data_dir)
            version_file = data_dir / "DATA_VERSION"
            version = manifest.get("version") or (
                version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else "unknown"
            )
            rows = manifest.get("rows")
            base += f"\n Data version: {version}"
            if rows:
                base += f"  ({int(rows):,} master rows)"
            base += f"  ({data_dir})"
    except Exception:
        pass
    return base


HELP_EPILOG = f"""
{CO.GOLD}{CO.BOLD}  QUICK EXAMPLES{CO.RESET}

  $ eclipse --st 131 --count
  $ eclipse --lineage ST131 --country USA --source blood -o st131_blood.txt
  $ eclipse --serotype O157:H7 --vfdb stx1,stx2 --count
  $ eclipse --amr blaCTX-M-15,tetA --any --format tsv,accession -o esbl
  $ eclipse --config query.json

  eclipse --examples      Full example gallery
  eclipse --about         Author and project information
  eclipse init            Install or refresh the ECLIPSE data bundle
"""

EXAMPLES_GALLERY = f"""
{CO.CYAN}{CO.BOLD}  ECLIPSE CLI — Example Queries{CO.RESET}

  {CO.CYAN}$ eclipse --st 131 --count{CO.RESET}
  {CO.CYAN}$ eclipse --phylogroup B2 --count{CO.RESET}
  {CO.CYAN}$ eclipse --serotype O157:H7 --vfdb stx1,stx2 --count{CO.RESET}
  {CO.CYAN}$ eclipse --fumc 14 --fimh 30 --count{CO.RESET}
  {CO.CYAN}$ eclipse --amr blaCTX-M-15,tetA --any --count{CO.RESET}
  {CO.CYAN}$ eclipse --plasmid IncFIA --count{CO.RESET}
  {CO.CYAN}$ eclipse --mutation gyrA_S83L --count{CO.RESET}
  {CO.CYAN}$ eclipse --country Ghana --source blood --year 2015-2025 --count{CO.RESET}
  {CO.CYAN}$ eclipse --st 131 --format tsv,accession -o st131_results{CO.RESET}
  {CO.CYAN}$ eclipse --lineage ST131 --country Japan --count{CO.RESET}
"""

ABOUT_TEXT = f"""
{CO.CYAN}{CO.BOLD}  ECLIPSE — E. coli Library for Integrated Pathogen Surveillance and Epidemiology{CO.RESET}

  Author:      {__author__}
  Affiliation: {__affiliation__}
  License:     {__license__}
  Version:     v{__version__}

  Web: https://argus-db.org/eclipse/
  Source: https://github.com/bbeckley-hub/eclipse-cli
"""

LIST_FIELDS = {
    "st": "mlst_st",
    "phylogroup": "phylogroup",
    "serotype": "serotype",
    "o": "o_type",
    "h": "h_type",
    "fumc": "fumc_type",
    "fimh": "fimh_type",
    "country": "country",
    "continent": "continent",
    "region": "region",
    "source": "source",
    "host": "host",
    "year": "year",
}


def cmd_list(field: str, data_dir: Path, top: int = 50) -> int:
    column = LIST_FIELDS.get(field.lower())
    if column is None:
        log_error(f"Unknown field '{field}'. Available: {', '.join(sorted(LIST_FIELDS))}")
        return 1
    frame = load_master(data_dir)
    values = _series(frame, column).str.strip()
    values = values[~values.str.upper().isin(NA_VALUES)]
    counts = values.value_counts()
    print(f"{field}: {len(counts):,} unique values")
    for value, count in counts.head(top).items():
        print(f"  {value:<40} {count:>10,}")
    return 0


def _download_with_progress(url: str, destination: Path) -> None:
    print(f"{C.CYAN}📥{C.RESET}  Downloading...", file=sys.stderr)

    def hook(blocks: int, block_size: int, total_size: int) -> None:
        if total_size <= 0:
            return
        percent = min(100, int(100 * blocks * block_size / total_size))
        print(f"    {percent:3d}%", file=sys.stderr, end="\r")

    urllib.request.urlretrieve(url, str(destination), reporthook=hook)
    print("", file=sys.stderr)


def _latest_data_tag() -> Optional[str]:
    url = f"https://api.github.com/repos/{DATA_REPO}/releases?per_page=100"
    try:
        request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            releases = json.load(response)
    except Exception:
        return None
    for release in releases:
        tag = release.get("tag_name", "")
        if tag.startswith(DATA_TAG_PREFIX):
            return tag
    return None


def _resolve_data_url(version: Optional[str]) -> tuple[str, str]:
    if version and version.lower() not in {"latest", "main"}:
        tag = version.strip()
        if not tag.startswith("v") and not tag.startswith(DATA_TAG_PREFIX):
            tag = "v" + tag
        if not tag.startswith(DATA_TAG_PREFIX):
            tag = DATA_TAG_PREFIX + tag
    else:
        tag = _latest_data_tag()
    if tag:
        base = f"https://github.com/{DATA_REPO}/releases/download/{tag}/{DATA_ASSET_NAME}"
    else:
        base = f"https://github.com/{DATA_REPO}/releases/latest/download/{DATA_ASSET_NAME}"
    return base, base + ".sha256"


def _resolve_init_target(output: Optional[str]) -> Path:
    if output:
        return Path(output).expanduser().resolve()
    environment = os.environ.get("ECLIPSE_DATA_DIR")
    if environment:
        return Path(environment).expanduser().resolve()
    for candidate in _get_data_dir_candidates():
        if _is_data_dir(candidate) and os.access(candidate, os.W_OK):
            return candidate
    xdg = _xdg_data_home()
    return xdg if xdg else Path.home() / ".eclipse" / "data"


def _installed_data_version(target: Path) -> str:
    version_file = target / "DATA_VERSION"
    if version_file.is_file():
        return version_file.read_text(encoding="utf-8").strip() or "unknown"
    manifest = read_manifest(target)
    return manifest.get("version") or "unknown"


def _verify_checksum(zip_path: Path, expected: str) -> None:
    actual = sha256_file(zip_path)
    if expected.strip().lower() != actual.lower():
        raise ValueError(f"Checksum mismatch: expected {expected.strip()}, got {actual}")


def _safe_extract(zip_path: Path, target: Path) -> int:
    with zipfile.ZipFile(zip_path, "r") as archive:
        infos = archive.infolist()
        paths = [PurePosixPath(info.filename) for info in infos]
        if any(path.is_absolute() or ".." in path.parts for path in paths):
            raise ValueError("Refusing to extract an archive with unsafe paths")
        file_paths = [path for info, path in zip(infos, paths) if not info.is_dir()]
        roots = {path.parts[0] for path in file_paths if len(path.parts) > 1}
        strip_root = (
            roots.pop()
            if len(roots) == 1 and file_paths and all(len(path.parts) > 1 for path in file_paths)
            else ""
        )
        count = 0
        for info, path in zip(infos, paths):
            parts = path.parts[1:] if strip_root and path.parts and path.parts[0] == strip_root else path.parts
            if not parts:
                continue
            destination = target.joinpath(*parts)
            if info.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info, "r") as source, destination.open("wb") as output:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
            count += 1
        return count


def cmd_init(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="eclipse init", description="Install the ECLIPSE data bundle")
    parser.add_argument("-o", "--output", "--path", "--data-dir", dest="output")
    parser.add_argument("-v", "--version", dest="version")
    parser.add_argument("-f", "--from-file", dest="from_file")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--allow-unverified", action="store_true")
    parser.add_argument("-q", "--quiet", action="store_true")
    args = parser.parse_args(argv)
    target = _resolve_init_target(args.output)
    if not args.quiet:
        print_banner()
    if _is_data_dir(target) and not args.force and not args.from_file and not args.version:
        print(f"{C.GREEN}✓{C.RESET}  Data already installed at {target}", file=sys.stderr)
        print(f"    Installed version: {_installed_data_version(target)}", file=sys.stderr)
        return 0
    target.mkdir(parents=True, exist_ok=True)
    temporary_zip = None
    try:
        if args.from_file:
            zip_path = Path(args.from_file).expanduser().resolve()
            if not zip_path.is_file():
                log_error(f"Local zip not found: {zip_path}")
                return 1
            sidecar = Path(str(zip_path) + ".sha256")
            if sidecar.is_file():
                _verify_checksum(zip_path, sidecar.read_text(encoding="utf-8").split()[0])
                print(f"{C.GREEN}✓{C.RESET}  Checksum verified", file=sys.stderr)
            elif args.allow_unverified:
                log_warn(f"No checksum sidecar ({sidecar.name}); proceeding with --allow-unverified")
            else:
                log_error(f"No checksum sidecar ({sidecar.name}); refusing to install")
                return 1
        else:
            zip_url, sha_url = _resolve_data_url(args.version)
            print(f"{C.CYAN}📥{C.RESET}  Downloading ECLIPSE data", file=sys.stderr)
            print(f"    URL: {zip_url}", file=sys.stderr)
            temporary_dir = Path(tempfile.mkdtemp(prefix="eclipse-init-"))
            temporary_zip = temporary_dir / DATA_ASSET_NAME
            zip_path = temporary_zip
            try:
                _download_with_progress(zip_url, zip_path)
            except Exception as error:
                log_error(f"Download failed: {error}")
                return 1
            expected = None
            try:
                with urllib.request.urlopen(sha_url, timeout=30) as response:
                    expected = response.read().decode().split()[0]
            except Exception as error:
                if not args.allow_unverified:
                    log_error(f"Checksum file could not be downloaded: {error}")
                    return 1
                log_warn(f"Checksum unavailable; proceeding with --allow-unverified: {error}")
            if expected is not None:
                try:
                    _verify_checksum(zip_path, expected)
                except ValueError as error:
                    log_error(str(error))
                    return 1
                print(f"{C.GREEN}✓{C.RESET}  Checksum verified", file=sys.stderr)
        count = _safe_extract(zip_path, target)
        if not _is_data_dir(target):
            log_error("The archive did not contain a recognizable ECLIPSE data directory")
            return 1
        print(
            f"{C.GREEN}✓{C.RESET}  Data installed → {target}\n"
            f"    Version: {_installed_data_version(target)}\n    Files:   {count}",
            file=sys.stderr,
        )
        return 0
    except (OSError, ValueError, IndexError, zipfile.BadZipFile) as error:
        log_error(str(error))
        return 1
    finally:
        if temporary_zip and temporary_zip.exists():
            try:
                temporary_zip.unlink()
                temporary_zip.parent.rmdir()
            except OSError:
                pass


def _config_attr(key: str, args: argparse.Namespace, valid_keys: list[str]) -> Optional[str]:
    normalized = key.strip().lower().replace("-", "_")
    if hasattr(args, normalized):
        return normalized
    for candidate in valid_keys:
        if normalized == candidate.lower().replace("-", "_"):
            return candidate
    compact = re.sub(r"[^a-z0-9_]+", "", normalized)
    for candidate in valid_keys:
        if compact == re.sub(r"[^a-z0-9_]+", "", candidate.lower().replace("-", "_")):
            return candidate
    return None


def _cli_given_dests(argv: list[str], parser: argparse.ArgumentParser) -> set[str]:
    flag_map = {}
    for action in parser._actions:
        if action.dest == "help":
            continue
        for option in action.option_strings:
            flag_map[option.split("=", 1)[0]] = action.dest
    given = set()
    for token in argv:
        option = token.split("=", 1)[0]
        if option in flag_map:
            given.add(flag_map[option])
    return given


def _apply_config(
    config: dict,
    args: argparse.Namespace,
    parser: argparse.ArgumentParser,
    cli_override: set[str],
) -> set[str]:
    valid_keys = [action.dest for action in parser._actions if action.dest != "help"]
    string_keys = {
        "st", "phylogroup", "serotype", "o", "h", "fumc", "fimh",
        "amr", "vfdb", "plasmid", "mutation", "country", "continent",
        "region", "source", "host", "year", "lineage", "format", "output",
    }
    configured = set()
    for key, value in config.items():
        attribute = _config_attr(key, args, valid_keys)
        if attribute is None:
            raise ValueError(f"Unknown config key '{key}'. Valid keys: {', '.join(sorted(valid_keys))}")
        if attribute in cli_override:
            log_info(f"CLI flag overrides config for '{key}'")
            continue
        if attribute in string_keys:
            value = ",".join(str(item).strip() for item in value) if isinstance(value, list) else str(value).strip()
        setattr(args, attribute, value)
        configured.add(attribute)
    return configured


def _apply_lineage(args: argparse.Namespace, cli_given: set[str], configured: set[str]) -> None:
    if not args.lineage:
        return
    key = args.lineage.upper().replace("-", "").replace("_", "")
    signature = LINEAGE_SIGNATURES.get(key)
    if signature is None:
        raise ValueError(f"Unknown lineage '{args.lineage}'. Available: {', '.join(LINEAGE_SIGNATURES)}")
    log_info(f"Applying lineage signature: {args.lineage}")
    for field, value in signature.items():
        if field not in cli_given and field not in configured:
            setattr(args, field, value)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="ECLIPSE CLI — query Escherichia coli genomes from your terminal.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--config", "-c", help="JSON config file with query parameters")
    parser.add_argument("--data-dir", default=None, help="Path to the ECLIPSE data directory")
    parser.add_argument("--debug", action="store_true", help="Show row counts after each filter")
    parser.add_argument("--quiet", "-q", action="store_true", help="Suppress banner and footer")
    parser.add_argument("--examples", action="store_true", help="Print example queries and exit")
    parser.add_argument("--about", action="store_true", help="Print project information and exit")
    parser.add_argument("--list", metavar="FIELD", help="List values for a master-table field")
    parser.add_argument("--version", action="version", version=_version_str())

    typing = parser.add_argument_group("Typing filters")
    typing.add_argument("--st", help="MLST sequence type (131 or ST131)")
    typing.add_argument("--phylogroup", help="Clermont phylogroup (A, B1, B2, C, D, E, F)")
    typing.add_argument("--serotype", help="Full serotype (for example O157:H7)")
    typing.add_argument("--o", help="O-antigen only (for example 157 or O157)")
    typing.add_argument("--h", help="H-flagellin only (for example 4 or H4)")
    typing.add_argument("--fumc", help="fumC allele (for example 14 or fumC14)")
    typing.add_argument("--fimh", help="fimH type (for example 30 or fimH30)")
    typing.add_argument("--lineage", help="Pre-defined lineage signature (for example ST131)")

    genes = parser.add_argument_group("Gene content")
    genes.add_argument("--amr", help="AMR gene(s), comma-separated")
    genes.add_argument("--vfdb", help="VFDB virulence gene(s), comma-separated")
    genes.add_argument("--plasmid", help="Plasmid replicon(s), comma-separated")
    genes.add_argument("--mutation", help="Point mutation(s), comma-separated")
    genes.add_argument("--any", action="store_true", help="Match ANY requested gene instead of ALL")

    metadata = parser.add_argument_group("Epidemiological metadata")
    metadata.add_argument("--country", help="Country of origin")
    metadata.add_argument("--continent", help="Continent (Africa, Europe, Asia, ...)")
    metadata.add_argument("--region", help="Region or sub-country location")
    metadata.add_argument("--source", help="Isolation source (for example blood)")
    metadata.add_argument("--host", help="Host species")
    metadata.add_argument("--year", help="Collection year or range (2019 or 2015-2023)")
    metadata.add_argument("--has-sra", action="store_true", help="Only rows with an SRA run column value")

    output = parser.add_argument_group("Output options")
    output.add_argument("--format", "-f", default="accession", help="Comma-separated output formats")
    output.add_argument("--output", "-o", default="stdout", help="Output base path")
    output.add_argument("--count", action="store_true", help="Print only the matching row count")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] in {"init", "setup"}:
        return cmd_init(argv[1:])
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.examples:
        print_banner(args.quiet)
        print(EXAMPLES_GALLERY)
        print_footer(args.quiet, count_mode=True)
        return 0
    if args.about:
        print_banner(args.quiet)
        print(ABOUT_TEXT)
        print_footer(args.quiet, count_mode=True)
        return 0

    cli_given = _cli_given_dests(argv, parser)
    configured = set()
    try:
        if args.config:
            config_path = Path(args.config)
            if not config_path.is_file():
                raise ValueError(f"Config file not found: {config_path}")
            config = json.loads(config_path.read_text(encoding="utf-8"))
            if not isinstance(config, dict):
                raise ValueError("Config must contain a JSON object")
            configured = _apply_config(config, args, parser, cli_given)
            log_info(f"Loaded config from {config_path}")
        _apply_lineage(args, cli_given, configured)
        formats = [part.strip().lower() for part in str(args.format).split(",") if part.strip()]
        unknown = [fmt for fmt in formats if fmt not in VALID_FORMATS]
        if unknown:
            raise ValueError(f"Unknown format(s): {', '.join(unknown)}. Valid: {', '.join(sorted(VALID_FORMATS))}")
        if not formats:
            formats = ["accession"]
    except (OSError, ValueError, json.JSONDecodeError) as error:
        log_error(str(error))
        return 1

    has_filter = any([
        args.st, args.phylogroup, args.serotype, args.o, args.h, args.fumc, args.fimh,
        args.amr, args.vfdb, args.plasmid, args.mutation,
        args.country, args.continent, args.region, args.source, args.host, args.year,
        args.has_sra, args.lineage,
    ])
    if not has_filter and not args.count and args.output == "stdout" and not args.list:
        print_banner(args.quiet)
        print(parser.format_help())
        print(f"\n{C.YELLOW}💡  Try: eclipse --st 131 --count{C.RESET}", file=sys.stderr)
        return 0

    data_dir = find_data_dir(args.data_dir)
    if data_dir is None:
        log_error("ECLIPSE data not found.")
        print("    Searched:", file=sys.stderr)
        for candidate in _get_data_dir_candidates(args.data_dir):
            print(f"      • {candidate}", file=sys.stderr)
        print(f"    Run {C.CYAN}eclipse init{C.RESET} or set ECLIPSE_DATA_DIR.", file=sys.stderr)
        return 1
    if args.list:
        return cmd_list(args.list, data_dir)
    if not args.quiet:
        print_banner()
    try:
        log_loading(f"Loading ECLIPSE master table from {data_dir}")
        frame = load_master(data_dir)
        debug_step("Initial load", frame, args.debug)
        filter_specs = [
            ("st", _exact_predicate("mlst_st", _norm_st)),
            ("phylogroup", _exact_predicate("phylogroup", _norm_phylogroup)),
            ("serotype", _exact_predicate("serotype", _norm_serotype)),
            ("o", _exact_predicate("o_type", _norm_o)),
            ("h", _exact_predicate("h_type", _norm_h)),
            ("fumc", _exact_predicate("fumc_type", _norm_fumc)),
            ("fimh", _exact_predicate("fimh_type", _norm_fimh)),
            ("country", _country_predicate),
            ("continent", _exact_predicate("continent", lambda value: str(value).strip().lower())),
            ("region", _contains_predicate("region")),
            ("source", _contains_predicate("source", "source_raw")),
            ("host", _contains_predicate("host")),
            ("year", _year_predicate),
        ]
        for name, predicate in filter_specs:
            value = getattr(args, name)
            if value:
                frame = _apply_or(frame, value, predicate, f"--{name} {value}", args.debug)
        if args.has_sra:
            if not any(column in frame.columns for column in ("sra_run", "sra", "run", "sra_accession")):
                raise ValueError("--has-sra requires an SRA run column in the master table")
            sra = _series(frame, "sra_run") if "sra_run" in frame.columns else _series(frame, "sra")
            frame = frame[sra.str.strip().ne("") & ~sra.str.strip().str.upper().isin(NA_VALUES)]
            debug_step("--has-sra", frame, args.debug)
        frame = _apply_gene_filters(frame, data_dir, args)
    except (OSError, ValueError, KeyError) as error:
        log_error(str(error))
        return 1

    if args.count:
        print(f"{len(frame):,}", flush=True)
        print_footer(args.quiet, count_mode=True)
        return 0
    if frame.empty:
        log_warn("Found 0 matching accessions; try removing a filter or run with --debug")
        print_footer(args.quiet, count_mode=True)
        return 0
    log_found(len(frame))
    if args.output == "stdout" and len(formats) > 1:
        log_error("Please specify --output (-o) when requesting multiple formats.")
        return 1
    if args.output == "stdout":
        sys.stdout.write(serialize(frame, formats[0]))
        return 0
    try:
        paths = resolve_output_paths(args.output, formats)
        for fmt, path in paths.items():
            content = serialize(frame, fmt)
            if fmt in SRA_FORMATS and not content.strip():
                log_warn(f"Skipping '{path}' — no {fmt} accessions in the selected rows")
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            count = len(content.strip().splitlines()) if fmt in SRA_FORMATS else len(frame)
            log_write(path, count, fmt)
    except (OSError, ValueError) as error:
        log_error(str(error))
        return 1
    print_footer(args.quiet)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        raise SystemExit(0)
    except KeyboardInterrupt:
        print(f"\n{C.YELLOW}⚠️   Interrupted.{C.RESET}", file=sys.stderr)
        raise SystemExit(130)
