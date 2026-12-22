#!/usr/bin/env python3
"""
build_master_tsv.py v3.0 — ECLIPSE E. coli master TSV builder.

Changes in v3.0:
  * Deduplicate MLST, CHTyper, Serotype, and Phylogroup sources on accession
    before merging. Prevents cartesian explosion when a source has the same
    accession multiple times (MLST had 329 duplicate accessions; master
    ended up with 446 duplicate accessions and 6,690 excess rows).
  * Added strict post-merge sanity checks: master must have 0 duplicate
    accessions, and the number of rows carrying mlst_st must equal the
    unique MLST accession count.
  * Kept MLST ragged-row fix (HIGH/LOW status column) from v2.
"""

import argparse
import gzip
from pathlib import Path

import pandas as pd

__version__ = "3.0-eclipse-dedup"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
OUT_FILE = DATA_DIR / "master" / "eclipse_master.tsv"

_MLST_STATUS_TOKENS = {"HIGH", "LOW", "PARTIAL", "MISSING", "NA", "-"}


def resolve(p):
    """Return p if it exists, else p + '.gz'. Prefer uncompressed when both exist."""
    p = Path(p)
    if p.exists():
        return p
    gz = p.with_suffix(p.suffix + ".gz")
    if gz.exists():
        return gz
    raise FileNotFoundError(
        f"Data file not found: {p}\n"
        f"  Also tried: {gz}"
    )


def source_path(data_dir, subdirectory, filename):
    nested = Path(data_dir) / subdirectory / filename
    flat = Path(data_dir) / filename
    if nested.exists() or nested.with_suffix(nested.suffix + ".gz").exists():
        return nested
    if flat.exists() or flat.with_suffix(flat.suffix + ".gz").exists():
        return flat
    return nested


def read_tsv(path, **kwargs):
    """Read a TSV, transparently handling .tsv and .tsv.gz."""
    path = resolve(path)
    compression = "gzip" if path.suffix == ".gz" else None
    try:
        return pd.read_csv(path, sep="\t", dtype=str, compression=compression, **kwargs)
    except pd.errors.ParserError as e:
        raise ValueError(f"Malformed TSV in {path}: {e}") from e


def read_mlst(path):
    """Read MLST, dropping the extra HIGH/LOW status column on ragged rows."""
    path = resolve(path)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    if not lines:
        raise ValueError(f"Empty file: {path}")

    header = lines[0].split("\t")
    n = len(header)
    rows = []
    n_dropped = n_truncated = n_padded = n_blank = 0

    for line_number, line in enumerate(lines[1:], start=2):
        if not line.strip():
            n_blank += 1
            continue
        parts = line.split("\t")
        if len(parts) == n + 1 and parts[3].strip().upper() in _MLST_STATUS_TOKENS:
            parts = parts[:3] + parts[4:]
            n_dropped += 1
        elif len(parts) > n:
            raise ValueError(
                f"{path}:{line_number}: expected {n} fields, found {len(parts)}"
            )
        elif len(parts) < n:
            parts = parts + [""] * (n - len(parts))
            n_padded += 1
        rows.append(parts)

    df = pd.DataFrame(rows, columns=header, dtype=str)
    print(f"   MLST normalization: {len(df):,} rows "
          f"(dropped status col on {n_dropped:,}, "
          f"truncated {n_truncated:,}, padded {n_padded:,}, "
          f"skipped {n_blank:,} blank)")
    return df


def clean_acc(df, col="accession"):
    """Normalize accession: strip .fna/.fasta/.fa and GCF_ -> GCA_."""
    if col in df.columns:
        df[col] = (
            df[col].astype(str).str.strip()
            .str.replace(r"\.(fna|fasta|fa)$", "", regex=True)
            .str.replace(r"^GCF_", "GCA_", regex=True)
        )
    return df


