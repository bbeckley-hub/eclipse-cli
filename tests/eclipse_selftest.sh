#!/usr/bin/env bash
# eclipse_selftest.sh — release self-test for ECLIPSE-CLI
#
# Runs every example from `eclipse --examples`, validates golden counts,
# checks export formats, boolean identities, --list fields, loud error
# paths, config file support, and --debug trace.
#
# Results are written to tests/test-results/:
#   eclipse_selftest_YYYYMMDD_HHMMSS.txt   raw transcript (no colors)
#   eclipse_selftest_YYYYMMDD_HHMMSS.md    same with markdown header
#   latest.txt / latest.md                 copies of the most recent run
#
# Usage:
#   bash tests/eclipse_selftest.sh          # full run
#   bash tests/eclipse_selftest.sh --quick  # skip export and config checks
#
# Requires: eclipse on PATH, python3, wc, mktemp

set -uo pipefail

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CLI="${ECLIPSE_BIN:-eclipse}"
QUICK=0
[ "${1:-}" = "--quick" ] && QUICK=1

# Golden counts pinned to data release v1.0.0. Update on new data release.
declare -A GOLD=(
    ["--serotype O25:H4 --count"]="3888"
    ["--serotype O157:H7 --count"]="1702"
    ["--serotype O6:H1 --count"]="825"
    ["--country 'United States' --count"]="168623"
    ["--country 'United Kingdom' --count"]="54664"
    ["--country China --count"]="25133"
)

# ---------------------------------------------------------------------------
# Results directory
# ---------------------------------------------------------------------------

RESULTS_DIR="$SCRIPT_DIR/test-results"
mkdir -p "$RESULTS_DIR"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
TXT_LOG="$RESULTS_DIR/eclipse_selftest_${TIMESTAMP}.txt"
MD_LOG="$RESULTS_DIR/eclipse_selftest_${TIMESTAMP}.md"

# ---------------------------------------------------------------------------
# Pretty output (terminal only) + plain log (file)
# ---------------------------------------------------------------------------

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ]; then
    BOLD=$'\e[1m'; GOLD_C=$'\e[33m'; CYAN_C=$'\e[36m'; GREEN_C=$'\e[32m'
    RED_C=$'\e[91m'; GRAY_C=$'\e[90m'; RESET=$'\e[0m'
else
    BOLD=""; GOLD_C=""; CYAN_C=""; GREEN_C=""; RED_C=""; GRAY_C=""; RESET=""
fi

PASS=0; FAIL=0; SKIP=0

# emit COLOR TEXT — write text to terminal (with color) and log (plain)
emit() {
    local color="$1"; shift
    printf "%s%s%s\n" "$color" "$*" "$RESET"
    printf "%s\n" "$*" >> "$TXT_LOG"
}

section() {
    local bar="━━━ $* ━━━"
    emit "$GOLD_C$BOLD" ""
    emit "$GOLD_C$BOLD" "$bar"
}
ok()   { PASS=$((PASS+1)); emit "$GREEN_C" "  ✓ $*"; }
fail() { FAIL=$((FAIL+1)); emit "$RED_C"   "  ✗ $*"; }
skip() { SKIP=$((SKIP+1)); emit "$GRAY_C"  "  ⊘ $* (skipped)"; }
note() { emit "$CYAN_C" "  → $*"; }

# ---------------------------------------------------------------------------
# Preflight
# ---------------------------------------------------------------------------

if ! command -v "$CLI" >/dev/null 2>&1; then
    echo "❌ $CLI not found on PATH. Install it with: pip install eclipse-cli" >&2
    exit 1
fi

WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/eclipse_selftest.XXXXXX")"
trap 'rm -rf "$WORKDIR"' EXIT
cd "$WORKDIR"

# Write file header
CLI_VERSION="$("$CLI" --version 2>&1 | head -n1)"
DATA_VERSION_LINE="$("$CLI" --version 2>&1 | tail -n1)"
HOST="$(hostname 2>/dev/null || echo unknown)"
USER_NAME="$(whoami 2>/dev/null || echo unknown)"
DATE_UTC="$(date -u +'%Y-%m-%d %H:%M:%S UTC')"

