#!/usr/bin/env python3
"""
eclipse_cli.py — Command-line interface for ECLIPSE.

Query the ECLIPSE Escherichia coli genomic surveillance database from
the terminal. The full dataset ships bundled with the package.

ECLIPSE is part of the ARGUS initiative for ESKAPE pathogen surveillance.

Author:      Brown Beckley
Affiliation: University of Ghana Medical School, Accra, Ghana
License:     MIT
"""

import argparse
import gzip
import hashlib
import json
import os
import re
import signal
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Optional

import pandas as pd

if sys.platform != "win32" and hasattr(signal, "SIGPIPE"):
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)

__version__ = "0.1.0"
__author__ = "Brown Beckley"
__affiliation__ = "University of Ghana Medical School, Accra, Ghana"
__license__ = "MIT"

DATA_REPO = "bbeckley-hub/argus-data"
DATA_ASSET_NAME = "eclipse-data.zip"
DATA_TAG_PREFIX = "eclipse-data-"

WEB_URL = "https://argus-db.org/eclipse/"
GITHUB_URL = "https://github.com/bbeckley-hub/eclipse-cli"


# ---------------------------------------------------------------------------
# Color
# ---------------------------------------------------------------------------

def _supports_color(stream):
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False


class _Palette:
    CODES = {
        "RESET": "\033[0m", "BOLD": "\033[1m", "DIM": "\033[2m",
        "ITALIC": "\033[3m", "UNDER": "\033[4m",
        "RED": "\033[91m", "GREEN": "\033[92m", "YELLOW": "\033[93m",
        "BLUE": "\033[94m", "MAGENTA": "\033[95m", "CYAN": "\033[96m",
        "WHITE": "\033[97m", "GOLD": "\033[33m", "GRAY": "\033[90m",
    }

    def __init__(self, enabled):
        self._on = enabled

    def __getattr__(self, name):
        return self.CODES.get(name, "") if self._on else ""


C = _Palette(_supports_color(sys.stderr))
CO = _Palette(_supports_color(sys.stdout))


# ---------------------------------------------------------------------------
# Banner
# ---------------------------------------------------------------------------

ECLIPSE_ASCII = r"""
 _____ ____ _    ___ ____  ____  _____
| ____/ ___| |  |_ _|  _ \/ ___|  ____|
|  _|| |   | |   | || |_) \___ \  _|
| |__| |___| |___| ||  __/ ___) | |___
|_____\____|_____|___|_|  |____/|_____|
"""


def print_banner(quiet=False):
    if quiet or not _supports_color(sys.stderr):
        return
    print(f"{C.GOLD}{C.BOLD}{ECLIPSE_ASCII}{C.RESET}", file=sys.stderr)
    print(
        f"{C.CYAN}  Escherichia coli genomic surveillance  ·  v{__version__}{C.RESET}",
        file=sys.stderr,
    )
    print(
        f"{C.DIM}  ARGUS initiative  ·  {__affiliation__}  ·  MIT License{C.RESET}",
        file=sys.stderr,
    )
    print("", file=sys.stderr)


# ---------------------------------------------------------------------------
# Data discovery
# ---------------------------------------------------------------------------

def _xdg_data_home() -> Optional[Path]:
    if sys.platform == "win32":
        ad = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        return Path(ad) / "eclipse" if ad else None
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "eclipse"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "eclipse"
    return Path.home() / ".local" / "share" / "eclipse"


def _get_candidates(explicit: Optional[str] = None) -> list[Path]:
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser().resolve())
    env = os.environ.get("ECLIPSE_DATA_DIR")
    if env:
        candidates.append(Path(env).expanduser().resolve())
    xdg = _xdg_data_home()
    if xdg:
        candidates.append(xdg)
    candidates.extend([
        Path.home() / ".eclipse" / "data",
        Path.cwd() / "data",
        Path(sys.prefix) / "share" / "eclipse" / "data",
    ])
    return candidates


def find_data_dir(explicit: Optional[str] = None) -> Optional[Path]:
    for c in _get_candidates(explicit):
        try:
            if (c / "master" / "eclipse_master.tsv").exists() or \
               (c / "master" / "eclipse_master.tsv.gz").exists():
                return c
        except (OSError, PermissionError):
            continue
    return None


def find_data_file(data_dir: Path, *rel_paths: str) -> Optional[Path]:
    for rel in rel_paths:
        p = data_dir / rel
        if p.exists():
            return p
        gz = p.with_suffix(p.suffix + ".gz")
        if gz.exists():
            return gz
    return None


def _normalize_accession(value) -> str:
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip()
    while True:
        shortened = re.sub(
            r"\.(fna|fasta|fa|gz)$", "", text, flags=re.IGNORECASE
        )
        if shortened == text:
            break
        text = shortened
    if text[:4].upper() == "GCF_":
        text = "GCA_" + text[4:]
    return text


def read_tsv(path, **kwargs) -> pd.DataFrame:
    path = Path(path)
    if not path.exists():
        gz = path.with_suffix(path.suffix + ".gz")
        if gz.exists():
            path = gz
        else:
            raise FileNotFoundError(f"Data file not found: {path}")

    compression = "gzip" if path.suffix == ".gz" else None
    try:
        frame = pd.read_csv(
            path, sep="\t", dtype=str,
            compression=compression, **kwargs,
        )
    except pd.errors.ParserError as e:
        raise ValueError(f"Malformed TSV in {path}: {e}") from e
    if "accession.1" in frame.columns:
        frame = frame.rename(columns={"accession.1": "reference_accession"})
    return frame


def load_master(data_dir: Path) -> pd.DataFrame:
    p = find_data_file(data_dir, "master/eclipse_master.tsv")
    if p is None:
        raise FileNotFoundError(
            f"Master table not found under {data_dir}/master/\n"
            "  Run: eclipse init"
        )
    frame = read_tsv(p)
    if "accession" in frame.columns:
        frame["accession"] = frame["accession"].map(_normalize_accession)
    return frame


# ---------------------------------------------------------------------------
# Logging helpers
# ---------------------------------------------------------------------------

def log_loading(msg):
    print(f"{C.CYAN}🔍  {msg}{C.RESET}", file=sys.stderr)


def log_found(n):
    print(f"{C.GREEN}{C.BOLD}✨  Found {n:,} matching genomes{C.RESET}", file=sys.stderr)


def log_debug(msg):
    print(f"{C.GRAY}    [debug] {msg}{C.RESET}", file=sys.stderr)


def log_error(msg):
    print(f"{C.RED}{C.BOLD}❌  {msg}{C.RESET}", file=sys.stderr)


def log_warn(msg):
    print(f"{C.YELLOW}⚠️   {msg}{C.RESET}", file=sys.stderr)


def log_info(msg):
    print(f"{C.CYAN}ℹ️   {msg}{C.RESET}", file=sys.stderr)


def log_write(path, rows, fmt):
    print(
        f"{C.GREEN}💾{C.RESET}  {C.CYAN}{path}{C.RESET}  "
        f"{C.DIM}({rows:,} rows · {fmt.upper()}){C.RESET}",
        file=sys.stderr,
    )


def log_zero():
    print(f"{C.YELLOW}{C.BOLD}⚠️   Found 0 matching genomes{C.RESET}", file=sys.stderr)
    print(
        f"{C.GRAY}    💡  Try removing a filter, or run with "
        f"{C.BOLD}--debug{C.RESET}{C.GRAY} to see where the count drops.{C.RESET}",
        file=sys.stderr,
    )


