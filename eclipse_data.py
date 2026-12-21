"""Data reading and master-table construction for ECLIPSE."""

from __future__ import annotations

import copy
import csv
import gzip
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Iterable, Optional

DATASET = "eclipse"
MASTER_NAME = "eclipse_all.tsv"
MANIFEST_NAME = "eclipse_manifest.json"

METADATA_CANDIDATES = (
    "metadata/eclipse_metadata.tsv",
    "eclipse_metadata.tsv",
)
TYPING_CANDIDATES = {
    "mlst": ("mlst/mlst_all.tsv", "mlst_all.tsv"),
    "phylogroup": ("phylogroup/phylogroup_all.tsv", "phylogroup_all.tsv"),
    "serotype": ("serotype/serotype_all.tsv", "serotype_all.tsv"),
    "chtype": ("chtype/chtyper_all.tsv", "chtyper_all.tsv"),
}
GENE_CANDIDATES = {
    "amr": ("gene_annotations/amr_all.tsv", "amr_all.tsv"),
    "vfdb": ("gene_annotations/vfdb_all.tsv", "vfdb_all.tsv"),
    "plasmid": ("gene_annotations/plasmid_all.tsv", "plasmid_all.tsv"),
    "mutation": ("gene_annotations/mutation_all.tsv", "mutation_all.tsv"),
}

METADATA_COLUMNS = [
    "accession",
    "country",
    "country_raw",
    "region",
    "source",
    "source_raw",
    "host",
    "year",
    "strain",
    "biosample",
    "bioproject",
    "assembly_level",
    "seq_rel_date",
    "submitter",
    "refseq_category",
    "assembly_name",
    "organism_name",
    "taxid",
    "organism_infraspecific_names_ecotype",
    "organism_infraspecific_names_isolate",
    "annotation_name",
    "total_length",
    "n_chromosomes",
    "n_contigs",
    "wgs_accession",
    "contig_n50",
    "scaffold_n50",
    "n_scaffolds",
    "gc_percent",
    "sequencing_tech",
    "checkm_marker_set",
    "checkm_completeness",
    "checkm_contamination",
]

TYPING_COLUMNS = [
    "mlst_st",
    "mlst_allele_profile",
    "mlst_adk",
    "mlst_fumc",
    "mlst_gyrb",
    "mlst_icd",
    "mlst_mdh",
    "mlst_pura",
    "mlst_reca",
    "phylogroup",
    "phylogroup_status",
    "phylogroup_file",
    "serotype",
    "o_type",
    "h_type",
    "serotype_genes",
    "serotype_confidence",
    "serotype_status",
    "serotype_file",
    "fumc_type",
    "fumc_identity",
    "fumc_coverage",
    "fimh_type",
    "fimh_identity",
    "fimh_coverage",
    "chtype_status",
    "chtype_file",
]

BASE_COLUMNS = [
    "accession",
    "canonical_accession",
    "gca_accession",
    "gcf_accession",
    "is_alias",
]

CONTINENTS = frozenset({
    "Africa",
    "Antarctica",
    "Asia",
    "Europe",
    "North America",
    "Oceania",
    "South America",
})

NA_VALUES = frozenset({
    "",
    "-",
    "?",
    "NA",
    "N/A",
    "ND",
    "NONE",
    "NAN",
    "NULL",
    "UNKNOWN",
    "NOT ASSIGNED",
    "NOT DETERMINED",
    "NOT COLLECTED",
    "NOT PROVIDED",
    "NOT APPLICABLE",
    "MISSING",
    "—",
})

PAIR_RE = re.compile(r"^GC[AF]_(\d+(?:\.\d+)?)$", re.IGNORECASE)
ASSEMBLY_RE = re.compile(r"^GC[AF]_\d+(?:\.\d+)?$", re.IGNORECASE)


