#!/usr/bin/env bash
# Autofix's verify-run: renders every chart the patch touches before and after
# it and fails when a render that passed before the patch fails after it.
# Autofix's verify job checks out the PR head with the patch applied, and the
# PR's base commit at $RENOVATE_AUTOFIX_BASE; this script and the render script
# come from the base, so a PR can't change what checks it. The job holds no
# secrets, so charts that pull common 0.1.0 from the private registry fail to
# render on both sides, which doesn't fail the check.
set -euo pipefail

base=${RENOVATE_AUTOFIX_BASE:?set by renovate-autofix.yaml}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# The runner's Python refuses `pip install` outside a virtual environment.
python3 -m venv "$work/venv"
"$work/venv/bin/pip" install --quiet --requirement "$base/scripts/requirements-render.txt"
"$work/venv/bin/python" "$base/scripts/render_changed_charts.py" \
  --repo "$PWD" --base HEAD --out "$work/rendered" --fail-on-new-error