{
    echo "ECLIPSE-CLI self-test results"
    echo "=============================="
    echo "Date (UTC):   $DATE_UTC"
    echo "CLI version:  $CLI_VERSION"
    echo "Data info:    $DATA_VERSION_LINE"
    echo "Host:         $HOST"
    echo "User:         $USER_NAME"
    echo "Script:       tests/eclipse_selftest.sh"
    echo "Mode:         $([ "$QUICK" = 1 ] && echo 'quick' || echo 'full')"
    echo
} > "$TXT_LOG"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

run_count() {
    local flags="$1"
    local out
    out="$(eval "$CLI $flags" 2>/dev/null)" || return 1
    out="$(echo "$out" | tail -n1 | tr -d ',')"
    [[ "$out" =~ ^[0-9]+$ ]] && echo "$out" || return 1
}

assert_count() {
    local flags="$1" expected="$2" label="$3"
    local got
    if ! got="$(run_count "$flags")"; then
        fail "$label (command failed) → $flags"
        return
    fi
    if [ "$got" = "$expected" ]; then
        ok "$label → $got"
    else
        fail "$label → expected $expected, got $got ($flags)"
    fi
}

assert_positive() {
    local flags="$1" label="$2"
    local got
    if ! got="$(run_count "$flags")"; then
        fail "$label (command failed) → $flags"
        return
    fi
    if [ "$got" -gt 0 ]; then
        ok "$label → $got"
    else
        fail "$label → $got (expected > 0) ($flags)"
    fi
}

assert_exit() {
    local expected="$1" flags="$2" label="$3"
    local rc=0
    eval "$CLI $flags" >/dev/null 2>&1 || rc=$?
    if [ "$rc" = "$expected" ]; then
        ok "$label → exit $rc"
    else
        fail "$label → expected exit $expected, got $rc"
    fi
}

assert_file() {
    local f="$1" label="$2"
    if [ -s "$f" ]; then
        local n
        n=$(wc -l < "$f" | tr -d ' ')
        ok "$label → $(basename "$f") ($n lines)"
    else
        fail "$label → $(basename "$f") (missing or empty)"
    fi
}

assert_contains() {
    local needle="$1" haystack="$2" label="$3"
    if echo "$haystack" | grep -qF "$needle"; then
        ok "$label"
    else
        fail "$label (expected '$needle')"
    fi
}

# ---------------------------------------------------------------------------
# Section 1: UI and metadata
# ---------------------------------------------------------------------------

section "1. UI and metadata"

v="$("$CLI" --version 2>&1)"
assert_contains "ECLIPSE-CLI" "$v" "--version prints CLI name"
assert_contains "Data version:" "$v" "--version prints data version marker"

ex="$("$CLI" --examples 2>&1)"
assert_contains "Example Queries" "$ex" "--examples prints gallery"

ab="$("$CLI" --about 2>&1)"
assert_contains "About ECLIPSE" "$ab" "--about prints about block"

hl="$("$CLI" --help 2>&1)"
assert_contains "QUICK EXAMPLES" "$hl" "--help prints examples epilog"

# ---------------------------------------------------------------------------
# Section 2: Golden counts (pinned)
# ---------------------------------------------------------------------------

section "2. Golden counts (pinned to data v1.0.0)"

for flags in "${!GOLD[@]}"; do
    assert_count "$flags" "${GOLD[$flags]}" "golden: $flags"
done

# ---------------------------------------------------------------------------
# Section 3: --examples commands
# ---------------------------------------------------------------------------

section "3. Commands from --examples"

assert_positive "--st 131 --count"                             "ST131"
assert_positive "--phylogroup B2 --count"                      "phylogroup B2"
assert_positive "--serotype O25:H4 --count"                    "serotype O25:H4"
assert_positive "--fumc 11 --count"                            "fumC11"
assert_positive "--fimh 30 --count"                            "fimH30"
assert_positive "--country Ghana --count"                      "country Ghana"
assert_positive "--region Africa --source blood --count"       "Africa + blood"
assert_positive "--host 'Homo sapiens' --count"                "host human"
assert_positive "--amr blaCTX-M-15 --count"                    "AMR blaCTX-M-15"
assert_positive "--amr blaCTX-M-15,blaTEM-1 --any --count"     "AMR any (CTX-M-15|TEM-1)"
assert_positive "--vir aap --count"                           "VIR aap"
assert_positive "--plasmid IncFIA --count"                     "PLASMID IncFIA"
assert_positive "--crab --count"                               "carbapenemase"
assert_positive "--complete-only --count"                      "complete genomes"
assert_positive "--min-completeness 95 --count"                "min completeness 95"
assert_positive "--complete-only --max-contamination 2 --count" "complete + low contam"

