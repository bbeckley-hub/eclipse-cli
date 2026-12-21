# ECLIPSE-CLI self-test results

**Date (UTC):** 2026-12-21 14:55:51 UTC  
**CLI version:** ECLIPSE-CLI v0.1.0 — University of Ghana Medical School, Accra, Ghana  
**Data info:**  Data version: 1.0.0  (/home/brown-beckley/anaconda3/share/eclipse/data)  
**Host:** brown-beckley-Lenovo-ideapad-320-14AST  
**User:** brown-beckley  
**Script:** `tests/eclipse_selftest.sh`  
**Mode:** full  

## Summary

| result | count |
|--------|------:|
| pass   | 53 |
| fail   | 0 |
| skip   | 0 |

**Result: ✓ All tests passed**

## Transcript

```
ECLIPSE-CLI self-test results
==============================
Date (UTC):   2026-12-21 14:55:51 UTC
CLI version:  ECLIPSE-CLI v0.1.0 — University of Ghana Medical School, Accra, Ghana
Data info:     Data version: 1.0.0  (/home/brown-beckley/anaconda3/share/eclipse/data)
Host:         brown-beckley-Lenovo-ideapad-320-14AST
User:         brown-beckley
Script:       tests/eclipse_selftest.sh
Mode:         full


━━━ 1. UI and metadata ━━━
  ✓ --version prints CLI name
  ✓ --version prints data version marker
  ✓ --examples prints gallery
  ✓ --about prints about block
  ✓ --help prints examples epilog

━━━ 2. Golden counts (pinned to data v1.0.0) ━━━
  ✓ golden: --serotype O157:H7 --count → 1702
  ✓ golden: --country 'United Kingdom' --count → 54664
  ✓ golden: --serotype O25:H4 --count → 3888
  ✓ golden: --serotype O6:H1 --count → 825
  ✓ golden: --country China --count → 25133
  ✓ golden: --country 'United States' --count → 168623

━━━ 3. Commands from --examples ━━━
  ✓ ST131 → 4650
  ✓ phylogroup B2 → 12400
  ✓ serotype O25:H4 → 3888
  ✓ fumC11 → 8979
  ✓ fimH30 → 4442
  ✓ country Ghana → 543
  ✓ Africa + blood → 660
  ✓ host human → 194550
  ✓ AMR blaCTX-M-15 → 608
  ✓ AMR any (CTX-M-15|TEM-1) → 1042
  ✓ VIR csgA → 141
  ✓ PLASMID IncFIB → 651
  ✓ carbapenemase → 234
  ✓ complete genomes → 8454
  ✓ min completeness 95 → 53684
  ✓ complete + low contam → 5273

━━━ 4. Export formats ━━━
  ✓ --st 131 -o st131.txt → st131.txt (4650 lines)
  ✓ --format tsv → st131_results.tsv (4651 lines)
  ✓ --format accession → st131_results.txt (4650 lines)
  ✓ --format csv → ctxm.csv (609 lines)
  ✓ --format json → ctxm.json (25537 lines)
  ✓ --format accession → ctxm.txt (608 lines)
  ✓ --format biosample → st131_bs_biosamples.txt (4647 lines)
  ✓ --format bioproject → st131_bp_bioprojects.txt (425 lines)
  ✓ accession .txt line count == --count (4650)

━━━ 5. --list fields ━━━
  ✓ --list st
  ✓ --list serotype
  ✓ --list phylogroup
  ✓ --list country
  ✓ --list fumc
  ✓ --list fimh

━━━ 6. Boolean identities ━━━
  → total genomes: 431592
  ✓ X + not-X = 431592  (4650 + 426942)  [st 131]
  ✓ X + not-X = 431592  (3888 + 427704)  [serotype O25:H4]
  ✓ X + not-X = 431592  (12400 + 419192)  [phylogroup B2]

━━━ 7. Error paths ━━━
  ✓ unknown gene → exit 1 → exit 1
  ✓ unknown lineage → exit 1 → exit 1
  ✓ unknown format → exit 1 → exit 1
  ✓ unknown --list field → exit 1 → exit 1

━━━ 8. Config file ━━━
  ✓ config file → 1439 genomes
  ✓ unknown config key → exit 1 → exit 1

━━━ 9. --debug ━━━
  ✓ --debug prints trace to stderr

━━━ 10. --data-dir override ━━━
  ✓ --data-dir /home/brown-beckley/anaconda3/share/eclipse/data → 431592 genomes

━━━ Summary ━━━
  pass  53
  fail  0
  skip  0

  ✓ All tests passed

Summary
=======
pass: 53
fail: 0
skip: 0
status: ✓ All tests passed
```
