#!/usr/bin/env bash
# Reproducible IEEEtran compile for paper.tex.
# Prefers a local TinyTeX (TeX Live 2026) if present; otherwise uses pdflatex
# on PATH and the vendored IEEEtran class under vendor/ieeetran/.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TINYBIN="/workspace/tinytex/.TinyTeX/bin/x86_64-linux"
if [[ -x "$TINYBIN/pdflatex" ]]; then
  export PATH="$TINYBIN:$PATH"
fi
if ! command -v pdflatex >/dev/null 2>&1; then
  echo "pdflatex not found. Install TinyTeX v2026.11 (linux x86_64) to /workspace/tinytex" >&2
  echo "and tlmgr install ieeetran courier cite, or provide another TeX Live with IEEEtran." >&2
  exit 1
fi
export TEXINPUTS="${HERE}/vendor/ieeetran:${TEXINPUTS:-}"
cd "$HERE"
pdflatex -interaction=nonstopmode paper.tex
pdflatex -interaction=nonstopmode paper.tex
# Third pass lets pbalance shrink/equalize the last-page columns from the aux file.
pdflatex -interaction=nonstopmode paper.tex
# Page count
if command -v pdfinfo >/dev/null 2>&1; then
  pdfinfo paper.pdf | awk -F: '/^Pages/ {gsub(/ /,"",$2); print "PAGES="$2}'
else
  grep -o "Output written on paper.pdf ([0-9]* pages" paper.log
fi
