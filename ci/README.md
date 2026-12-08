# CI

This file is for anyone changing this repository's CI: its workflows, the
`helm-charts-ci` package here in `ci/`, or the tools and settings the checks read.

CI checks each kind of content a change touches (charts, the common library's
cluster behaviour, scripts, workflows, docs, and the repository as a whole) with
that kind's own checks. Checks compare the commit under test with its first
parent, so a pull request fails only on what it introduces. One job, the gate,
turns every result into `Required checks passed`, the only check the org ruleset
requires. gitops deploys most charts from this repository's `HEAD`, so a merge
deploys them.

## Three tiers

- **Tier 1**, `ci-pr.yaml` and `ci-main.yaml`, are the only CI workflows with
  triggers. `ci-pr.yaml` holds `detect-changes`, one calling job per component,
  the Renovate review and autofix, and the gate. `ci-main.yaml` runs every
  component in full on each push to `main` and ends in `Main checks passed`,
  which nothing requires.
- **Tier 2**, `<component>-ci-pr.yaml` and `<component>-ci-main.yaml`, call the
  component's leaves with `full: false` or `full: true`. Each pair calls the same
  leaves; keep them in step.
- **Tier 3**, `<component>-<check>.yaml`, are leaves. Each checks out the commit
  under test with its first parent, installs the tools, and runs one command.

`detect-changes` matches the changed files against
`.github/workflows/config/path-filters.yaml` with dorny/paths-filter. Every
component's filter includes the CI plumbing, so a change to the orchestration
runs everything, and file names start with the component, so a change to a
component's own workflows runs it. The `ci/full-run` label runs every component.
The gate allows a component to be skipped only when `detect-changes` found it
unchanged, and it lives in `ci-pr.yaml`, never in a called workflow, whose check
name would gain a prefix.

## Components

| Component | Leaves and what they run |
| --- | --- |
| `charts` | Per chart (see below). `charts-lint`: `helm lint --strict` per values set. `charts-test`: helm-unittest suites and the chart's Python tests. Both run on Helm 4 and Helm 3. `charts-schemas`: the generated values schema is current; for common, the vendored output schemas match their pinned sources; for postgresql, kafka and common, the examples validate against their pinned CRDs. `charts-render`: the chart rendered before and after, checked with kubeconform, pluto and kube-linter; `charts-render-report` merges every chart's render into `rendered-changes` for the Renovate review. |
| `cluster` | `cluster-test`: the common library's admission and Gateway API tests in a kind cluster per node image in `config.yaml`. It takes about 20 minutes, so only common library changes run it on a pull request. |
| `scripts` | `scripts-lint`: ShellCheck, shfmt and ruff. `scripts-test`: pytest on `ci/tests`. |
| `workflows` | `workflows-lint`: actionlint, zizmor and the workflow schema. |
| `docs` | `docs-lint`: markdownlint, and lychee on links between this repository's files. |
| `repo` | `repo-lint`: yamllint, whitespace and end-of-file hooks, and the Renovate config validator. `repo-secrets`: gitleaks, reporting without failing. |

The `charts` component fans out per chart. `charts-detect-changes` runs `list-changed-charts`,
which picks the charts a change touches, plus every chart built on the local
common library when common changes, or every chart when the change touches CI
itself (`ci/`, the charts workflows, the orchestrators, the uv workspace) and on
`main`. Each check then runs as a matrix with one job per chart it applies to:
`test` only for charts with tests, `schemas` only for charts with schema checks,
and `render` for every chart but the common library. A chart's checks show up
and fail on their own, such as `charts / lint (blender) / Lint`.

A values set is each values file in a chart's `ci/` and `examples/` directories,
or the chart's defaults when it has none; a chart that requires values ships a
`ci/` file with them.

`build-push-charts.yaml` publishes the common library on pushes to `main`, after
the charts and cluster components pass for what the push changed.

## Tools and code

- `mise.toml` asks for the latest release of every binary the checks run, and
  `mise.lock` records the version and checksum CI installs. Renovate moves the
  lockfile forward. Pin a version only when the latest breaks a check, with a
  comment saying why. Helm is listed twice: Argo CD renders these charts with
  Helm 3, so lint and tests also run on the latest Helm 3.
- `src/helm_charts_ci/` is the `helm-charts-ci` package, one command per check
  (`[project.scripts]` in `pyproject.toml`). The repository root holds the uv
  workspace and `uv.lock`.
- `config.yaml` holds the Kubernetes version renders are validated against and
  the kind node images; `kube-linter.yaml` configures kube-linter.
- Hygiene linters are prek hooks in `.pre-commit-config.yaml`, grouped by
  component; the leaves run their component's group.
- `autofix-verify.sh` is the Renovate autofix's verify step: it renders the
  patched charts and fails on an error the patch introduces.
- `scripts/` at the repository root holds only scripts run by hand.

## What fails

On a pull request, renders and chart lint fail only on errors the change
introduces, and the hygiene linters check only the files it changes. On `main`, every check covers the whole
repository and fails on existing findings too, until they are fixed.

## Run it locally

From the repository root, with mise and uv:

```sh
mise --cd ci install
uv run --package helm-charts-ci list-changed-charts --base HEAD^1
uv run --package helm-charts-ci lint-charts --chart blender
uv run --package helm-charts-ci test-charts --base HEAD^1
uv run --package helm-charts-ci check-schemas --chart common --cache /tmp/schema-sources
uv run --package helm-charts-ci render-charts --base HEAD^1 --head HEAD --out /tmp/rendered
uv run --package helm-charts-ci pytest ci/tests
prek run --group scripts --all-files
```

`--chart` checks one chart, and is repeatable; `--base` checks the charts
`list-changed-charts` would select; with neither, every chart. `render-charts --base HEAD` without
`--head` compares the working tree with the last commit.