def normalize_accession(value: object) -> str:
    text = str(value or "").strip()
    while True:
        for suffix in (".fna", ".fasta", ".fa", ".gz"):
            if text.lower().endswith(suffix):
                text = text[: -len(suffix)]
                break
        else:
            break
    match = re.match(r"^(GC[AF]_\d+(?:\.\d+)?)(?:$|[:\s])", text, re.IGNORECASE)
    return match.group(1).upper() if match else text


def pair_key(value: object) -> Optional[str]:
    match = PAIR_RE.match(normalize_accession(value))
    return match.group(1) if match else None


def accession_key(value: object) -> str:
    normalized = normalize_accession(value)
    key = pair_key(normalized)
    return f"PAIR:{key}" if key else f"RAW:{normalized}"


def is_assembly_accession(value: object) -> bool:
    return bool(ASSEMBLY_RE.match(normalize_accession(value)))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_data_file(data_dir: Path, *relative_paths: str) -> Optional[Path]:
    data_dir = Path(data_dir)
    for relative in relative_paths:
        path = data_dir / relative
        candidates = [path]
        if path.suffix != ".gz":
            candidates.append(Path(str(path) + ".gz"))
        for candidate in candidates:
            if candidate.is_file():
                return candidate
    return None


def module_file(data_dir: Path, module: str, gene: bool = False) -> Optional[Path]:
    candidates = (GENE_CANDIDATES if gene else TYPING_CANDIDATES)[module]
    return find_data_file(Path(data_dir), *candidates)


def metadata_file(data_dir: Path) -> Optional[Path]:
    return find_data_file(Path(data_dir), *METADATA_CANDIDATES)


def has_eclipse_data(data_dir: Path) -> bool:
    data_dir = Path(data_dir)
    if metadata_file(data_dir) is not None:
        return True
    return any(module_file(data_dir, module) for module in TYPING_CANDIDATES) or any(
        module_file(data_dir, module, gene=True) for module in GENE_CANDIDATES
    )


def resolve_data_dir(path: Path) -> Path:
    root = Path(path).expanduser().resolve()
    data_child = root / "data"
    candidates = [data_child, root] if data_child.is_dir() else [root]
    for candidate in candidates:
        if has_eclipse_data(candidate):
            return candidate
    matches = []
    for candidate in candidates:
        try:
            children = sorted(child for child in candidate.iterdir() if child.is_dir())
        except OSError:
            continue
        matches.extend(child for child in children if has_eclipse_data(child))
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        choices = ", ".join(str(match) for match in matches)
        raise ValueError(f"Multiple ECLIPSE data directories found; use --data-dir explicitly: {choices}")
    return data_child if data_child.is_dir() else root


def _unique_header(header: Iterable[str]) -> list[str]:
    result = []
    counts = Counter()
    for index, value in enumerate(header, start=1):
        base = str(value).replace("\ufeff", "").strip() or f"column_{index}"
        counts[base.lower()] += 1
        name = base if counts[base.lower()] == 1 else f"{base}__{counts[base.lower()]}"
        result.append(name)
    return result


