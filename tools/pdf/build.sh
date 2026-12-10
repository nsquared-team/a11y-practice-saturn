#!/bin/bash
# Build both test PDFs into pdfs/. Needs Docker and nothing else.
set -euo pipefail
cd "$(dirname "$0")/../.."

docker build -q -t saturn-pdf tools/pdf
mkdir -p pdfs
run() { docker run --rm -v "$PWD:/repo" saturn-pdf python "$@"; }
run /repo/tools/pdf/brochure.py /repo/pdfs/aurelia-brochure.pdf
run /repo/tools/pdf/floor_plans.py /repo/pdfs/aurelia-floor-plans.pdf
