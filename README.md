# ECLIPSE-CLI

**Command-line access to the ECLIPSE *Escherichia coli* genomic surveillance database.**

[![PyPI](https://img.shields.io/pypi/v/eclipse-cli.svg)](https://pypi.org/project/eclipse-cli/)
[![PyPI Downloads](https://img.shields.io/pypi/dm/eclipse-cli.svg)](https://pypi.org/project/eclipse-cli/)
[![PyPI Downloads](https://static.pepy.tech/personalized-badge/eclipse-cli?period=total&units=INTERNATIONAL_SYSTEM&left_color=BLACK&right_color=GREEN&left_text=downloads)](https://pepy.tech/projects/eclipse-cli)
[![Docker Hub](https://img.shields.io/docker/v/bbeckleyhub/eclipse-cli?label=Docker%20Hub&logo=docker)](https://hub.docker.com/r/bbeckleyhub/eclipse-cli)
[![Docker Pulls](https://img.shields.io/docker/pulls/bbeckleyhub/eclipse-cli?label=docker%20pulls&logo=docker)](https://hub.docker.com/r/bbeckleyhub/eclipse-cli)
[![Docker Image Size](https://img.shields.io/docker/image-size/bbeckleyhub/eclipse-cli/latest?label=image%20size&logo=docker)](https://hub.docker.com/r/bbeckleyhub/eclipse-cli)
[![Data release](https://img.shields.io/badge/data%20release-v1.0.0-blue)](https://github.com/bbeckley-hub/argus-data/releases/tag/eclipse-data-v1.0.0)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

ECLIPSE-CLI queries a master table of **431,592 unique *E. coli* assemblies** with **40 fields** per genome: Pasteur MLST sequence types, CHTyper FumC/FimH types, serotypes (O:H), Clermont phylogroups, geographic and epidemiological metadata (country, region, source, host, year), assembly quality (CheckM completeness and contamination, contig N50, GC content), plus **AMR, VFDB, plasmid, and mutation gene annotations** joined by accession at query time. It exports accession, BioSample, and BioProject identifiers for direct integration with NCBI `datasets`.

ECLIPSE is part of the **ARGUS** initiative for ESKAPE pathogen surveillance, alongside [SAURUS-CLI](https://github.com/bbeckley-hub/saurus-cli) (*S. aureus*) and [PSEUDA-CLI](https://github.com/bbeckley-hub/pseuda-cli) (*P. aeruginosa*).

The dataset ships bundled inside every distribution (**data release v1.0.0; 15 gzipped files, 24 MB, no plain TSV or TXT**). After installation, queries run locally with no downloads, no API keys, and no network access.

---

## Two ways to access ECLIPSE

| Resource | Package | When to use |
|---|---|---|
| [argus-db.org/eclipse/](https://argus-db.org/eclipse/) | Web interface | Interactive exploration, one-off queries, verifying a serotype |
| **ECLIPSE-CLI** (this package) | `pip install eclipse-cli` | Repeated queries, scripted pipelines, offline work, pinned data versions |

Both read the same data and return the same numbers. Pick the tool that matches your workflow.

---

## What's in v0.1.0

- **The full ECLIPSE dataset bundled** — 431,592 unique assemblies, 40 columns, gz-compressed, shipped in the wheel; queries run offline
- **Four typing modules in the master** — MLST (50,753 genomes with an assigned ST in the master), CHTyper, serotype (2,826 unique O:H values), and phylogroup, all pre-joined per accession
- **Gene annotations joined at query time** — AMR (AMRFinderPlus), VFDB, PlasmidFinder, and point mutations; the master stays lean and gene tables stay independent
- **Boolean query layer** — comma = OR within a flag, AND across flags (with `--any` unioning gene matches across active gene modules), plus a `--not-*` exclusion twin for every filter field
- **Lineage shortcuts** — 13 pre-defined E. coli clone signatures (ST131, ST131-H30, ST73, ST95, ST69, ST10, ST405, ST648, ST410, ST38, ST12, ST127, ST1193)
- **`--crab` acquired-carbapenemase filter** — KPC, NDM, VIM, IMP, OXA-48-like; searches the AMR table once and matches with a compiled regex
- **Data quality fixes** — typing-source duplicates removed before merging, ragged MLST rows repaired, and `GCF_*`/`GCA_*` accessions normalized so tables join cleanly
- **`eclipse init`** — installs or refreshes the data bundle from [argus-data](https://github.com/bbeckley-hub/argus-data) releases, SHA256-verified, with offline `-f/--from-file` installs
- **All-gzipped releases** — 15 gzipped files, deterministic zip (fixed entry mtimes), so re-running the packager yields the same sha256

Full changelog: [CHANGELOG.md](CHANGELOG.md)

---

## Installation

Choose whichever fits your workflow. All methods deliver the same CLI and the same bundled data.

### pip

```bash
pip install eclipse-cli
```

### uv (fastest)

```bash
uv tool install eclipse-cli
```

### pipx (isolated environment)

```bash
pipx install eclipse-cli
```

Verify the installation:

```bash
eclipse --version
# ECLIPSE-CLI v0.1.0 — University of Ghana Medical School, Accra, Ghana
#  Data version: 1.0.0  (/home/user/.local/share/eclipse)

eclipse --serotype O25:H4 --count
# Expected: 3,888
```

---

## Quick Start

The most common workflow is **filter → export → download**:

```bash
# 1. Filter
eclipse --serotype O25:H4 --country "United States" --count

# 2. Export accessions
eclipse --serotype O25:H4 --country "United States" -o o25h4_us.txt

# 3. Download assemblies from NCBI
datasets download genome accession --inputfile o25h4_us.txt --filename o25h4_us.zip
```

BioSample and BioProject lists for the same selection come out with one flag:

```bash
eclipse --serotype O25:H4 --country "United States" \
        --format biosample,bioproject -o o25h4_us
# writes o25h4_us_biosamples.txt and o25h4_us_bioprojects.txt
```

---

## Core Usage

### Typing flags

| Flag | Description | Example |
|---|---|---|
| `--st` | MLST sequence type | `--st 131` or `--st ST131` |
| `--fumc` | CHTyper FumC type | `--fumc 11` or `--fumc fumC11` |
| `--fimh` | CHTyper FimH type | `--fimh 30` or `--fimh fimH30` |
| `--serotype` | Serotype (O:H, O only, or H only) | `--serotype O25:H4`, `--serotype O157`, `--serotype H7` |
| `--o-type` | O antigen only | `--o-type O25` |
| `--h-type` | H antigen only | `--h-type H4` |
| `--phylogroup` | Clermont phylogroup (A, B1, B2, D, E, F) | `--phylogroup B2` |
| `--has-st` | Only genomes with an MLST ST assigned | `--has-st` |
| `--has-serotype` | Only genomes with a serotype assigned | `--has-serotype` |
| `--has-chtyper` | Only genomes with a CHTyper FumC/FimH result | `--has-chtyper` |

ST, FumC/FimH, and serotype values accept prefix and case variants (`131`, `ST131`, `fumC11`, `11`, `o25:h4`, `O25:H4` all resolve). Combining typing flags is **AND**: `--st 131 --fimh 30` is the ST131-H30 combo query.

### Epidemiological metadata

| Flag | Description | Example |
|---|---|---|
| `--country` | Country of origin (searches `country` and `country_raw`) | `--country "United States"` |
| `--region` | Region or continent | `--region Africa` |
| `--source` | Isolation source | `--source blood` |
| `--host` | Host species | `--host "Homo sapiens"` |
| `--year` | Collection year or range | `--year 2019` or `--year 2015-2023` |

### Gene content

| Flag | Description | Example |
|---|---|---|
| `--amr` | AMR gene(s), comma-separated | `--amr blaCTX-M-15` |
| `--vir` | Virulence gene(s), comma-separated | `--vir fimH` |
| `--plasmid` | Plasmid replicon(s), comma-separated | `--plasmid IncFIB` |
| `--mutation` | Point mutation(s), comma-separated | `--mutation gyrA_S83L` |
| `--any` | Match ANY of the given genes, unioning across active gene modules (default is ALL) | `--amr blaCTX-M-15,blaTEM-1 --any` |
| `--crab` | Carbapenemase-producing: carries any acquired carbapenemase (KPC, NDM, VIM, IMP, OXA-48-like) | `--crab` |

Gene names are matched on anchored, punctuation-insensitive base names: `blaCTX-M-15` matches numbered alleles (`blaCTX-M-15_1`, …) and `fimH` matches `fimH_27`, `fimH_30`, etc. An unknown gene is fatal (exit code 1) in both ALL and `--any` modes, with the valid-name catalogue printed for you.

**Scope note on gene annotation coverage:** the gene tables ship alongside the master but cover a **subset** of the collection. In data v1.0.0:
- The AMR, plasmid, and mutation tables are partial per-genome snapshots; the VFDB per-genome table contains 32 distinct gene labels.
- The VFDB frequency summary lists 541 genes, including `csgA` and `rpoS`, but those genes have no per-genome annotation rows in this release. Queries for them fail explicitly instead of returning an unfiltered or misleading result; a complete data release is required.
- On genomes without annotation, a gene is **unknown**, not confirmed absent — the exact denominators per module are visible in the corresponding `*_gene_freq.tsv.gz` tables

### Quality filters

| Flag | Description |
|---|---|
| `--complete-only` | Only Complete Genome assemblies |
| `--min-completeness N` | Minimum CheckM completeness (genomes without CheckM are excluded) |
| `--max-contamination N` | Maximum CheckM contamination (genomes without CheckM are excluded) |

### Boolean logic

Filters combine with **AND**. A comma inside one flag means **OR**:

```bash
eclipse --st 131,ST73 --count      # ST131 or ST73
```

Every filter has a `--not-` twin that drops genomes matching ANY listed value:

```bash
eclipse --st 131 --not-amr blaNDM --count
eclipse --crab --not-country China --count
eclipse --not-phylogroup B2 --count
```

### Output formats

| Format | Extension | Feeds into |
|---|---|---|
| `accession` | `.txt` | NCBI `datasets download genome accession` |
| `biosample` | `_biosamples.txt` | Metadata lookups, `fastq-dl --group-by-sample` |
| `bioproject` | `_bioprojects.txt` | Study-level bulk downloads |
| `tsv` | `.tsv` | Excel, R, pandas |
| `csv` | `.csv` | Collaborators, spreadsheets |
| `json` | `.json` | Web apps, `jq`, archival |

Request multiple formats in one command:

```bash
eclipse --st 131 --format tsv,accession,biosample -o st131
# writes st131.tsv, st131.txt, st131_biosamples.txt
```

### Output options

| Flag | Description | Default |
|---|---|---|
| `--count` | Print only the number of matching genomes | Off |
| `--format`, `-f` | Output format(s), comma-separated | `accession` |
| `--output`, `-o` | Output base path (extension added per format) | `stdout` |
| `--quiet`, `-q` | Suppress banner and footer (useful for scripts) | Off |
| `--debug` | Show row counts after each filter | Off |

---

### Pre-defined lineage signatures

Use `--lineage` to apply a curated signature without typing every flag.

| Lineage | Signature |
|---|---|
| `ST131` | ST131 |
| `ST131-H30` | ST131 + fimH30 |
| `ST73` | ST73 |
| `ST95` | ST95 |
| `ST69` | ST69 |
| `ST10` | ST10 |
| `ST405` | ST405 |
| `ST648` | ST648 |
| `ST410` | ST410 |
| `ST38` | ST38 |
| `ST12` | ST12 |
| `ST127` | ST127 |
| `ST1193` | ST1193 |

A signature is a **convenience shortcut, not a validated assignment**: `--lineage ST131` is equivalent to `--st 131`, and `--lineage ST131-H30` narrows to ST131 genomes that also carry the fimH30 allele. Any flag passed alongside `--lineage` overrides the signature, so `--lineage ST131-H30 --country "United States"` returns US ST131-H30 genomes.

---

## Updating the data

The CLI and the data are versioned independently. The wheel bundles a snapshot at build time; `eclipse init` upgrades the data without touching the code. Data releases are published in the [argus-data](https://github.com/bbeckley-hub/argus-data) repository under the tag prefix `eclipse-data-` (currently `eclipse-data-v1.0.0`), each carrying the bundle zip and a SHA256 checksum sidecar.

```bash
# Install the latest data release
eclipse init

# Pin a specific data version for reproducibility
eclipse init -v 1.0.0

# Install from a local zip (offline, air-gapped HPC) — requires the .sha256 sidecar
eclipse init -f eclipse-data.zip

# Explicitly install unverified (not recommended); a checksum mismatch is always fatal
eclipse init -f eclipse-data.zip --allow-unverified

# Install to a custom location / force overwrite
eclipse init -o /shared/eclipse_data
eclipse init --force
```

`eclipse init` verifies the SHA256 checksum of every download and writes a `DATA_VERSION` marker; `eclipse --version` reports the active data release.

### Where the data lives

The CLI searches the following locations in priority order (highest wins):

| Priority | Location | Use case |
|---|---|---|
| 1 | `--data-dir <path>` | Per-command override |
| 2 | `$ECLIPSE_DATA_DIR` | Docker volumes, HPC scratch, shared cluster installs |
| 3 | `$XDG_DATA_HOME/eclipse` (default `~/.local/share/eclipse`) | Standard user install |
| 4 | `~/.eclipse/data` | Default user install (created by `eclipse init`) |
| 5 | `./data` | Development checkouts |
| 6 | `sys.prefix/share/eclipse/data` | Bundled inside pip install |

To point the CLI at a specific data directory:

```bash
# Environment variable (HPC, CI)
export ECLIPSE_DATA_DIR=/scratch/eclipse
eclipse --st 131 --count

# Per-command flag (highest priority)
eclipse --data-dir /pinned/eclipse-v1.0.0 --st 131 --count
```

---

## Reproducible queries with config files

For recurring surveillance tasks, save your query as a JSON file:

```json
{
  "st": "131",
  "fimh": "30",
  "country": "United States",
  "format": "tsv,accession",
  "output": "st131_h30_us"
}
```

Run it with `eclipse --config query.json`. Any command-line flag overrides the corresponding config value, so you can reuse a config with a one-off change (`eclipse --config query.json --country Japan`). Unknown config keys are fatal rather than silently ignored.

For strict reproducibility, pin both the data version and the config file:

```bash
ECLIPSE_DATA_DIR=/pinned/eclipse-v1.0.0 eclipse --config query.json
```

---

## Examples Gallery

All counts below are for data release v1.0.0 and can be verified with `eclipse --list <field>`.

### The dominant pandemic clone

```bash
eclipse --st 131 --count
eclipse --st 131 --fimh 30 --count
eclipse --st 131 --serotype O25:H4 --count
eclipse --st 131 -o st131.txt
```

### Serotypes

```bash
eclipse --serotype O25:H4 --count      # 3,888
eclipse --serotype O157:H7 --count     # 1,702
eclipse --serotype O6:H1 --count       # 825
eclipse --list serotype                # 2,826 unique values
```

### Geography

```bash
eclipse --country "United States" --count   # 168,623
eclipse --country "United Kingdom" --count  # 54,664
eclipse --country China --count             # 25,133
eclipse --region Africa --count
eclipse --list country                      # 162 unique values
```

### Phylogroup and lineage

```bash
eclipse --phylogroup B2 --count
eclipse --phylogroup B2 --serotype O25:H4 --count
eclipse --lineage ST131-H30 --country "United States" --count
```

### Gene content

```bash
eclipse --amr blaEC --count
eclipse --amr blaCTX-M-15,blaTEM-1 --any --count
eclipse --crab --count
eclipse --vir aap --count
eclipse --plasmid IncFIB --count
```

### Quality filters

```bash
eclipse --complete-only --count
eclipse --min-completeness 95 --count
eclipse --complete-only --max-contamination 2 --count
```

### Debugging a query that returns zero

```bash
eclipse --st 131 --serotype O157:H7 --debug --count
```

The `--debug` output prints the row count after each filter, so you can see exactly where a query collapsed. Run `eclipse --examples` for the full gallery inside your terminal.

---

## HPC Deployment

For clusters where users share a data directory, install once and export the path:

```bash
# Admin: install to shared scratch (once)
mkdir -p /scratch/eclipse
ECLIPSE_DATA_DIR=/scratch/eclipse eclipse init
chmod -R a+r /scratch/eclipse

# Users: point at the shared copy
export ECLIPSE_DATA_DIR=/scratch/eclipse
eclipse --st 131 --count
```

Zero duplication. If the admin updates the shared copy with `eclipse init --force`, all users pick up the change on the next query.

---

## Docker

The image build downloads the pinned v1.0.0 data release, verifies its SHA256, and builds a wheel containing all 15 data files. Local `data/` content is excluded from the build context.

```bash
docker build -t eclipse-cli .
docker run --rm eclipse-cli --st 131 --count
```

To use an existing data directory, mount it at `/data`; the entrypoint sets `ECLIPSE_DATA_DIR=/data`. A writable empty mount is seeded from the bundled dataset.

---

## Data Requirements (Development)

For development, the CLI can read from `./data/` when present. Published packages bundle the data under `share/eclipse/data/`. The v1.0.0 data bundle is published in the [argus-data](https://github.com/bbeckley-hub/argus-data) repository and contains **15 gzipped files**; raw TSV/TXT build inputs are excluded from published distributions.

A source build with a complete `data/` directory includes the dataset. A build with no `data/` directory produces a code-only package; set `ECLIPSE_REQUIRE_DATA=1` to make that an error. An incomplete `data/` directory is always rejected rather than silently producing a partial bundle.

```
data/
├── DATA_VERSION.gz                 # Release tag (1.0.0)
├── accessions/
│   └── ecoli_accessions.txt.gz     # Flat list of every accession in the bundle
├── chtype/
│   └── chtyper_all.tsv.gz          # CHTyper FumC and FimH types
├── gene_annotation/
│   ├── amr_all.tsv.gz              # AMRFinderPlus per-genome hits
│   ├── amr_gene_freq.tsv.gz
│   ├── mutation_all.tsv.gz         # Point mutations
│   ├── plasmid_all.tsv.gz          # PlasmidFinder replicon hits
│   ├── plasmid_gene_freq.tsv.gz
│   ├── vfdb_all.tsv.gz             # VFDB virulence gene hits
│   └── vfdb_gene_freq.tsv.gz
├── master/
│   └── eclipse_master.tsv.gz       # 431,592 genomes × 40 columns
├── metadata/
│   └── eclipse_metadata.tsv.gz     # NCBI assembly metadata
├── mlst/
│   └── mlst_all.tsv.gz             # typing source; 52,503 canonical accessions after normalization
├── phylogroup/
│   └── phylogroup_all.tsv.gz       # Clermont phylogroups
└── serotype/
    └── serotype_all.tsv.gz         # O/H antigen + matched genes
```

Gene annotation tables are **not merged into the master** — they are joined by accession at query time so the master stays lean and each gene table can be updated independently.

To regenerate the master TSV from individual modules (both nested release and flat module layouts are accepted):

```bash
python scripts/build_master_tsv.py --data-dir /path/to/data --output /path/to/eclipse_master.tsv
```

Without `--output`, the builder writes `<data-dir>/master/eclipse_master.tsv`. Gzipped inputs are supported.

To build a release-ready data bundle for `eclipse init`:

```bash
bash scripts/make_release_zip.sh
# writes dist/eclipse-data.zip and dist/eclipse-data.zip.sha256
```

The script validates every expected file, uses deterministic entry timestamps so re-runs produce the same sha256, and prints the exact `gh release create` command for you.

---

## Testing

```bash
python3 -m pytest tests/test_eclipse.py -q
```

The pytest suite covers mutation parsing, accession normalization, gene-filter errors, Boolean gene logic, quality thresholds, and gzip builder inputs. The release self-test additionally pins golden counts to the shipped data release and covers CLI queries, exports, configuration, debugging, and data installation:

```bash
bash tests/eclipse_selftest.sh --quick
```

---

## Built-in Commands

| Command | Purpose |
|---|---|
| `eclipse --examples` | Full gallery of example queries |
| `eclipse --about` | Author, affiliation, citations, and links |
| `eclipse --version` | CLI version and data version |
| `eclipse --help` | Full flag reference |
| `eclipse --list FIELD` | List unique values for any filter field |
| `eclipse init` | Install or refresh the data bundle |
| `eclipse init --help` | Options for data installation |

---

## Citation

If you use ECLIPSE-CLI or the ECLIPSE dataset in your research, please cite the ARGUS initiative (manuscripts in preparation) and the data release:

> Beckley B. *ECLIPSE: Escherichia coli genomic surveillance data bundle* (v1.0.0) [Data set]. ARGUS initiative, University of Ghana Medical School. https://github.com/bbeckley-hub/argus-data/releases/tag/eclipse-data-v1.0.0

Bundle SHA256: `3ddaf55860f5c4bde86cb503e8572ac9c4f34a31195d2870e0dda1967dc79e5e` (verify with `sha256sum -c eclipse-data.zip.sha256`).

Sibling pipelines for the same surveillance programme:

- **SAURUS-CLI** (*S. aureus*): https://github.com/bbeckley-hub/saurus-cli
- **PSEUDA-CLI** (*P. aeruginosa*): https://github.com/bbeckley-hub/pseuda-cli

---

## Part of ARGUS

ECLIPSE-CLI is part of the ARGUS initiative, a family of open genomic surveillance tools covering the WHO priority ESKAPE pathogens.

- ARGUS umbrella: https://argus-db.org/
- ECLIPSE web resource: https://argus-db.org/eclipse/
- Data releases: https://github.com/bbeckley-hub/argus-data (tag prefix `eclipse-data-`)
- Sibling CLI for *S. aureus*: https://github.com/bbeckley-hub/saurus-cli
- Sibling CLI for *P. aeruginosa*: https://github.com/bbeckley-hub/pseuda-cli

---

## Contributing

Bug reports and feature requests: https://github.com/bbeckley-hub/eclipse-cli/issues

---

## License

MIT License. See [LICENSE](LICENSE) for details.

---

**Author**: Brown Beckley, University of Ghana Medical School, Accra, Ghana. ORCID [0009-0005-5414-1305](https://orcid.org/0009-0005-5414-1305).