def debug_step(label, df, enabled):
    if enabled:
        log_debug(f"{label}: {len(df):,} rows")


# ---------------------------------------------------------------------------
# Typing / metadata filters
# ---------------------------------------------------------------------------

def _norm_st(value):
    v = str(value).strip()
    if v.upper().startswith("ST"):
        v = v[2:]
    return v


def filter_st(df, value, debug=False):
    t = _norm_st(value)
    col = df["mlst_st"].fillna("").astype(str).str.strip()
    col = col.str.replace(r"^[Ss][Tt]", "", regex=True)
    result = df[col == t]
    debug_step(f"--st {t}", result, debug)
    return result


def _norm_chtyper(value, prefix):
    s = str(value).strip().lower()
    if s.startswith(prefix):
        s = s[len(prefix):]
    return s


def filter_fumc(df, value, debug=False):
    t = _norm_chtyper(value, "fumc")
    col = df["chtyper_fumc_type"].fillna("").astype(str).str.lower()
    col = col.str.replace(r"^fumc", "", regex=True).str.strip()
    result = df[col == t]
    debug_step(f"--fumc {t}", result, debug)
    return result


def filter_fimh(df, value, debug=False):
    t = _norm_chtyper(value, "fimh")
    col = df["chtyper_fimh_type"].fillna("").astype(str).str.lower()
    col = col.str.replace(r"^fimh", "", regex=True).str.strip()
    result = df[col == t]
    debug_step(f"--fimh {t}", result, debug)
    return result


def _norm_sero(value):
    return str(value).strip().upper().replace(" ", "")


def filter_serotype(df, value, debug=False):
    s = _norm_sero(value)
    sero = df["serotype"].fillna("").str.upper().str.replace(" ", "", regex=False)
    if ":" in s:
        result = df[sero == s]
    elif s.startswith("O"):
        col = df["serotype_o"].fillna("").str.upper().str.strip()
        result = df[col == s]
    elif s.startswith("H"):
        col = df["serotype_h"].fillna("").str.upper().str.strip()
        result = df[col == s]
    else:
        result = df[sero.str.contains(s, na=False, regex=False)]
    debug_step(f"--serotype {s}", result, debug)
    return result


def filter_o_type(df, value, debug=False):
    s = str(value).strip().upper()
    if not s.startswith("O"):
        s = "O" + s
    result = df[df["serotype_o"].fillna("").str.upper().str.strip() == s]
    debug_step(f"--o-type {s}", result, debug)
    return result


def filter_h_type(df, value, debug=False):
    s = str(value).strip().upper()
    if not s.startswith("H"):
        s = "H" + s
    result = df[df["serotype_h"].fillna("").str.upper().str.strip() == s]
    debug_step(f"--h-type {s}", result, debug)
    return result


def filter_phylogroup(df, value, debug=False):
    t = str(value).strip().upper()
    result = df[df["phylogroup"].fillna("").str.upper().str.strip() == t]
    debug_step(f"--phylogroup {t}", result, debug)
    return result


def filter_country(df, value, debug=False):
    c = str(value).strip().lower()
    col_a = df["country"].fillna("").str.lower()
    col_b = df["country_raw"].fillna("").str.lower() if "country_raw" in df.columns else col_a
    result = df[
        col_a.str.contains(c, na=False, regex=False)
        | col_b.str.contains(c, na=False, regex=False)
    ]
    debug_step(f"--country '{value}'", result, debug)
    return result


def filter_region(df, value, debug=False):
    c = str(value).strip().lower()
    result = df[df["region"].fillna("").str.lower().str.contains(c, na=False, regex=False)]
    debug_step(f"--region '{value}'", result, debug)
    return result


def filter_source(df, value, debug=False):
    s = str(value).strip().lower()
    col_a = df["source"].fillna("").str.lower()
    col_b = df["source_raw"].fillna("").str.lower() if "source_raw" in df.columns else col_a
    result = df[
        col_a.str.contains(s, na=False, regex=False)
        | col_b.str.contains(s, na=False, regex=False)
    ]
    debug_step(f"--source '{value}'", result, debug)
    return result


def filter_host(df, value, debug=False):
    h = str(value).strip()
    result = df[df["host"].fillna("").str.contains(h, case=False, na=False, regex=False)]
    debug_step(f"--host '{value}'", result, debug)
    return result


def filter_year(df, value, debug=False):
    yc = df["year"].fillna("").astype(str).str[:4]
    if "-" in str(value):
        a, b = str(value).split("-", 1)
        result = df[(yc >= a.strip()) & (yc <= b.strip())]
        debug_step(f"--year {a}-{b}", result, debug)
    else:
        result = df[yc == str(value).strip()]
        debug_step(f"--year {value}", result, debug)
    return result


def filter_complete(df, debug=False):
    result = df[df["assembly_level"].fillna("") == "Complete Genome"]
    debug_step("--complete-only", result, debug)
    return result


def filter_min_completeness(df, value, debug=False):
    comp = pd.to_numeric(df["checkm_completeness"], errors="coerce")
    result = df[comp >= float(value)]
    debug_step(f"--min-completeness {value}", result, debug)
    return result


def filter_max_contamination(df, value, debug=False):
    cont = pd.to_numeric(df["checkm_contamination"], errors="coerce")
    result = df[cont <= float(value)]
    debug_step(f"--max-contamination {value}", result, debug)
    return result


def filter_has_st(df, debug=False):
    values = df["mlst_st"].fillna("").astype(str).str.strip().str.lower()
    mask = ~values.isin(["", "-", "na", "unknown"])
    result = df[mask]
    debug_step("--has-st", result, debug)
    return result


def filter_has_serotype(df, debug=False):
    mask = df["serotype"].notna() & (df["serotype"].fillna("").str.strip().ne(""))
    result = df[mask]
    debug_step("--has-serotype", result, debug)
    return result


def filter_has_chtyper(df, debug=False):
    fumc = df["chtyper_fumc_type"].fillna("").str.lower().str.strip()
    fimh = df["chtyper_fimh_type"].fillna("").str.lower().str.strip()
    mask = (~fumc.isin(["", "unknown", "na"])) | (~fimh.isin(["", "unknown", "na"]))
    result = df[mask]
    debug_step("--has-chtyper", result, debug)
    return result


# ---------------------------------------------------------------------------
# Gene filters (runtime join against data/gene_annotation/)
# ---------------------------------------------------------------------------

def _gene_col(df_gene: pd.DataFrame) -> Optional[str]:
    for c in [
        "gene", "Gene", "gene_name", "Gene_Name", "gene_symbol", "Gene_Symbol",
        "mutation", "Mutation", "mutation_name", "Mutation_Name",
        "replicon", "Replicon", "AMR_Gene", "Virulence_Gene",
    ]:
        if c in df_gene.columns:
            return c
    return None


def _norm_gene(name):
    s = str(name).strip().lower()
    s = re.sub(r"[()\[\]\s]", "", s)
    return s