def read_table(path: Path, repair_mlst: bool = False) -> tuple[list[dict[str, str]], list[str], dict[str, int]]:
    path = Path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    stats = {
        "rows_read": 0,
        "quality_fields_repaired": 0,
        "trailing_fields_trimmed": 0,
        "rows_padded": 0,
    }
    with opener(path, "rt", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t")
        try:
            raw_header = next(reader)
        except StopIteration:
            return [], [], stats
        header = _unique_header(raw_header)
        rows = []
        for line_number, raw in enumerate(reader, start=2):
            if not raw or all(not value.strip() for value in raw):
                continue
            stats["rows_read"] += 1
            if (
                repair_mlst
                and len(raw) == len(header) + 1
                and len(raw) > 3
                and raw[3].strip().upper() in {"HIGH", "LOW"}
            ):
                del raw[3]
                stats["quality_fields_repaired"] += 1
            if len(raw) > len(header) and all(
                not value.strip() for value in raw[len(header):]
            ):
                raw = raw[: len(header)]
                stats["trailing_fields_trimmed"] += 1
            if len(raw) < len(header):
                raw = raw + [""] * (len(header) - len(raw))
                stats["rows_padded"] += 1
            if len(raw) != len(header):
                raise ValueError(
                    f"{path}:{line_number}: expected {len(header)} tab-separated fields, "
                    f"found {len(raw)}"
                )
            rows.append(dict(zip(header, raw)))
    return rows, header, stats


def _get(row: dict[str, str], *aliases: str) -> str:
    for alias in aliases:
        if alias in row:
            value = row[alias]
            if value is not None and str(value).strip():
                return str(value).strip()
    lowered = {key.lower(): value for key, value in row.items()}
    for alias in aliases:
        value = lowered.get(alias.lower())
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _clean_typing(value: object) -> str:
    text = str(value or "").strip()
    return "" if text.upper() in NA_VALUES else text


def _typing_record(module: str, row: dict[str, str]) -> dict[str, str]:
    record = {column: "" for column in TYPING_COLUMNS}
    if module == "mlst":
        fields = {
            "mlst_st": ("ST", "st", "mlst_st", "Sequence_Type"),
            "mlst_allele_profile": ("Allele_Profile", "allele_profile", "Profile"),
            "mlst_adk": ("adk",),
            "mlst_fumc": ("fumC", "fumc"),
            "mlst_gyrb": ("gyrB", "gyrb"),
            "mlst_icd": ("icd",),
            "mlst_mdh": ("mdh",),
            "mlst_pura": ("purA", "pura"),
            "mlst_reca": ("recA", "reca"),
        }
    elif module == "phylogroup":
        fields = {
            "phylogroup": ("Clermont_Type", "Phylogroup", "phylogroup"),
            "phylogroup_status": ("Status", "phylogroup_status"),
            "phylogroup_file": ("File_Path", "file_path"),
        }
    elif module == "serotype":
        fields = {
            "serotype": ("Serotype", "serotype"),
            "o_type": ("O_Type", "o_type"),
            "h_type": ("H_Type", "h_type"),
            "serotype_genes": ("Genes_Found", "genes_found"),
            "serotype_confidence": ("Confidence", "confidence"),
            "serotype_status": ("Status", "serotype_status"),
            "serotype_file": ("File_Path", "file_path"),
        }
    else:
        fields = {
            "fumc_type": ("FumC_Type", "fumc_type"),
            "fumc_identity": ("FumC_Identity", "fumc_identity"),
            "fumc_coverage": ("FumC_Coverage", "fumc_coverage"),
            "fimh_type": ("FimH_Type", "fimh_type"),
            "fimh_identity": ("FimH_Identity", "fimh_identity"),
            "fimh_coverage": ("FimH_Coverage", "fimh_coverage"),
            "chtype_status": ("Status", "chtype_status"),
            "chtype_file": ("File_Path", "file_path"),
        }
    for destination, aliases in fields.items():
        value = _get(row, *aliases)
        record[destination] = value if destination.endswith("_file") else _clean_typing(value)
    return record


def _merge_record(existing: dict[str, str], incoming: dict[str, str]) -> None:
    for key, value in incoming.items():
        if not existing.get(key) and value:
            existing[key] = value


def load_metadata(data_dir: Path) -> tuple[dict[str, dict[str, str]], list[str], list[str], dict[str, int]]:
    path = metadata_file(data_dir)
    stats = {"rows_read": 0, "duplicates": 0, "conflicts": 0}
    if path is None:
        stats["missing"] = 1
        return {}, [], [], stats
    rows, header, read_stats = read_table(path)
    stats.update(read_stats)
    metadata: dict[str, dict[str, str]] = {}
    order = []
    for row in rows:
        accession = normalize_accession(_get(row, "accession"))
        if not accession:
            continue
        clean = {key: str(value) for key, value in row.items()}
        clean["accession"] = accession
        if accession in metadata:
            stats["duplicates"] += 1
            if any(metadata[accession].get(key) != value for key, value in clean.items()):
                stats["conflicts"] += 1
            continue
        metadata[accession] = clean
        order.append(accession)
    stats["unique"] = len(metadata)
    stats["path"] = str(path)
    return metadata, header, order, stats


def load_typing(data_dir: Path, module: str) -> tuple[dict[str, dict[str, str]], dict[str, int]]:
    path = module_file(data_dir, module)
    stats = {"rows_read": 0, "duplicates": 0, "conflicts": 0, "quality_fields_repaired": 0}
    if path is None:
        stats["missing"] = 1
        return {}, stats
    rows, _, read_stats = read_table(path, repair_mlst=module == "mlst")
    stats.update(read_stats)
    records: dict[str, dict[str, str]] = {}
    for row in rows:
        accession = normalize_accession(_get(row, "accession"))
        if not accession:
            continue
        record = _typing_record(module, row)
        if accession in records:
            stats["duplicates"] += 1
            if records[accession] != record:
                stats["conflicts"] += 1
            _merge_record(records[accession], record)
        else:
            records[accession] = record
    stats["unique"] = len(records)
    stats["path"] = str(path)
    return records, stats


def _metadata_columns(header: list[str]) -> list[str]:
    known = [column for column in METADATA_COLUMNS if column != "accession"]
    extras = sorted({
        column for column in header
        if column != "accession" and column not in known and column != "continent"
    })
    result = known + extras
    if "continent" not in result:
        result.append("continent")
    return result


def master_columns(metadata_header: list[str]) -> list[str]:
    return BASE_COLUMNS + TYPING_COLUMNS + _metadata_columns(metadata_header)


def _pair_candidates(metadata: dict[str, dict[str, str]]) -> dict[str, list[str]]:
    candidates: dict[str, list[str]] = {}
    for accession in metadata:
        key = pair_key(accession)
        if key:
            candidates.setdefault(key, []).append(accession)
    for key, values in candidates.items():
        values.sort(key=lambda value: (not value.startswith("GCF_"), value))
    return candidates


def _resolve_metadata_accession(
    accession: str,
    metadata: dict[str, dict[str, str]],
    candidates: dict[str, list[str]],
) -> Optional[str]:
    if accession in metadata:
        return accession
    key = pair_key(accession)
    if key and candidates.get(key):
        return candidates[key][0]
    return None


def _continent(metadata_row: dict[str, str], country_regions: dict[str, str]) -> str:
    explicit = _get(metadata_row, "continent", "region")
    if explicit in CONTINENTS:
        return explicit
    for field in ("country", "country_raw"):
        value = _get(metadata_row, field).strip().lower()
        if value in country_regions:
            return country_regions[value]
    return ""


def build_master_rows(data_dir: Path) -> tuple[list[dict[str, str]], list[str], dict[str, object]]:
    data_dir = Path(data_dir)
    metadata, metadata_header, metadata_order, metadata_stats = load_metadata(data_dir)
    typing = {}
    typing_stats = {}
    for module in TYPING_CANDIDATES:
        typing[module], typing_stats[module] = load_typing(data_dir, module)

    candidates = _pair_candidates(metadata)
    typing_accessions = sorted({
        accession for records in typing.values() for accession in records
    })
    exact_overlap = sum(accession in metadata for accession in typing_accessions)
    extra_accessions = [accession for accession in typing_accessions if accession not in metadata]

    country_regions: dict[str, str] = {}
    for row in metadata.values():
        region = _get(row, "region")
        if region not in CONTINENTS:
            continue
        for field in ("country", "country_raw"):
            country = _get(row, field).strip().lower()
            if country:
                country_regions.setdefault(country, region)

    pair_aliases: dict[str, set[str]] = {}
    for accession in list(metadata) + typing_accessions:
        key = pair_key(accession)
        if key:
            pair_aliases.setdefault(key, set()).add(accession)

    columns = master_columns(metadata_header)
    metadata_output_columns = _metadata_columns(metadata_header)

    def make_row(
        accession: str,
        metadata_accession: Optional[str],
        is_alias: bool,
    ) -> dict[str, str]:
        row = {column: "" for column in columns}
        metadata_row = metadata.get(metadata_accession or "", {})
        row["accession"] = accession
        row["canonical_accession"] = metadata_accession or accession
        row["is_alias"] = "1" if is_alias else "0"
        key = pair_key(accession)
        aliases = pair_aliases.get(key, set()) if key else {accession}
        for prefix, destination in (("GCA_", "gca_accession"), ("GCF_", "gcf_accession")):
            own = accession if accession.startswith(prefix) else ""
            choices = sorted(value for value in aliases if value.startswith(prefix))
            row[destination] = own or (choices[0] if choices else "")
        for column in metadata_output_columns:
            if column == "continent":
                row[column] = _continent(metadata_row, country_regions)
            else:
                row[column] = metadata_row.get(column, "")
        for records in typing.values():
            record = records.get(accession)
            if record:
                row.update({key: value for key, value in record.items() if value})
        return row

    rows = [
        make_row(accession, accession, False)
        for accession in metadata_order
    ]
    unresolved = []
    resolved_aliases = 0
    for accession in extra_accessions:
        metadata_accession = _resolve_metadata_accession(accession, metadata, candidates)
        if metadata_accession is None:
            unresolved.append(accession)
        elif metadata_accession != accession:
            resolved_aliases += 1
        rows.append(make_row(accession, metadata_accession, True))

    stats: dict[str, object] = {
        "metadata": metadata_stats,
        "typing": typing_stats,
        "metadata_rows": len(metadata),
        "typing_accessions": len(typing_accessions),
        "exact_typing_metadata_overlap": exact_overlap,
        "typing_only_rows": len(extra_accessions),
        "gca_gcf_resolved_rows": resolved_aliases,
        "unresolved_typing_accessions": unresolved,
        "master_rows": len(rows),
    }
    return rows, columns, stats


def write_master(
    data_dir: Path,
    output: Optional[Path] = None,
    version: Optional[str] = None,
) -> tuple[Path, Path, dict[str, object]]:
    data_dir = Path(data_dir)
    rows, columns, stats = build_master_rows(data_dir)
    if not rows:
        raise ValueError(f"No ECLIPSE metadata or typing rows found in {data_dir}")
    output = Path(output) if output else data_dir / "master" / MASTER_NAME
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow([row.get(column, "") for column in columns])

    if version is None:
        version_file = data_dir / "DATA_VERSION"
        if version_file.is_file():
            version = version_file.read_text(encoding="utf-8").strip()
    if version:
        (data_dir / "DATA_VERSION").write_text(str(version).strip() + "\n", encoding="utf-8")

    source_files = {}
    for group in (stats["metadata"], *stats["typing"].values()):
        if isinstance(group, dict) and group.get("path"):
            path = Path(group["path"])
            try:
                name = str(path.relative_to(data_dir))
            except ValueError:
                name = str(path)
            source_files[name] = sha256_file(path)
    manifest_stats = copy.deepcopy(stats)
    for group in (manifest_stats["metadata"], *manifest_stats["typing"].values()):
        if isinstance(group, dict) and group.get("path"):
            path = Path(group["path"])
            try:
                group["path"] = str(path.relative_to(data_dir))
            except ValueError:
                group["path"] = path.name
    manifest = {
        "dataset": DATASET,
        "schema": "v1",
        "version": version or "unknown",
        "rows": len(rows),
        "columns": len(columns),
        "master_sha256": sha256_file(output),
        "source_files": source_files,
        "stats": manifest_stats,
    }
    manifest_path = output.parent / MANIFEST_NAME
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output, manifest_path, manifest
