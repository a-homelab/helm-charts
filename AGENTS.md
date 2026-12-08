# AGENTS.md

Helm charts a-homelab writes itself: application charts under `charts/`, and
`common`, the library chart most new charts build on. a-homelab/gitops deploys
most of them from this repository's `HEAD`, so a merge to `main` deploys them.

## Chart authoring

Before writing or changing a template, read [docs/index.md](docs/index.md): an
Open Knowledge Format bundle with the template authoring rules. The common
library's contract is in [charts/common/README.md](charts/common/README.md).

## CI

Read [ci/README.md](ci/README.md) before changing CI. `ci-pr.yaml` detects which
kinds of content a pull request changes and calls one workflow per kind;
`ci-main.yaml` runs every kind on each push to `main`. Only the
`Required checks passed` job is required. CI's code is the `helm-charts-ci` uv
workspace member in `ci/`, and every other tool comes from `ci/mise.toml` and
`ci/mise.lock` at its latest release. `scripts/` holds only scripts run by hand.

- Test the CI code: `uv run --package helm-charts-ci pytest ci/tests`.
- Check a chart: `uv run --package helm-charts-ci lint-charts --chart <chart>`, then
  `test-charts`, `check-schemas --cache /tmp/schema-sources` and
  `render-charts --base HEAD^1 --head HEAD --out /tmp/rendered` the same way. CI runs
  each check once per chart a change touches (`list-changed-charts`).
- A chart that needs values to render ships them in `charts/<chart>/ci/`; CI lints,
  tests and renders it with each file there and in `examples/`.

## Renovate

Renovate opens update PRs from `renovate.jsonc`, which extends
`a-homelab/renovate-config`. CI renders each chart a PR touches, and the shared
Renovate review and autofix from `a-homelab/github-actions` read the render and
[the review guide](.github/renovate-review.md). An update automerges once the
review passes it clean; common library updates and majors wait for Ben.

## Conventions

- Commit subjects follow Conventional Commits: `fix:` or `feat:` for a change to
  what a chart ships, `chore:`, `ci:` or `docs:` for the rest. Commit on `main`;
  Ben pushes.
- This repository is public. Commits, issues and comments carry no session
  history, links to private repositories' files, or names of private systems
  beyond what the docs already show.
- ASCII only: `rg -n '[^\x00-\x7F]' --glob '!charts/common/schema/vendor/**' .`
  should print nothing for the files you change.
