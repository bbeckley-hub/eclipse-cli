#!/usr/bin/env bash
set -euo pipefail

# make_release_zip.sh — build eclipse-data.zip + eclipse-data.zip.sha256
#
# Usage:
#   scripts/make_release_zip.sh [data_dir] [out_dir]
# Defaults:
#   data_dir = <project>/data
#   out_dir  = <project>/dist
#
# Asset names must match eclipse_cli.py's DATA_ASSET_NAME constant.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

DATA_DIR="${1:-$PROJECT_ROOT/data}"
OUT_DIR="${2:-$PROJECT_ROOT/dist}"

ASSET_NAME="eclipse-data.zip"
SHA_NAME="${ASSET_NAME}.sha256"

EXPECTED_FILES=(
    "DATA_VERSION.gz"
    "accessions/ecoli_accessions.txt.gz"
    "chtype/chtyper_all.tsv.gz"
    "gene_annotation/amr_all.tsv.gz"
    "gene_annotation/amr_gene_freq.tsv.gz"
    "gene_annotation/mutation_all.tsv.gz"
    "gene_annotation/plasmid_all.tsv.gz"
    "gene_annotation/plasmid_gene_freq.tsv.gz"
    "gene_annotation/vfdb_all.tsv.gz"
    "gene_annotation/vfdb_gene_freq.tsv.gz"
    "master/eclipse_master.tsv.gz"
    "metadata/eclipse_metadata.tsv.gz"
    "mlst/mlst_all.tsv.gz"
    "phylogroup/phylogroup_all.tsv.gz"
    "serotype/serotype_all.tsv.gz"
)

# ---- colors ------------------------------------------------------------
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    BOLD=$'\e[1m'; GOLD=$'\e[33m'; CYAN=$'\e[36m'; GREEN=$'\e[32m'
    RED=$'\e[91m'; GRAY=$'\e[90m'; RESET=$'\e[0m'
else
    BOLD=""; GOLD=""; CYAN=""; GREEN=""; RED=""; GRAY=""; RESET=""
fi

err()  { printf "%s❌  %s%s\n" "$RED$BOLD" "$*" "$RESET" >&2; }
ok()   { printf "%s✓  %s%s\n"  "$GREEN"    "$*" "$RESET"; }
info() { printf "%sℹ  %s%s\n"  "$CYAN"     "$*" "$RESET"; }
warn() { printf "%s⚠  %s%s\n"  "$GOLD"     "$*" "$RESET" >&2; }

# ---- header ------------------------------------------------------------
printf "%s%s━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━%s\n" \
    "$GOLD" "$BOLD" "$RESET"
printf "%s%s  ECLIPSE data release builder%s\n" "$GOLD" "$BOLD" "$RESET"
printf "%s%s━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━%s\n" \
    "$GOLD" "$BOLD" "$RESET"

# ---- 1. validate data dir ---------------------------------------------
if [ ! -d "$DATA_DIR" ]; then
    err "Data directory not found: $DATA_DIR"
    echo "  Usage: $(basename "$0") [data_dir] [out_dir]" >&2
    exit 1
fi
DATA_DIR="$(cd "$DATA_DIR" && pwd)"
echo "  Data dir:  $DATA_DIR"
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
echo "  Output:    $OUT_DIR"
echo

info "Checking required files..."
missing=()
for f in "${EXPECTED_FILES[@]}"; do
    [ -f "$DATA_DIR/$f" ] || missing+=("$f")
done

if [ "${#missing[@]}" -gt 0 ]; then
    err "Missing ${#missing[@]} required file(s):"
    for f in "${missing[@]}"; do echo "    • $f" >&2; done
    echo >&2
    echo "  Rebuild the master table first:" >&2
    echo "    python scripts/build_master_tsv.py" >&2
    echo "  Then gzip any raw files:" >&2
    echo "    find data -type f \\( -name '*.tsv' -o -name '*.txt' \\) -not -name '*.gz' -exec gzip {} \\;" >&2
    exit 1
fi
ok "All ${#EXPECTED_FILES[@]} required files present"

# Warn about stray non-.gz files (they will NOT go into the zip)
stray=$(cd "$DATA_DIR" && find . -type f ! -name "*.gz" -printf '%P\n' | sort || true)
if [ -n "$stray" ]; then
    warn "Non-.gz files under data/ — these will be skipped:"
    echo "$stray" | sed 's/^/    • /' >&2
fi

# ---- 2. read version --------------------------------------------------
if ! command -v gzip >/dev/null 2>&1; then
    err "gzip not found in PATH"
    exit 1
fi
VERSION="$(gzip -dc "$DATA_DIR/DATA_VERSION.gz" 2>/dev/null | tr -d '[:space:]' || true)"
if [ -z "$VERSION" ]; then
    err "Could not read DATA_VERSION.gz"
    exit 1
