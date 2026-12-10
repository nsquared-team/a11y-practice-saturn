#!/bin/bash
# Check that both PDFs still fail exactly as SEEDED-ISSUES.md says. Run build.sh first.
set -euo pipefail
cd "$(dirname "$0")/../.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

run() { docker run --rm -i -v "$PWD:/repo:ro" -v "$tmp:/tmp/out" saturn-pdf "$@"; }
# veraPDF exits 1 when a file fails validation, which is what the broken files should do.
verapdf() { docker run --rm -v "$1:/data:ro" verapdf/cli -f ua1 --format json "/data/$2" > "$tmp/$3.json" || true; }

# The same brochure with nothing planted must pass, so every failure below was planted.
run python /repo/tools/pdf/brochure.py /tmp/out/clean.pdf --breaks none
verapdf "$tmp" clean.pdf clean
verapdf "$PWD/pdfs" aurelia-brochure.pdf brochure
verapdf "$PWD/pdfs" aurelia-floor-plans.pdf floor-plans

run python - <<'PY'
import json, subprocess

EXPECTED = {   # veraPDF rule -> failed checks
    "clean": {},
    "brochure": {"7.2-2": 7, "7.2-33": 2, "7.2-34": 80, "7.3-1": 4, "7.4.2-1": 1,
                 "7.18.1-2": 3, "7.18.1-3": 3, "7.18.5-2": 3},
    "floor-plans": {"6.2-1": 1, "7.1-3": 2, "7.1-8": 1, "7.1-10": 1, "7.1-11": 1},
}

def sh(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout

ok = True
for name in ("clean", "brochure", "floor-plans"):
    result = json.load(open(f"/tmp/out/{name}.json"))["report"]["jobs"][0]["validationResult"]
    result = result[0] if isinstance(result, list) else result
    found = {f'{r["clause"]}-{r["testNumber"]}': r["failedChecks"]
             for r in result["details"]["ruleSummaries"] if r["ruleStatus"] == "FAILED"}
    print(f"{name}: veraPDF failures {found or 'none'}")
    if found != EXPECTED[name]:
        ok = False
        print(f"  UNEXPECTED, wanted {EXPECTED[name]}")

plans = "/repo/pdfs/aurelia-floor-plans.pdf"
text = sh("pdftotext", plans, "-").strip()
fonts = sh("pdffonts", plans).splitlines()[2:]
print(f"floor-plans: {len(text)} characters of text, {len(fonts)} fonts")
ok = ok and not text and not fonts
print("OK" if ok else "FAILED")
raise SystemExit(not ok)
PY