# ---------------------------------------------------------------------------
# Section 4: Export formats
# ---------------------------------------------------------------------------

section "4. Export formats"

if [ "$QUICK" = 1 ]; then
    skip "all export checks (--quick)"
else
    "$CLI" --st 131 -o "$WORKDIR/st131.txt" 2>/dev/null
    assert_file "$WORKDIR/st131.txt" "--st 131 -o st131.txt"

    "$CLI" --st 131 --format tsv,accession -o "$WORKDIR/st131_results" 2>/dev/null
    assert_file "$WORKDIR/st131_results.tsv" "--format tsv"
    assert_file "$WORKDIR/st131_results.txt" "--format accession"

    "$CLI" --amr blaCTX-M-15 --format csv,json,accession -o "$WORKDIR/ctxm" 2>/dev/null
    assert_file "$WORKDIR/ctxm.csv"  "--format csv"
    assert_file "$WORKDIR/ctxm.json" "--format json"
    assert_file "$WORKDIR/ctxm.txt"  "--format accession"

    "$CLI" --st 131 --format biosample -o "$WORKDIR/st131_bs" 2>/dev/null
    assert_file "$WORKDIR/st131_bs_biosamples.txt" "--format biosample"

    "$CLI" --st 131 --format bioproject -o "$WORKDIR/st131_bp" 2>/dev/null
    assert_file "$WORKDIR/st131_bp_bioprojects.txt" "--format bioproject"

    # POSIX trailing-newline: .txt line count should equal --count
    n_count="$(run_count "--st 131 --count")"
    n_lines="$(wc -l < "$WORKDIR/st131.txt" | tr -d ' ')"
    if [ "$n_count" = "$n_lines" ]; then
        ok "accession .txt line count == --count ($n_count)"
    else
        fail "accession .txt line count mismatch: file=$n_lines, count=$n_count"
    fi
fi

# ---------------------------------------------------------------------------
# Section 5: --list fields
# ---------------------------------------------------------------------------

section "5. --list fields"

for field in st serotype phylogroup country fumc fimh; do
    out="$("$CLI" --list "$field" 2>/dev/null)"
    if echo "$out" | grep -q "unique values"; then
        ok "--list $field"
    else
        fail "--list $field (no 'unique values' header)"
    fi
done

# ---------------------------------------------------------------------------
# Section 6: Boolean identities (X + not-X = total)
# ---------------------------------------------------------------------------

section "6. Boolean identities"

TOTAL="$(run_count "--count")"
if [ -z "$TOTAL" ]; then
    fail "could not obtain total genome count (eclipse --count)"
else
    note "total genomes: $TOTAL"

    while IFS='|' read -r pos_flags neg_flags; do
        pos="$(run_count "$pos_flags --count")"
        neg="$(run_count "$neg_flags --count")"
        sum=$((pos + neg))
        if [ "$sum" = "$TOTAL" ]; then
            ok "X + not-X = $TOTAL  ($pos + $neg)  [${pos_flags#--}]"
        else
            fail "X + not-X mismatch for $pos_flags: $pos + $neg = $sum ≠ $TOTAL"
        fi
    done <<'PAIRS'
--st 131|--not-st 131
--serotype O25:H4|--not-serotype O25:H4
--phylogroup B2|--not-phylogroup B2
PAIRS
fi

# ---------------------------------------------------------------------------
# Section 7: Loud failures and exit codes
# ---------------------------------------------------------------------------

section "7. Error paths"

assert_exit 1 "--amr this_gene_does_not_exist_xyz --count" \
            "unknown gene → exit 1"

assert_exit 1 "--lineage FAKE_LINEAGE_XYZ --count" \
            "unknown lineage → exit 1"

assert_exit 1 "--format nonsense --count" \
            "unknown format → exit 1"

assert_exit 1 "--list no_such_field" \
            "unknown --list field → exit 1"

# ---------------------------------------------------------------------------
# Section 8: Config file
# ---------------------------------------------------------------------------

section "8. Config file"

