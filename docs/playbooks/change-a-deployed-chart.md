---
type: Playbook
title: Change a chart that gitops deploys
description: How to find every gitops consumer of a chart and prove a change leaves their renders alone before merging.
tags:
  - helm
  - gitops
  - compatibility
sources:
  - id: agents
    title: helm-charts AGENTS.md (gitops deploys most charts from HEAD)
    resource: ../../AGENTS.md
  - id: values-file
    title: Values files
    resource: /values/values-file.md
  - id: dragonflydb-fix
    title: Dragonfly env fix (0.2.1), consumer renders diffed
    resource: https://github.com/a-homelab/helm-charts/pull/3
  - id: dragonflydb-review
    title: Review of the dragonflydb credentials change (0.3.0)
    resource: https://github.com/a-homelab/helm-charts/pull/7
    author: human:ben
generated:
  by: claude-code/claude-opus-5-5
  at: 2026-12-08T22:01:14Z
---

# Change a chart that gitops deploys

## Summary

a-homelab/gitops deploys most charts from this repository's `HEAD`, so merging a
chart change deploys it to every Application that reads the chart that
way.[^agents] Before merging, find those consumers and show that the change
leaves their renders alone, or changes them only as intended. Both dragonflydb
changes in December 2026 were checked this way.[^dragonflydb-fix][^dragonflydb-review]

### Prerequisites

- A checkout of a-homelab/gitops beside this repository, at its `main`.
- The chart's version from `main`, exported to a scratch directory, to render the
  before side.

### Steps

1. From the gitops checkout, list the Applications that read the chart:

   ```sh
   rg -l 'charts/CHART\b' apps/*/charts/apps/templates
   ```

   Replace `CHART` with the chart's directory name, for example `dragonflydb`.
2. In each Application, read the source for the chart. A `targetRevision` of
   `HEAD` deploys on merge; a commit or tag deploys only when gitops moves the pin.
   Note the source's `releaseName` and its `valueFiles`.
3. Export the chart from `main` to a scratch directory:

   ```sh
   mkdir -p /tmp/before && git archive origin/main charts/CHART | tar -x -C /tmp/before
   ```

4. For each HEAD consumer, render the chart before and after with the
   consumer's release name and values, and compare the output:

   ```sh
   diff \
     <(helm template RELEASE /tmp/before/charts/CHART -n NAMESPACE -f GITOPS/VALUES_FILE) \
     <(helm template RELEASE charts/CHART -n NAMESPACE -f GITOPS/VALUES_FILE)
   ```

   Replace the following:
   - `RELEASE`: the source's `releaseName`.
   - `NAMESPACE`: the Application's destination namespace.
   - `GITOPS`: the path to the gitops checkout.
   - `VALUES_FILE`: the source's values file, with
     `$values/{{ .Values.global.argocd.basePath }}` replaced by the
     Application's category directory, for example
     `apps/cluster-addons/values-files/codecov-dragonflydb/values.yaml`.

   The only expected difference is the `helm.sh/chart` label when the version
   changed.
5. Record the result in the pull request: each consumer, and whether its render
   is unchanged or what changed and why.

## Renamed and removed keys

A chart without a `values.schema.json` silently ignores a key it no longer reads,
so a consumer that still sets it gets the chart's default instead. For
dragonflydb, renaming `auth.password.existingSecret` would have made three
consumers generate new passwords their clients did not have. Keep the old key as
an alias until the consumers move ([Values files](../values/values-file.md)),
and migrate them in gitops in a separate change.[^values-file][^dragonflydb-review]

## Merge order

When a gitops change needs the chart change, merge the chart first. gitops CI
renders charts from this repository's `main`, so its render reports the old
chart until then.

[^agents]: helm-charts AGENTS.md (gitops deploys most charts from HEAD)
[^dragonflydb-fix]: Dragonfly env fix (0.2.1), consumer renders diffed
[^dragonflydb-review]: Review of the dragonflydb credentials change (0.3.0)
[^values-file]: Values files
