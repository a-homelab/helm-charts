#!/usr/bin/env bash
# Autofix's verify-run for this repository: renders every chart the patch
# touches before and after it and checks the result, as charts-render.yaml does
# for a pull request, failing on an error the patch introduces. Autofix's
# verify job checks out the PR head with the patch applied, and the PR's base
# commit at $RENOVATE_AUTOFIX_BASE; the tools and this script come from the
# base, so a PR can't change what checks it. The job has no mise, so this
# downloads the latest release, as mise-action does elsewhere, and checks it
# against the checksum file published with it; ci/mise.toml's min_version
# guards the floor, and the tools themselves come from ci/mise.lock. The job
# holds no secrets, so charts that pull common 0.1.0 from the private registry
# fail to render on both sides, which doesn't fail the check.
set -euo pipefail

base=${RENOVATE_AUTOFIX_BASE:?set by renovate-autofix.yaml}
# The /releases/latest redirect names the tag without the rate-limited API.
tag=$(curl -fsSLI -o /dev/null -w '%{url_effective}' https://github.com/jdx/mise/releases/latest)
tag=${tag##*/}
asset="mise-${tag}-linux-x64.tar.gz"
release="https://github.com/jdx/mise/releases/download/${tag}"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL --retry 3 -o "$work/$asset" "$release/$asset"
curl -fsSL --retry 3 -o "$work/SHASUMS256.txt" "$release/SHASUMS256.txt"
(cd "$work" && grep -E "  (\./)?${asset}\$" SHASUMS256.txt | sed 's|  \./|  |' | sha256sum --check --quiet)
tar -xzf "$work/$asset" -C "$work"
mise="$work/mise/bin/mise"

export MISE_TRUSTED_CONFIG_PATHS="$base/ci"
"$mise" --cd "$base/ci" install --locked
"$mise" --cd "$base/ci" exec -- \
  uv run --project "$base" --frozen --package helm-charts-ci \
  render-charts --repo "$PWD" --base HEAD --out "$work/rendered" --fail-on-error