def _gene_matches(value, request):
    """Anchored match: exact, allele suffix, bracket-normalized exact,
    or family prefix with a reference-accession parenthetical.

    Matches:
      mecA    -> mecA, mecA_6, mecA(AP001918)_1
      tetM    -> tet(M), tet(M)_13, tetM
      IncFIB  -> IncFIB, IncFIB(AP001918)_1, IncFIB(AP001918)_1_pRSB107

    Does NOT match:
      bla     -> blaCTX-M-15            (prefix has no _ / - / ( boundary)
      IncF    -> IncFIB(AP001918)_1     (prefix has no boundary)
    """
    v = str(value).strip().lower()
    g = str(request).strip().lower()
    if v == g:
        return True
    if v.startswith(g + "_") or v.startswith(g + "-") or v.startswith(g + "("):
        return True
    nv = _norm_gene(v)
    ng = _norm_gene(g)
    return nv == ng or nv.startswith(ng + "_") or nv.startswith(ng + "-")


def _split_genes(value):
    return [g.strip() for g in str(value).split(",") if g.strip()]


def _read_gene_table(gene_path, label):
    if gene_path is None:
        log_error(f"Gene table not found for {label}: {gene_path}")
        sys.exit(1)
    path = Path(gene_path)
    if not path.exists():
        gz = path.with_suffix(path.suffix + ".gz")
        if gz.exists():
            path = gz
    if not path.exists():
        log_error(f"Gene table not found for {label}: {path}")
        log_info("Reinstall the package or run: eclipse init")
        sys.exit(1)
    df_gene = read_tsv(path)
    if "accession" not in df_gene.columns:
        log_error(f"Gene table {path.name} has no accession column")
        sys.exit(1)
    df_gene["accession"] = df_gene["accession"].map(_normalize_accession)
    df_gene = df_gene[
        df_gene["accession"].str.match(r"^GCA_\d+(?:\.\d+)?$")
    ].copy()
    if df_gene.empty:
        log_error(f"Gene table {path.name} has no genome-level accessions")
        sys.exit(1)
    gene_col = _gene_col(df_gene)
    if not gene_col:
        log_error(f"No gene column found in {path.name}")
        sys.exit(1)
    return df_gene, gene_col


def _frequency_genes(gene_path):
    path = Path(gene_path)
    if path.name.endswith(".tsv.gz"):
        suffix = ".tsv.gz"
    elif path.name.endswith(".tsv"):
        suffix = ".tsv"
    else:
        return set()
    base = path.name[: -len(suffix)]
    if not base.endswith("_all"):
        return set()
    frequency_path = path.with_name(base[:-4] + "_gene_freq" + suffix)
    if not frequency_path.exists():
        return set()
    frequency = read_tsv(frequency_path)
    if "gene" not in frequency.columns:
        return set()
    return {
        _norm_gene(value) for value in frequency["gene"].dropna()
        if str(value).strip()
    }


def _gene_hit_sets(gene_path, genes, label):
    df_gene, gene_col = _read_gene_table(gene_path, label)
    vocab = df_gene[gene_col].fillna("").astype(str)
    frequency_genes = _frequency_genes(gene_path)
    if frequency_genes:
        available = {_norm_gene(value) for value in vocab if str(value).strip()}
        missing = frequency_genes - available
        if missing:
            log_warn(
                f"{label} per-genome table covers {len(available & frequency_genes)} "
                f"of {len(frequency_genes)} frequency-listed genes; {len(missing)} "
                "genes are unavailable in this data release"
            )
    unknown = [
        gene for gene in genes
        if not vocab.map(lambda value, requested=gene: _gene_matches(value, requested)).any()
    ]
    if unknown:
        log_error(f"Unknown gene(s) in {Path(gene_path).name}: {', '.join(unknown)}")
        frequency_unknown = [
            gene for gene in unknown if _norm_gene(gene) in frequency_genes
        ]
        if frequency_unknown:
            print(
                "    Listed in the frequency summary but absent from per-genome "
                "annotations; a complete data release is required for these genes.",
                file=sys.stderr,
            )
        examples = sorted({value for value in vocab if value})[:15]
        print(f"    Example valid names: {', '.join(examples)}", file=sys.stderr)
        sys.exit(1)
    hit_sets = []
    for gene in genes:
        mask = vocab.map(lambda value, requested=gene: _gene_matches(value, requested))
        hit_sets.append(set(df_gene.loc[mask, "accession"]))
    return hit_sets


def _gene_filter(df, gene_path, genes, match_all, label, debug=False):
    hit_sets = _gene_hit_sets(gene_path, genes, label)
    if match_all:
        valid = hit_sets[0] if hit_sets else set()
        for hits in hit_sets[1:]:
            valid = valid.intersection(hits)
    else:
        valid = set().union(*hit_sets) if hit_sets else set()
    result = df[df["accession"].map(_normalize_accession).isin(valid)]
    debug_step(f"{label} {','.join(genes)}", result, debug)
    return result


def _amr_path(data_dir):
    return find_data_file(
        data_dir,
        "gene_annotation/amr_all.tsv",
        "gene_annotations/amr_all.tsv",
    )


def _vir_path(data_dir):
    return find_data_file(
        data_dir,
        "gene_annotation/vfdb_all.tsv",
        "gene_annotations/vfdb_all.tsv",
        "gene_annotation/vir_all.tsv",
        "gene_annotations/vir_all.tsv",
    )


def _plasmid_path(data_dir):
    return find_data_file(
        data_dir,
        "gene_annotation/plasmid_all.tsv",
        "gene_annotations/plasmid_all.tsv",
    )


def _mutation_path(data_dir):
    return find_data_file(
        data_dir,
        "gene_annotation/mutation_all.tsv",
        "gene_annotations/mutation_all.tsv",
    )


def filter_amr(df, data_dir, genes, match_all, debug=False):
    return _gene_filter(
        df, _amr_path(data_dir), _split_genes(genes), match_all,
        "--amr", debug,
    )


def filter_vir(df, data_dir, genes, match_all, debug=False):
    return _gene_filter(
        df, _vir_path(data_dir), _split_genes(genes), match_all,
        "--vir", debug,
    )


def filter_plasmid(df, data_dir, genes, match_all, debug=False):
    return _gene_filter(
        df, _plasmid_path(data_dir), _split_genes(genes), match_all,
        "--plasmid", debug,
    )


def filter_mutation(df, data_dir, genes, match_all, debug=False):
    return _gene_filter(
        df, _mutation_path(data_dir), _split_genes(genes), match_all,
        "--mutation", debug,
    )


# Acquired carbapenemases in E. coli
CARBAPENEMASE_RE = re.compile(
    r"bla(?:KPC|NDM|VIM|IMP|OXA-48|OXA-181|OXA-232|OXA-244|OXA-484)",
    re.IGNORECASE,
)


def filter_crab(df, data_dir, debug=False):
    amr, gene_col = _read_gene_table(_amr_path(data_dir), "--crab")
    hits = amr[amr[gene_col].fillna("").str.contains(CARBAPENEMASE_RE, na=False)]
    accs = set(hits["accession"])
    result = df[df["accession"].map(_normalize_accession).isin(accs)]
    debug_step(
        f"--crab ({len(accs):,} accessions with acquired carbapenemase)",
        result, debug,
    )
    return result


# ---------------------------------------------------------------------------
# Boolean OR / NOT
# ---------------------------------------------------------------------------

OR_FN = {
    "st": filter_st,
    "fumc": filter_fumc,
    "fimh": filter_fimh,
    "serotype": filter_serotype,
    "o_type": filter_o_type,
    "h_type": filter_h_type,
    "phylogroup": filter_phylogroup,
    "country": filter_country,
    "region": filter_region,
    "source": filter_source,
    "host": filter_host,
    "year": filter_year,
}