if [ "$QUICK" = 1 ]; then
    skip "config file test (--quick)"
else
    cat > "$WORKDIR/cfg.json" <<'JSON'
{
  "st": "131",
  "country": "United States",
  "format": "accession"
}
JSON
    cfg_count="$("$CLI" --config "$WORKDIR/cfg.json" --count 2>/dev/null | tail -n1 | tr -d ',')"
    if [[ "$cfg_count" =~ ^[0-9]+$ ]] && [ "$cfg_count" -gt 0 ]; then
        ok "config file → $cfg_count genomes"
    else
        fail "config file query → $cfg_count"
    fi

    cat > "$WORKDIR/bad_cfg.json" <<'JSON'
{"not_a_real_key": "value"}
JSON
    assert_exit 1 "--config '$WORKDIR/bad_cfg.json' --count" \
                "unknown config key → exit 1"
fi

# ---------------------------------------------------------------------------
# Section 9: --debug trace
# ---------------------------------------------------------------------------

section "9. --debug"

dbg="$("$CLI" --st 131 --debug --count 2>&1)"
assert_contains "[debug]" "$dbg" "--debug prints trace to stderr"

# ---------------------------------------------------------------------------
# Section 10: --data-dir override
# ---------------------------------------------------------------------------

section "10. --data-dir override"

vfull="$("$CLI" --version 2>&1)"
DD="$(echo "$vfull" | grep -oE '\([^)]+\)$' | tr -d '()')"

if [ -n "$DD" ] && [ -d "$DD" ]; then
    dd_count="$("$CLI" --data-dir "$DD" --count 2>/dev/null | tail -n1 | tr -d ',')"
    if [[ "$dd_count" =~ ^[0-9]+$ ]] && [ "$dd_count" -gt 0 ]; then
        ok "--data-dir $DD → $dd_count genomes"
    else
        fail "--data-dir $DD → $dd_count"
    fi
else
    skip "--data-dir override (could not extract data dir from --version)"
fi

# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------

section "Summary"
emit "$GREEN_C" "  pass  $PASS"
emit "$RED_C"   "  fail  $FAIL"
emit "$GRAY_C"  "  skip  $SKIP"

if [ "$FAIL" = 0 ]; then
    STATUS="✓ All tests passed"
    RC=0
else
    STATUS="✗ $FAIL test(s) failed"
    RC=1
fi
emit "$BOLD" ""
emit "$BOLD" "  $STATUS"

# Append summary block to txt log
{
    echo
    echo "Summary"
    echo "======="
    echo "pass: $PASS"
    echo "fail: $FAIL"
    echo "skip: $SKIP"
    echo "status: $STATUS"
} >> "$TXT_LOG"

# Write markdown version with header + fenced content
{
    echo "# ECLIPSE-CLI self-test results"
    echo
    echo "**Date (UTC):** $DATE_UTC  "
    echo "**CLI version:** $CLI_VERSION  "
    echo "**Data info:** $DATA_VERSION_LINE  "
    echo "**Host:** $HOST  "
    echo "**User:** $USER_NAME  "
    echo "**Script:** \`tests/eclipse_selftest.sh\`  "
    echo "**Mode:** $([ "$QUICK" = 1 ] && echo quick || echo full)  "
    echo
    echo "## Summary"
    echo
    echo "| result | count |"
    echo "|--------|------:|"
    echo "| pass   | $PASS |"
    echo "| fail   | $FAIL |"
    echo "| skip   | $SKIP |"
    echo
    if [ "$FAIL" = 0 ]; then
        echo "**Result: $STATUS**"
    else
        echo "**Result: $STATUS**"
    fi
    echo
    echo "## Transcript"
    echo
    echo '```'
    cat "$TXT_LOG"
    echo '```'
} > "$MD_LOG"

# Update latest copies
cp "$TXT_LOG" "$RESULTS_DIR/latest.txt"
cp "$MD_LOG"  "$RESULTS_DIR/latest.md"

# Show file paths on terminal
printf "\n" >&2
printf "%sResults saved:%s\n" "$CYAN_C" "$RESET" >&2
printf "  %s\n" "$TXT_LOG" >&2
printf "  %s\n" "$MD_LOG" >&2
printf "  %s (latest)\n" "$RESULTS_DIR/latest.txt" >&2

exit "$RC"
