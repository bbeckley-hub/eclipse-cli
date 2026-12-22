"""Conditional ECLIPSE data-file inclusion for source and wheel builds."""

import os
from pathlib import Path

from setuptools import setup

DATA_FILES = {
    "share/eclipse/data": ["data/DATA_VERSION.gz"],
    "share/eclipse/data/accessions": ["data/accessions/ecoli_accessions.txt.gz"],
    "share/eclipse/data/chtype": ["data/chtype/chtyper_all.tsv.gz"],
    "share/eclipse/data/gene_annotation": [
        "data/gene_annotation/amr_all.tsv.gz",
        "data/gene_annotation/amr_gene_freq.tsv.gz",
        "data/gene_annotation/mutation_all.tsv.gz",
        "data/gene_annotation/plasmid_all.tsv.gz",
        "data/gene_annotation/plasmid_gene_freq.tsv.gz",
        "data/gene_annotation/vfdb_all.tsv.gz",
        "data/gene_annotation/vfdb_gene_freq.tsv.gz",
    ],
    "share/eclipse/data/master": ["data/master/eclipse_master.tsv.gz"],
    "share/eclipse/data/metadata": ["data/metadata/eclipse_metadata.tsv.gz"],
    "share/eclipse/data/mlst": ["data/mlst/mlst_all.tsv.gz"],
    "share/eclipse/data/phylogroup": ["data/phylogroup/phylogroup_all.tsv.gz"],
    "share/eclipse/data/serotype": ["data/serotype/serotype_all.tsv.gz"],
}


def _data_files():
    if not Path("data").is_dir():
        if os.environ.get("ECLIPSE_REQUIRE_DATA") == "1":
            raise RuntimeError("ECLIPSE_REQUIRE_DATA=1 but data/ is missing")
        return []
    result = []
    missing = [
        name for paths in DATA_FILES.values() for name in paths
        if not Path(name).is_file()
    ]
    if missing:
        raise RuntimeError(
            "Incomplete ECLIPSE data directory; missing: " + ", ".join(missing)
        )
    for install_dir, paths in DATA_FILES.items():
        result.append((install_dir, paths))
    return result


setup(data_files=_data_files())