GENE_FN = {
    "amr": filter_amr,
    "vir": filter_vir,
    "plasmid": filter_plasmid,
    "mutation": filter_mutation,
}


def apply_gene_filters(df, data_dir, args):
    active = [
        (module, getattr(args, module))
        for module in ("amr", "vir", "plasmid", "mutation")
        if getattr(args, module)
    ]
    if not active:
        return df
    if not args.any:
        for module, genes in active:
            df = GENE_FN[module](df, data_dir, genes, match_all=True, debug=args.debug)
        return df
    path_functions = {
        "amr": _amr_path,
        "vir": _vir_path,
        "plasmid": _plasmid_path,
        "mutation": _mutation_path,
    }
    valid = set()
    for module, genes in active:
        hit_sets = _gene_hit_sets(
            path_functions[module](data_dir), _split_genes(genes), "--" + module
        )
        if hit_sets:
            valid.update(set().union(*hit_sets))
    result = df[df["accession"].map(_normalize_accession).isin(valid)]
    debug_step("--any gene union", result, args.debug)
    return result


def apply_or(df, fname, value, debug=False):
    parts = [p.strip() for p in str(value).split(",") if p.strip()]
    if len(parts) <= 1:
        return OR_FN[fname](df, value, debug=debug)
    mask = pd.Series(False, index=df.index)
    for p in parts:
        sub = OR_FN[fname](df, p, debug=debug)
        mask |= df.index.isin(sub.index)
    result = df[mask]
    debug_step(
        "--" + fname.replace("_", "-") + " " + " | ".join(parts),
        result, debug,
    )
    return result


def apply_not(df, fname, value, data_dir, debug=False):
    if fname == "crab":
        sub = filter_crab(df, data_dir, debug=debug)
    elif fname in GENE_FN:
        sub = GENE_FN[fname](
            df, data_dir, str(value), match_all=False, debug=debug
        )
    else:
        parts = [p.strip() for p in str(value).split(",") if p.strip()]
        mask = pd.Series(False, index=df.index)
        for p in parts:
            s = OR_FN[fname](df, p, debug=debug)
            mask |= df.index.isin(s.index)
        sub = df[mask]

    result = df[~df.index.isin(sub.index)]
    debug_step("--not-" + fname.replace("_", "-") + " " + str(value),
               result, debug)
    return result


# ---------------------------------------------------------------------------
# Output serialization
# ---------------------------------------------------------------------------

EXT_MAP = {
    "accession": ".txt",
    "biosample": "_biosamples.txt",
    "bioproject": "_bioprojects.txt",
    "tsv": ".tsv",
    "csv": ".csv",
    "json": ".json",
}
VALID_FORMATS = set(EXT_MAP.keys())


def serialize(df, fmt):
    if fmt == "accession":
        return "\n".join(df["accession"].tolist()) + ("\n" if len(df) else "")
    if fmt == "tsv":
        return df.to_csv(sep="\t", index=False)
    if fmt == "csv":
        return df.to_csv(index=False)
    if fmt == "json":
        return df.to_json(orient="records", indent=2, force_ascii=False)
    if fmt in ("biosample", "bioproject"):
        col = "biosample" if fmt == "biosample" else "bioproject"
        if col not in df.columns:
            return ""
        seen = set()
        for val in df[col].dropna():
            for piece in str(val).split(","):
                piece = piece.strip()
                if piece and piece != "NA":
                    seen.add(piece)
        return "\n".join(sorted(seen)) + "\n" if seen else ""
    raise ValueError(f"Unknown format: {fmt}")


def resolve_output_paths(base_output, formats):
    p = Path(base_output)
    for ext in EXT_MAP.values():
        if p.suffix == ext:
            p = p.with_suffix("")
            break
    return {fmt: Path(str(p) + EXT_MAP[fmt]) for fmt in formats}


def print_footer(quiet=False, count_mode=False):
    if quiet:
        return
    line = f"{C.GRAY}{'─' * 76}{C.RESET}"
    print("", file=sys.stderr)
    print(line, file=sys.stderr)
    if count_mode:
        print(
            f"{C.CYAN}  🧬  {WEB_URL}  ·  eclipse --about  ·  eclipse --help{C.RESET}",
            file=sys.stderr,
        )
    else:
        print(
            f"{C.GOLD}{C.BOLD}  🧬  ECLIPSE-CLI{C.RESET}  "
            f"{C.DIM}·  {__affiliation__}{C.RESET}",
            file=sys.stderr,
        )
        print(
            f"{C.CYAN}  🌐  Web     {C.RESET}{WEB_URL}",
            file=sys.stderr,
        )
        print(
            f"{C.GOLD}  ⭐  Star    {C.RESET}{GITHUB_URL}",
            file=sys.stderr,
        )
        print(
            f"{C.RED}  🐛  Bugs    {C.RESET}{GITHUB_URL}/issues",
            file=sys.stderr,
        )
        print(
            f"{C.CYAN}  📚  Docs    {C.RESET}eclipse --examples  ·  "
            f"eclipse --about  ·  eclipse --list <field>",
            file=sys.stderr,
        )
    print(line, file=sys.stderr)


# ---------------------------------------------------------------------------
# Help / examples / about
# ---------------------------------------------------------------------------

HELP_EPILOG = f"""
{CO.GOLD}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}
{CO.GOLD}{CO.BOLD}  ⚡  QUICK EXAMPLES{CO.RESET}
{CO.GOLD}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}

{CO.CYAN}  Count ST131 genomes:{CO.RESET}
    $ eclipse --st 131 --count

{CO.CYAN}  ST131-H30 genomes in the United States:{CO.RESET}
    $ eclipse --lineage ST131-H30 --country "United States" --count

{CO.CYAN}  Export serotype O25:H4 isolates:{CO.RESET}
    $ eclipse --serotype O25:H4 -o o25h4.txt

{CO.CYAN}  Phylogroup B2 with blaCTX-M-15:{CO.RESET}
    $ eclipse --phylogroup B2 --amr blaCTX-M-15 --count

{CO.CYAN}  Virulence gene fimH:{CO.RESET}
    $ eclipse --vir aap --count

{CO.CYAN}  Plasmid replicon IncFIB:{CO.RESET}
    $ eclipse --plasmid IncFIB --count

{CO.CYAN}  Boolean: ST131 or ST73, excluding blaTEM-1:{CO.RESET}
    $ eclipse --st 131,ST73 --not-amr blaTEM-1 --count

{CO.CYAN}  List available phylogroups:{CO.RESET}
    $ eclipse --list phylogroup

{CO.GOLD}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}
{CO.GOLD}{CO.BOLD}  📚  MORE INFORMATION{CO.RESET}
{CO.GOLD}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}

    eclipse --examples      Full gallery of example queries
    eclipse --about         Author, affiliation, citations, and links
    eclipse --list FIELD    List unique values in a column
    eclipse --version       CLI version and data version
"""


