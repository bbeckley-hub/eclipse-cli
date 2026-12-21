# ECLIPSE CLI

ECLIPSE CLI queries the *Escherichia coli* Library for Integrated Pathogen Surveillance and Epidemiology from a local data directory. It supports MLST, Clermont phylogroup, serotype, CHTyper, AMR, VFDB, plasmid, mutation, and epidemiological metadata filters.

## Build the master table

The builder accepts the nested layout used during data preparation, the flat layout in `eclipse_data_all.zip`, and an extracted bundle such as `data/eclipse_data_all/`. It auto-detects the extracted bundle directory when no explicit path is supplied:

```bash
python3 scripts/build_master_tsv.py --data-dir /path/to/eclipse-cli/data --version 0.1.0
```

It writes `master/eclipse_all.tsv` and `master/eclipse_manifest.json`. Metadata rows are retained in full. Typing accessions that do not have an exact metadata row are retained as `is_alias=1` rows; `canonical_accession`, `gca_accession`, and `gcf_accession` preserve the GCA/GCF relationship. The manifest records input checksums, duplicate counts, MLST repairs, and unresolved accessions.

Gene annotation tables remain separate and are joined at query time.

## Query

```bash
eclipse --data-dir /path/to/data --st 131 --count
eclipse --data-dir /path/to/data --lineage ST131 --country USA --source blood -o st131_blood.txt
eclipse --data-dir /path/to/data --amr blaCTX-M-15,tetA --any --format tsv,accession -o esbl
```

If no master TSV is present, the CLI constructs the same master in memory from the metadata and typing tables, so the existing flat `eclipse_data_all.zip` layout remains usable.

## Data bundle and checksum

```bash
python3 scripts/build_data_bundle.py --data-dir /path/to/data --output eclipse_data_all.zip --version 0.1.0
eclipse init --from-file eclipse_data_all.zip --output /path/to/install
```

The bundle script writes a deterministic ZIP and a newly computed `eclipse_data_all.zip.sha256` sidecar. `eclipse init` verifies the sidecar by default; a mismatch is fatal. `--allow-unverified` is available only for an explicitly accepted unverified install.

Data, archives, generated master tables, and build artifacts are intentionally not committed to this repository.

## Docker

The Dockerfile builds a code-only image. Mount the extracted ECLIPSE data directory at `/data` when running a query:

```bash
docker build -t eclipse-cli .
docker run --rm -v "$PWD/data/eclipse_data_all:/data:ro" eclipse-cli --st 131 --count --quiet
```

The image sets `ECLIPSE_DATA_DIR=/data`; an explicit `--data-dir` can be used instead. No dataset is baked into the image.