def dedup_source(df, name):
    """Deduplicate a typing source on accession, reporting dropped rows."""
    n_before = len(df)
    df = df.drop_duplicates(subset="accession", keep="first")
    n_dropped = n_before - len(df)
    if n_dropped:
        print(f"   {name} dedup: {n_before:,} -> {len(df):,} rows "
              f"({n_dropped:,} duplicate accessions dropped)")
    else:
        print(f"   {name} dedup: {n_before:,} rows (no duplicates)")
    return df


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir", type=Path, default=DATA_DIR,
        help="ECLIPSE data directory (nested release or flat module layout)",
    )
    parser.add_argument(
        "--output", type=Path, default=None,
        help="Output master TSV (default: <data-dir>/master/eclipse_master.tsv)",
    )
    args = parser.parse_args(argv)
    data_dir = args.data_dir.expanduser().resolve()
    out_file = (
        args.output.expanduser().resolve() if args.output
        else data_dir / "master" / "eclipse_master.tsv"
    )

    print(f"build_master_tsv.py v{__version__}")
    print("Building E. coli ECLIPSE master TSV...")

    # 1. MLST
    df_mlst = read_mlst(source_path(data_dir, "mlst", "mlst_all.tsv"))
    df_mlst = clean_acc(df_mlst)
    df_mlst = dedup_source(df_mlst, "MLST")
    df_mlst = df_mlst[[c for c in ["accession", "ST", "Allele_Profile"]
                       if c in df_mlst.columns]]
    df_mlst = df_mlst.rename(columns={
        "ST": "mlst_st", "Allele_Profile": "mlst_allele_profile"})

    # 2. CHTyper
    df_ch = read_tsv(source_path(data_dir, "chtype", "chtyper_all.tsv"))
    df_ch = clean_acc(df_ch)
    df_ch = dedup_source(df_ch, "CHTyper")
    df_ch = df_ch.rename(columns={
        "FumC_Type":     "chtyper_fumc_type",
        "FumC_Identity": "chtyper_fumc_identity",
        "FumC_Coverage": "chtyper_fumc_coverage",
        "FimH_Type":     "chtyper_fimh_type",
        "FimH_Identity": "chtyper_fimh_identity",
        "FimH_Coverage": "chtyper_fimh_coverage",
        "Status":        "chtyper_status",
    })
    df_ch = df_ch[[c for c in [
        "accession",
        "chtyper_fumc_type", "chtyper_fumc_identity", "chtyper_fumc_coverage",
        "chtyper_fimh_type", "chtyper_fimh_identity", "chtyper_fimh_coverage",
        "chtyper_status",
    ] if c in df_ch.columns]]

    # 3. Serotype
    df_sero = read_tsv(source_path(data_dir, "serotype", "serotype_all.tsv"))
    df_sero = clean_acc(df_sero)
    df_sero = dedup_source(df_sero, "Serotype")
    df_sero = df_sero.rename(columns={
        "Serotype":    "serotype",
        "O_Type":      "serotype_o",
        "H_Type":      "serotype_h",
        "Genes_Found": "serotype_genes",
        "Confidence":  "serotype_confidence",
        "Status":      "serotype_status",
    })
    df_sero = df_sero[[c for c in [
        "accession", "serotype", "serotype_o", "serotype_h",
        "serotype_genes", "serotype_confidence", "serotype_status",
    ] if c in df_sero.columns]]

    # 4. Phylogroup
    df_phy = read_tsv(source_path(data_dir, "phylogroup", "phylogroup_all.tsv"))
    df_phy = clean_acc(df_phy)
    df_phy = dedup_source(df_phy, "Phylogroup")
    df_phy = df_phy.rename(columns={
        "Clermont_Type": "phylogroup",
        "Status":        "phylogroup_status",
    })
    df_phy = df_phy[[c for c in ["accession", "phylogroup", "phylogroup_status"]
                     if c in df_phy.columns]]

    # 5. Metadata (dedup for safety — currently 0 dupes)
    df_meta = read_tsv(source_path(data_dir, "metadata", "eclipse_metadata.tsv"))
    df_meta = clean_acc(df_meta)
    df_meta = dedup_source(df_meta, "Metadata")
    meta_cols = [
        "accession",
        "country", "country_raw", "region",
        "source", "source_raw", "host", "year",
        "strain", "biosample", "bioproject",
        "assembly_level", "seq_rel_date", "assembly_name",
        "organism_name", "taxid", "total_length",
        "n_contigs", "contig_n50", "gc_percent",
        "sequencing_tech", "checkm_completeness", "checkm_contamination",
    ]
    df_meta = df_meta[[c for c in meta_cols if c in df_meta.columns]]

    # Merge
    print("Merging datasets...")
    df = df_mlst
    df = df.merge(df_ch,   on="accession", how="outer")
    df = df.merge(df_sero, on="accession", how="outer")
    df = df.merge(df_phy,  on="accession", how="outer")
    df = df.merge(df_meta, on="accession", how="outer")
    df = df.fillna("")

    # Coverage report
    print("\nRow coverage per source:")
    for name, sub in [("MLST", df_mlst), ("CHTyper", df_ch),
                      ("Serotype", df_sero), ("Phylogroup", df_phy),
                      ("Metadata", df_meta)]:
        print(f"  {name:<12s}: {len(sub):>7,} accessions")

    print(f"\nMerged master: {len(df):,} rows, {len(df.columns)} columns")

    # ---- Critical sanity checks ----
    print("\nSanity checks:")
    n_dupes = df["accession"].duplicated().sum()
    if n_dupes:
        raise ValueError(
            f"Master has {n_dupes:,} duplicate accession rows; refusing to write it"
        )
    print(f"  ✓ Master has 0 duplicate accessions ({len(df):,} unique rows)")

    total_mlst = len(df_mlst)
    rows_with_mlst = (df["mlst_st"] != "").sum()
    if total_mlst != rows_with_mlst:
        raise ValueError(
            f"MLST row mismatch: master has {rows_with_mlst:,} rows with mlst_st, "
            f"but MLST source has {total_mlst:,} accessions; refusing to write it"
        )
    print(f"  ✓ MLST rows match source ({total_mlst:,})")

    if "country" in df.columns:
        mlst_with_meta = ((df["mlst_st"] != "") & (df["country"] != "")).sum()
        print(f"  MLST ∩ metadata: {mlst_with_meta:,} / {total_mlst:,} "
              f"({100*mlst_with_meta/max(total_mlst,1):.1f}%)")

    # Write
    out_file.parent.mkdir(parents=True, exist_ok=True)
    print(f"\nSaving to {out_file}...")
    df.to_csv(out_file, sep="\t", index=False)
    print(f"✅ Master TSV created: {len(df):,} rows, {len(df.columns)} columns.")


if __name__ == "__main__":
    main()