EXAMPLES_GALLERY = f"""
{CO.CYAN}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}
{CO.CYAN}{CO.BOLD}  🧬  ECLIPSE CLI — Example Queries{CO.RESET}
{CO.GRAY}      Copy-paste these into your terminal.{CO.RESET}
{CO.CYAN}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}

{CO.GOLD}{CO.BOLD}  📊  Counting genomes{CO.RESET}
    {CO.CYAN}$ eclipse --st 131 --count{CO.RESET}
    {CO.CYAN}$ eclipse --phylogroup B2 --count{CO.RESET}
    {CO.CYAN}$ eclipse --serotype O25:H4 --count{CO.RESET}
    {CO.CYAN}$ eclipse --crab --count{CO.RESET}

{CO.GOLD}{CO.BOLD}  📤  Exporting accessions{CO.RESET}
    {CO.CYAN}$ eclipse --st 131 -o st131.txt{CO.RESET}
    {CO.CYAN}$ eclipse --st 131 --format tsv,accession -o st131_results{CO.RESET}
    {CO.CYAN}$ eclipse --amr blaCTX-M-15 --format csv,json,accession -o ctxm{CO.RESET}

{CO.GOLD}{CO.BOLD}  🧬  Typing filters{CO.RESET}
    {CO.CYAN}$ eclipse --st 131 --count{CO.RESET}
    {CO.CYAN}$ eclipse --fumc 11 --count{CO.RESET}
    {CO.CYAN}$ eclipse --fimh 30 --count{CO.RESET}
    {CO.CYAN}$ eclipse --serotype O25:H4 --count{CO.RESET}
    {CO.CYAN}$ eclipse --phylogroup B2 --count{CO.RESET}

{CO.GOLD}{CO.BOLD}  🌍  Geography and source{CO.RESET}
    {CO.CYAN}$ eclipse --country Ghana --count{CO.RESET}
    {CO.CYAN}$ eclipse --region Africa --source blood --count{CO.RESET}
    {CO.CYAN}$ eclipse --host "Homo sapiens" --count{CO.RESET}

{CO.GOLD}{CO.BOLD}  💊  Gene content{CO.RESET}
    {CO.CYAN}$ eclipse --amr blaCTX-M-15 --count{CO.RESET}
    {CO.CYAN}$ eclipse --amr blaCTX-M-15,blaTEM-1 --any --count{CO.RESET}
    {CO.CYAN}$ eclipse --vir aap --count{CO.RESET}
    {CO.CYAN}$ eclipse --plasmid IncFIB --count{CO.RESET}

{CO.GOLD}{CO.BOLD}  ⚙️  Quality filters{CO.RESET}
    {CO.CYAN}$ eclipse --complete-only --count{CO.RESET}
    {CO.CYAN}$ eclipse --min-completeness 95 --count{CO.RESET}
    {CO.CYAN}$ eclipse --complete-only --max-contamination 2 --count{CO.RESET}

{CO.GOLD}{CO.BOLD}  🔍  Exploring the data{CO.RESET}
    {CO.CYAN}$ eclipse --list st{CO.RESET}
    {CO.CYAN}$ eclipse --list serotype{CO.RESET}
    {CO.CYAN}$ eclipse --list phylogroup{CO.RESET}
    {CO.CYAN}$ eclipse --list country{CO.RESET}
"""


ABOUT_TEXT = f"""
{CO.CYAN}{CO.BOLD}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━{CO.RESET}

  {CO.CYAN}Author:{CO.RESET}       {__author__}
  {CO.CYAN}Affiliation:{CO.RESET}  {__affiliation__}
  {CO.CYAN}License:{CO.RESET}      {__license__}
  {CO.CYAN}Version:{CO.RESET}      v{__version__}

{CO.GOLD}{CO.BOLD}  📖  About ECLIPSE{CO.RESET}
{CO.GRAY}  ─────────────────────────────────────────────────────────────{CO.RESET}

  ECLIPSE is an Escherichia coli genomic surveillance database and CLI
  within the ARGUS initiative for ESKAPE pathogen surveillance.

  The master table bundles MLST, CHTyper, serotype, phylogroup, and
  epidemiological metadata. Gene annotations (AMR, VFDB, plasmid,
  mutation) are stored separately and joined at query time by accession.

{CO.GOLD}{CO.BOLD}  🔗  Links{CO.RESET}
{CO.GRAY}  ─────────────────────────────────────────────────────────────{CO.RESET}

    {CO.CYAN}🌐  Web platform:{CO.RESET}    {WEB_URL}
    {CO.CYAN}📦  PyPI:{CO.RESET}            https://pypi.org/project/eclipse-cli/
    {CO.CYAN}📚  CLI repo:{CO.RESET}        {GITHUB_URL}
    {CO.CYAN}🧬  ARGUS umbrella:{CO.RESET}  https://argus-db.org/
    {CO.CYAN}🐛  Report bugs:{CO.RESET}     {GITHUB_URL}/issues
"""


# ---------------------------------------------------------------------------
# --version
# ---------------------------------------------------------------------------

def _version_str():
    base = f"ECLIPSE-CLI v{__version__} — {__affiliation__}"
    try:
        d = find_data_dir()
        if d:
            version = _installed_data_version(d)
            base += f"\n Data version: {version}  ({d})"
    except Exception:
        pass
    return base


# ---------------------------------------------------------------------------
# --list
# ---------------------------------------------------------------------------

LIST_FIELDS = {
    "st": "mlst_st",
    "serotype": "serotype",
    "o_type": "serotype_o",
    "h_type": "serotype_h",
    "phylogroup": "phylogroup",
    "fumc": "chtyper_fumc_type",
    "fimh": "chtyper_fimh_type",
    "country": "country",
    "region": "region",
    "source": "source",
    "host": "host",
    "year": "year",
    "assembly_level": "assembly_level",
}


def cmd_list(field: str, data_dir: Path, top: int = 50) -> int:
    col = LIST_FIELDS.get(field.lower())
    if not col:
        log_error(f"Unknown field '{field}'.")
        print(f"    Available: {', '.join(sorted(LIST_FIELDS))}", file=sys.stderr)
        return 1

    df = load_master(data_dir)
    if col not in df.columns:
        log_error(f"Column '{col}' not found in master table.")
        return 1

    values = df[col].fillna("").astype(str).str.strip()
    values = values[values != ""]
    counts = values.value_counts()

    print(f"{field}: {len(counts):,} unique values")
    print("─" * 60)
    for value, count in counts.head(top).items():
        print(f"  {value:<40} {count:>10,}")
    if len(counts) > top:
        print(f"  ... and {len(counts) - top:,} more")
    return 0


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------