fi
TAG="eclipse-data-v${VERSION}"
ok "Data version: $VERSION  →  release tag: $TAG"
echo

# ---- 3. build zip (deterministic) -------------------------------------
ZIP_PATH="$OUT_DIR/$ASSET_NAME"
SHA_PATH="$OUT_DIR/$SHA_NAME"
rm -f "$ZIP_PATH" "$SHA_PATH"

if ! command -v python3 >/dev/null 2>&1; then
    err "python3 not found in PATH"
    exit 1
fi

info "Creating $ASSET_NAME ..."
DATA_DIR="$DATA_DIR" ZIP_PATH="$ZIP_PATH" python3 - <<'PY'
import os
import zipfile
from pathlib import Path

data_dir = Path(os.environ["DATA_DIR"])
out_zip = Path(os.environ["ZIP_PATH"])

# Deterministic build: fixed mtime + sorted entry order
# so the same data always yields the same sha256.
FIXED_MTIME = (1980, 1, 1, 0, 0, 0)

files = []
for root, dirs, names in os.walk(data_dir):
    dirs.sort()
    for name in sorted(names):
        if name.endswith(".gz"):
            files.append(Path(root) / name)

if not files:
    raise SystemExit("No .gz files found under " + str(data_dir))

with zipfile.ZipFile(out_zip, "w",
                     compression=zipfile.ZIP_DEFLATED,
                     compresslevel=9) as zf:
    for full in files:
        arc = full.relative_to(data_dir)
        zi = zipfile.ZipInfo(str(arc), date_time=FIXED_MTIME)
        zi.compress_type = zipfile.ZIP_DEFLATED
        zi.external_attr = 0o644 << 16
        with open(full, "rb") as fh:
            zf.writestr(zi, fh.read())

print(f"  wrote {out_zip} ({len(files)} files)")
PY

ZIP_SIZE="$(du -h "$ZIP_PATH" | awk '{print $1}')"
ok "Created $ZIP_PATH ($ZIP_SIZE)"
echo

# ---- 4. sha256 --------------------------------------------------------
info "Computing SHA-256 ..."
(
    cd "$OUT_DIR"
    sha256sum "$ASSET_NAME" > "$SHA_NAME"
)
ok "Wrote $SHA_PATH"
echo "  $(cat "$SHA_PATH")"
echo

# ---- 5. verify --------------------------------------------------------
info "Verifying zip integrity ..."
if ! python3 -c "import sys, zipfile; z=zipfile.ZipFile(sys.argv[1]); bad=z.testzip(); sys.exit(1 if bad else 0)" "$ZIP_PATH"; then
    err "zip integrity check failed"
    exit 1
fi
ok "Zip integrity: OK"

info "Verifying required files inside zip ..."
zip_listing="$(python3 -c "import sys, zipfile; z=zipfile.ZipFile(sys.argv[1]); print('\n'.join(z.namelist()))" "$ZIP_PATH")"
missing_in_zip=()
for f in "${EXPECTED_FILES[@]}"; do
    if ! printf '%s\n' "$zip_listing" | grep -qxF "$f"; then
        missing_in_zip+=("$f")
    fi
done
if [ "${#missing_in_zip[@]}" -gt 0 ]; then
    err "Zip is missing ${#missing_in_zip[@]} expected file(s):"
    for f in "${missing_in_zip[@]}"; do echo "    • $f" >&2; done
    exit 1
fi
ok "All ${#EXPECTED_FILES[@]} required files present in zip"
n_entries="$(printf '%s\n' "$zip_listing" | wc -l | tr -d ' ')"
ok "Zip contains $n_entries entries"
echo

# ---- 6. release instructions ------------------------------------------
printf "%s%s━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━%s\n" \
    "$GOLD" "$BOLD" "$RESET"
printf "%s%s  Release assets ready%s\n" "$GOLD" "$BOLD" "$RESET"
printf "%s%s━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━%s\n" \
    "$GOLD" "$BOLD" "$RESET"
echo "  $ZIP_PATH"
echo "  $SHA_PATH"
echo
echo "  ${BOLD}Create the GitHub release:${RESET}"
echo "  ${GRAY}──────────────────────────────────────────────────────${RESET}"
echo "  gh release create $TAG \\"
echo "      '$ZIP_PATH' \\"
echo "      '$SHA_PATH' \\"
echo "      --repo bbeckley-hub/argus-data \\"
echo "      --title 'ECLIPSE data v${VERSION}' \\"
echo "      --notes 'ECLIPSE E. coli data bundle, version ${VERSION}.'"
echo
echo "  ${BOLD}Users install it with:${RESET}"
echo "    eclipse init                  ${GRAY}# downloads $ASSET_NAME from $TAG${RESET}"
echo "    eclipse init -v ${VERSION}    ${GRAY}# pinned to this exact version${RESET}"
echo