def _download_with_progress(url: str, dest: Path) -> None:
    print(f"{C.CYAN}📥{C.RESET}  Downloading...", file=sys.stderr)
    last_pct = -1

    def _hook(blocks, block_size, total_size):
        nonlocal last_pct
        if total_size <= 0:
            return
        downloaded = blocks * block_size
        pct = int(100 * downloaded / total_size)
        if pct != last_pct and pct % 5 == 0:
            mb_done = downloaded / 1_048_576
            mb_total = total_size / 1_048_576
            bar_len = 30
            filled = int(bar_len * pct / 100)
            bar = "█" * filled + "░" * (bar_len - filled)
            print(
                f"    {C.CYAN}{bar}{C.RESET}  {pct:3d}%  "
                f"({mb_done:.1f}/{mb_total:.1f} MB)",
                file=sys.stderr, end="\r",
            )
            last_pct = pct

    urllib.request.urlretrieve(url, str(dest), reporthook=_hook)
    print("", file=sys.stderr)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _latest_data_tag() -> Optional[str]:
    url = f"https://api.github.com/repos/{DATA_REPO}/releases?per_page=100"
    try:
        req = urllib.request.Request(
            url, headers={"Accept": "application/vnd.github+json"}
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            releases = json.load(r)
    except Exception:
        return None
    for rel in releases:
        tag = rel.get("tag_name", "")
        if tag.startswith(DATA_TAG_PREFIX):
            return tag
    return None


def _resolve_data_url(version: Optional[str]) -> tuple[str, str]:
    if version and version.lower() not in ("latest", "main"):
        tag = version.strip()
        if not tag.startswith("v") and not tag.startswith(DATA_TAG_PREFIX):
            tag = "v" + tag
        if not tag.startswith(DATA_TAG_PREFIX):
            tag = DATA_TAG_PREFIX + tag
        base = (
            f"https://github.com/{DATA_REPO}/releases/download/"
            f"{tag}/{DATA_ASSET_NAME}"
        )
        return base, f"{base}.sha256"

    tag = _latest_data_tag()
    if tag:
        base = (
            f"https://github.com/{DATA_REPO}/releases/download/"
            f"{tag}/{DATA_ASSET_NAME}"
        )
        return base, f"{base}.sha256"

    base = (
        f"https://github.com/{DATA_REPO}/releases/latest/download/"
        f"{DATA_ASSET_NAME}"
    )
    return base, f"{base}.sha256"


def _resolve_init_target(output: Optional[str]) -> Path:
    if output:
        return Path(output).expanduser().resolve()

    env = os.environ.get("ECLIPSE_DATA_DIR")
    if env:
        return Path(env).expanduser().resolve()

    for candidate in _get_candidates():
        try:
            has_data = (
                (candidate / "master" / "eclipse_master.tsv").exists()
                or (candidate / "master" / "eclipse_master.tsv.gz").exists()
            )
            if has_data and os.access(candidate, os.W_OK):
                return candidate
        except (OSError, PermissionError):
            continue

    return Path.home() / ".eclipse" / "data"


def _installed_data_version(target: Path) -> str:
    """Read the DATA_VERSION marker.

    Prefers DATA_VERSION.gz (wheel-installed layout) and falls back to a
    plain DATA_VERSION file (dev checkouts, `eclipse init` installs).
    """
    for name in ("DATA_VERSION.gz", "DATA_VERSION"):
        vf = target / name
        if vf.exists():
            try:
                if name.endswith(".gz"):
                    with gzip.open(vf, "rt") as f:
                        return f.read().strip() or "unknown"
                return vf.read_text().strip() or "unknown"
            except OSError:
                return "unknown"
    return "unknown"


def cmd_init(argv):
    output: Optional[str] = None
    version: Optional[str] = None
    force = False
    from_file: Optional[Path] = None
    quiet = False
    allow_unverified = "--allow-unverified" in argv

    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-o", "--output", "--path", "--data-dir"):
            output = argv[i + 1]
            i += 2
        elif a in ("-v", "--version"):
            version = argv[i + 1]
            i += 2
        elif a in ("-f", "--from-file"):
            from_file = Path(argv[i + 1]).expanduser()
            i += 2
        elif a in ("--force", "--allow-unverified"):
            if a == "--force":
                force = True
            i += 1
        elif a in ("-q", "--quiet"):
            quiet = True
            i += 1
        elif a in ("-h", "--help"):
            print("""Usage: eclipse init [OPTIONS]

Download or refresh the ECLIPSE data bundle.

Where does it write?
  1. --output <path>
  2. $ECLIPSE_DATA_DIR
  3. Existing writable data location
  4. ~/.eclipse/data

Options:
  -o, --output PATH       Install to PATH (default: auto)
  -v, --version VERSION   Specific data version (default: latest)
  -f, --from-file ZIP     Install from a local zip with .sha256 sidecar
  --force                 Overwrite without asking
  --allow-unverified      Skip checksum when the checksum file is missing
  -q, --quiet             Suppress banner
""")
            return 0
        else:
            i += 1

    target = _resolve_init_target(output)

    if not quiet:
        print_banner(quiet=False)

    master_tsv = target / "master" / "eclipse_master.tsv"
    master_gz = target / "master" / "eclipse_master.tsv.gz"
    has_data = master_tsv.exists() or master_gz.exists()

    if has_data and not force and from_file is None and version is None:
        print(f"{C.GREEN}✓{C.RESET}  Data already installed at {target}",
              file=sys.stderr)
        print(f"    Installed version: {_installed_data_version(target)}",
              file=sys.stderr)
        print(
            f"    Use {C.CYAN}--force{C.RESET} to reinstall, "
            f"or {C.CYAN}-v <version>{C.RESET} to install a specific version.",
            file=sys.stderr,
        )
        print_footer(quiet, count_mode=True)
        return 0

    target.mkdir(parents=True, exist_ok=True)
    tmp_zip: Optional[Path] = None

    try:
        if from_file is not None:
            if not from_file.exists():
                log_error(f"Local zip not found: {from_file}")
                return 1
            zip_path = from_file
            print(
                f"{C.CYAN}📦{C.RESET}  Installing from local file: {zip_path}",
                file=sys.stderr,
            )
            sidecar = Path(str(from_file) + ".sha256")
            if sidecar.exists():
                expected = sidecar.read_text().split()[0].strip()
                actual = _sha256(zip_path)
                if expected.lower() != actual.lower():
                    log_error("Checksum mismatch — file may be corrupted")
                    return 1
                print(f"{C.GREEN}✓{C.RESET}  Checksum verified",
                      file=sys.stderr)
            elif allow_unverified:
                log_warn(
                    f"No checksum sidecar ({sidecar.name}) — proceeding "
                    "without verification (--allow-unverified)"
                )
            else:
                log_error(
                    f"No checksum sidecar ({sidecar.name}) — refusing to install"
                )
                print(
                    f"    Create it with: {C.CYAN}sha256sum {zip_path} > "
                    f"{sidecar}{C.RESET}",
                    file=sys.stderr,
                )
                return 1
        else:
            zip_url, sha_url = _resolve_data_url(version)
            print(f"{C.CYAN}📥{C.RESET}  Downloading ECLIPSE data",
                  file=sys.stderr)
            print(f"    {C.DIM}URL:    {zip_url}{C.RESET}", file=sys.stderr)
            print(f"    {C.DIM}Target: {target}{C.RESET}", file=sys.stderr)
            print("", file=sys.stderr)

            tmp_dir = Path(tempfile.mkdtemp(prefix="eclipse-init-"))
            zip_path = tmp_dir / DATA_ASSET_NAME

            try:
                _download_with_progress(zip_url, zip_path)
            except urllib.error.HTTPError as e:
                log_error(f"Download failed: HTTP {e.code}")
                if e.code == 404:
                    print("    The release or asset does not exist.",
                          file=sys.stderr)
                    print(
                        f"    Check: https://github.com/{DATA_REPO}/releases",
                        file=sys.stderr,
                    )
                return 1
            except Exception as e:
                log_error(f"Download failed: {e}")
                return 1

            try:
                with urllib.request.urlopen(sha_url, timeout=30) as r:
                    expected = r.read().decode().split()[0].strip()
                actual = _sha256(zip_path)
                if expected.lower() != actual.lower():
                    log_error("Checksum mismatch — download may be corrupted")
                    return 1
                print(f"{C.GREEN}✓{C.RESET}  Checksum verified",
                      file=sys.stderr)
            except Exception:
                if allow_unverified:
                    log_warn("Checksum not available — proceeding "
                             "(--allow-unverified)")
                else:
                    log_error("Checksum file could not be downloaded — aborting")
                    print(
                        f"    Re-run with {C.CYAN}--allow-unverified{C.RESET} "
                        "to skip checksum verification.",
                        file=sys.stderr,
                    )
                    return 1

            tmp_zip = zip_path

        print(f"{C.CYAN}📂{C.RESET}  Extracting...", file=sys.stderr)
        with zipfile.ZipFile(zip_path, "r") as z:
            names = z.namelist()
            z.extractall(target)

        installed_version = _installed_data_version(target)

        if not master_tsv.exists() and not master_gz.exists():
            log_error("Zip extracted, but master/eclipse_master.tsv is missing")
            return 1

        n_files = len([n for n in names if not n.endswith("/")])
        total_bytes = sum(
            (target / n).stat().st_size for n in names if (target / n).is_file()
        )
        total_mb = total_bytes / 1_048_576

        print(
            f"{C.GREEN}✓{C.RESET}  Data installed → {target}\n"
            f"    Version: {installed_version}\n"
            f"    Files:   {n_files}\n"
            f"    Size:    {total_mb:.1f} MB",
            file=sys.stderr,
        )
        print_footer(quiet, count_mode=True)
        return 0

    except zipfile.BadZipFile:
        log_error("Downloaded file is not a valid zip")
        return 1
    except Exception as e:
        log_error(f"Unexpected error: {e}")
        return 1
    finally:
        if tmp_zip and tmp_zip.exists():
            try:
                tmp_zip.unlink()
                tmp_zip.parent.rmdir()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------

STRING_FILTER_KEYS = {
    "st", "fumc", "fimh", "serotype", "o_type", "h_type", "phylogroup",
    "country", "region", "source", "host", "year",
    "amr", "vir", "plasmid", "mutation", "lineage", "format",
}


def _apply_config(cfg, args):
    for k, v in cfg.items():
        key = k.replace("-", "_")
        if key == "not_st":
            key = "not_st"
        if not hasattr(args, key):
            log_error(f"Unknown config key '{k}'")
            sys.exit(1)
        if key in ("any", "crab", "complete_only", "has_st",
                   "has_serotype", "has_chtyper"):
            setattr(args, key, bool(v))
        elif key in STRING_FILTER_KEYS:
            if isinstance(v, list):
                v = ",".join(str(x) for x in v)
            setattr(args, key, str(v))
        else:
            setattr(args, key, v)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

LINEAGE_SIGNATURES = {
    "ST131": {"st": "131"},
    "ST131-H30": {"st": "131", "fimh": "30"},
    "ST73": {"st": "73"},
    "ST95": {"st": "95"},
    "ST69": {"st": "69"},
    "ST10": {"st": "10"},
    "ST405": {"st": "405"},
    "ST648": {"st": "648"},
    "ST410": {"st": "410"},
    "ST38": {"st": "38"},
    "ST12": {"st": "12"},
    "ST127": {"st": "127"},
    "ST1193": {"st": "1193"},
}


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]

    if argv and argv[0] in ("init", "setup"):
        sys.exit(cmd_init(argv[1:]))

    parser = argparse.ArgumentParser(
        description="🧬 ECLIPSE CLI — query E. coli genomes from your terminal.",
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument("--config", "-c", help="JSON config file with query parameters.")
    parser.add_argument(
        "--data-dir", default=None,
        help="Path to ECLIPSE data directory (default: auto-detect)",
    )
    parser.add_argument("--debug", action="store_true",
                        help="Show row counts after each filter.")
    parser.add_argument(
        "--lineage",
        help="Pre-defined E. coli lineage shortcut (ST131, ST131-H30, ST73, "
             "ST95, ST69, ST10, ST405, ST648, ST410, ST38, ST12, ST127, ST1193)",
    )
    parser.add_argument("--quiet", "-q", action="store_true",
                        help="Suppress banner and footer.")
    parser.add_argument("--examples", action="store_true",
                        help="Print example gallery and exit.")
    parser.add_argument("--about", action="store_true",
                        help="Print author and citation info and exit.")
    parser.add_argument("--list", metavar="FIELD",
                        help="List unique values for a field and exit.")
    parser.add_argument("--version", action="version", version=_version_str())

    grp_type = parser.add_argument_group("Typing filters")
    grp_type.add_argument("--st", help="MLST sequence type (e.g., 131)")
    grp_type.add_argument("--fumc", help="CHTyper FumC type (e.g., 11 or fumC11)")
    grp_type.add_argument("--fimh", help="CHTyper FimH type (e.g., 30 or fimH30)")
    grp_type.add_argument("--serotype", help="Serotype (e.g., O25:H4, O153, H21)")
    grp_type.add_argument("--o-type", dest="o_type", help="O antigen (e.g., O25)")
    grp_type.add_argument("--h-type", dest="h_type", help="H antigen (e.g., H4)")
    grp_type.add_argument("--phylogroup", help="Clermont phylogroup (A, B1, B2, D, E, F)")

    grp_meta = parser.add_argument_group("Epidemiological metadata")
    grp_meta.add_argument("--country", help="Country of origin")
    grp_meta.add_argument("--region", help="Region or continent")
    grp_meta.add_argument("--source", help="Isolation source (e.g., blood, urine)")
    grp_meta.add_argument("--host", help="Host species")
    grp_meta.add_argument("--year", help="Collection year or range (e.g., 2019, 2015-2023)")

    grp_gene = parser.add_argument_group("Gene content")
    grp_gene.add_argument("--amr", help="AMR gene(s), comma-separated")
    grp_gene.add_argument("--vir", help="Virulence gene(s), comma-separated")
    grp_gene.add_argument("--plasmid", help="Plasmid replicon(s), comma-separated")
    grp_gene.add_argument("--mutation", help="Mutation(s), comma-separated")
    grp_gene.add_argument("--any", action="store_true",
                          help="Match ANY of the given genes (default: ALL)")
    grp_gene.add_argument("--crab", action="store_true",
                          help="Carbapenemase-producing: acquired KPC/NDM/VIM/IMP/OXA-48-like")

    grp_qc = parser.add_argument_group("Quality filters")
    grp_qc.add_argument("--complete-only", action="store_true",
                        help="Only Complete Genome assemblies")
    grp_qc.add_argument("--min-completeness", type=float,
                        help="Minimum CheckM completeness")
    grp_qc.add_argument("--max-contamination", type=float,
                        help="Maximum CheckM contamination")
    grp_qc.add_argument("--has-st", action="store_true",
                        help="Only genomes with an MLST ST assigned")
    grp_qc.add_argument("--has-serotype", action="store_true",
                        help="Only genomes with a serotype assigned")
    grp_qc.add_argument("--has-chtyper", action="store_true",
                        help="Only genomes with a CHTyper FumC/FimH result")

    grp_bool = parser.add_argument_group(
        "Boolean logic",
        "Comma means OR within a flag. --not-<field> excludes any listed value."
    )
    for _bf in (
        "st", "fumc", "fimh", "serotype", "o_type", "h_type", "phylogroup",
        "country", "region", "source", "host", "year",
        "amr", "vir", "plasmid", "mutation",
    ):
        grp_bool.add_argument(
            "--not-" + _bf.replace("_", "-"),
            dest="not_" + _bf, default=None,
            help=f"Exclude genomes whose --{_bf.replace('_', '-')} matches",
        )
    grp_bool.add_argument("--not-crab", dest="not_crab", action="store_true",
                          help="Exclude carbapenemase-producing genomes")

    grp_out = parser.add_argument_group("Output options")
    grp_out.add_argument(
        "--format", "-f", default="accession",
        help="Output format(s), comma-separated: accession, tsv, csv, json, "
             "biosample, bioproject. Default: accession.",
    )
    grp_out.add_argument("--output", "-o", default="stdout",
                         help="Output base path (extension added per format)")
    grp_out.add_argument("--count", action="store_true",
                         help="Only print the number of matching genomes")

    args = parser.parse_args(argv)

    if args.examples:
        print_banner(quiet=args.quiet)
        print(EXAMPLES_GALLERY)
        print_footer(args.quiet, count_mode=True)
        sys.exit(0)

    if args.about:
        print_banner(quiet=args.quiet)
        print(ABOUT_TEXT)
        print_footer(args.quiet, count_mode=True)
        sys.exit(0)

    if args.config:
        cp = Path(args.config)
        if not cp.exists():
            log_error(f"Config file {cp} not found.")
            sys.exit(1)
        with open(cp) as f:
            cfg = json.load(f)
        log_info(f"Loaded config from {cp}")
        _apply_config(cfg, args)

    formats = [f.strip().lower() for f in str(args.format).split(",") if f.strip()]
    for f in formats:
        if f not in VALID_FORMATS:
            log_error(f"Unknown format '{f}'. Valid: {', '.join(sorted(VALID_FORMATS))}")
            sys.exit(1)
    if not formats:
        formats = ["accession"]

    data_dir = find_data_dir(args.data_dir)
    if data_dir is None:
        log_error("ECLIPSE data not found.")
        print("    Searched:", file=sys.stderr)
        for c in _get_candidates(args.data_dir):
            print(f"      • {c}", file=sys.stderr)
        print("", file=sys.stderr)
        print("    Fix one of these ways:", file=sys.stderr)
        print(f"      {C.CYAN}export ECLIPSE_DATA_DIR=/path/to/data{C.RESET}",
              file=sys.stderr)
        print(f"      {C.CYAN}eclipse init{C.RESET}",
              file=sys.stderr)
        print(f"      {C.CYAN}pip install --force-reinstall eclipse-cli{C.RESET}",
              file=sys.stderr)
        sys.exit(1)

    if args.list:
        sys.exit(cmd_list(args.list, data_dir))

    if args.lineage:
        key = args.lineage.upper().replace("-", " ").strip()
        sig = None
        for k, v in LINEAGE_SIGNATURES.items():
            if k.upper().replace("-", " ") == key:
                sig = v
                break
        if sig is None:
            log_error(f"Unknown lineage '{args.lineage}'.")
            print(f"    Available: {', '.join(LINEAGE_SIGNATURES)}",
                  file=sys.stderr)
            sys.exit(1)
        log_info(f"Applying lineage signature: {args.lineage}")
        if not args.st and "st" in sig:
            args.st = sig["st"]
        if not args.fimh and "fimh" in sig:
            args.fimh = sig["fimh"]
        if not args.serotype and "serotype" in sig:
            args.serotype = sig["serotype"]
        if not args.phylogroup and "phylogroup" in sig:
            args.phylogroup = sig["phylogroup"]

    has_filter = any([
        args.st, args.fumc, args.fimh, args.serotype, args.o_type, args.h_type,
        args.phylogroup, args.country, args.region, args.source, args.host,
        args.year, args.amr, args.vir, args.plasmid, args.mutation,
        args.crab, args.complete_only, args.min_completeness is not None,
        args.max_contamination is not None, args.has_st, args.has_serotype,
        args.has_chtyper,
        any(getattr(args, "not_" + f) for f in (
            "st", "fumc", "fimh", "serotype", "o_type", "h_type",
            "phylogroup", "country", "region", "source", "host", "year",
            "amr", "vir", "plasmid", "mutation",
        )),
        args.not_crab,
    ])

    if not has_filter and not args.count and args.output == "stdout":
        print_banner(quiet=args.quiet)
        print(parser.format_help())
        print(f"\n{C.YELLOW}💡  Add a filter, e.g.:{C.RESET}", file=sys.stderr)
        print(f"      {C.CYAN}eclipse --st 131 --count{C.RESET}", file=sys.stderr)
        print(f"      {C.CYAN}eclipse --phylogroup B2 --count{C.RESET}",
              file=sys.stderr)
        print(f"\n   {C.CYAN}eclipse --examples{C.RESET} for a full gallery.\n",
              file=sys.stderr)
        sys.exit(0)

    if not args.quiet and _supports_color(sys.stderr):
        print_banner(quiet=False)

    log_loading("Loading ECLIPSE master table...")
    df = load_master(data_dir)
    debug_step("Initial load", df, args.debug)

    # Typing / metadata positive filters
    for _f in (
        "st", "fumc", "fimh", "serotype", "o_type", "h_type", "phylogroup",
        "country", "region", "source", "host", "year",
    ):
        _val = getattr(args, _f)
        if _val:
            df = apply_or(df, _f, _val, debug=args.debug)

    # Gene filters
    if args.crab:
        df = filter_crab(df, data_dir, debug=args.debug)
    df = apply_gene_filters(df, data_dir, args)

    # Quality filters
    if args.complete_only:
        df = filter_complete(df, args.debug)
    if args.min_completeness is not None:
        df = filter_min_completeness(df, args.min_completeness, args.debug)
    if args.max_contamination is not None:
        df = filter_max_contamination(df, args.max_contamination, args.debug)
    if args.has_st:
        df = filter_has_st(df, args.debug)
    if args.has_serotype:
        df = filter_has_serotype(df, args.debug)
    if args.has_chtyper:
        df = filter_has_chtyper(df, args.debug)

    # NOT filters
    for _f in (
        "st", "fumc", "fimh", "serotype", "o_type", "h_type", "phylogroup",
        "country", "region", "source", "host", "year",
        "amr", "vir", "plasmid", "mutation",
    ):
        _val = getattr(args, "not_" + _f, None)
        if _val:
            df = apply_not(df, _f, _val, data_dir, debug=args.debug)
    if args.not_crab:
        df = apply_not(df, "crab", "", data_dir, debug=args.debug)

    if args.count:
        print(f"{len(df):,}", flush=True)
        print_footer(args.quiet, count_mode=True)
        sys.exit(0)

    if len(df) == 0:
        log_zero()
        print_footer(args.quiet, count_mode=True)
        sys.exit(0)

    log_found(len(df))

    if args.output == "stdout" and len(formats) > 1:
        log_error("Please specify --output (-o) when requesting multiple formats.")
        sys.exit(1)

    if args.output == "stdout":
        print(serialize(df, formats[0]))
        if not args.quiet:
            print(
                f"{C.GRAY}    (streamed {len(df):,} rows to stdout · "
                f"{formats[0]}){C.RESET}",
                file=sys.stderr,
            )
    else:
        paths = resolve_output_paths(args.output, formats)
        for fmt, path in paths.items():
            content = serialize(df, fmt)
            if fmt in ("biosample", "bioproject") and not content.strip():
                log_warn(f"Skipping '{path}' — 0 {fmt} accessions")
                continue
            count = len(df) if fmt not in ("biosample", "bioproject") else len(
                content.strip().split("\n")
            )
            path.write_text(content)
            log_write(path, count, fmt)

    print_footer(args.quiet, count_mode=False)


if __name__ == "__main__":
    try:
        main()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
    except KeyboardInterrupt:
        print(f"\n{C.YELLOW}⚠️   Interrupted.{C.RESET}", file=sys.stderr)
        sys.exit(130)