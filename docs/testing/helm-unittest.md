---
type: Authoring Standard
title: Chart tests
description: How a chart's helm-unittest suites select documents, assert failures, and prove they can fail.
tags:
  - helm
  - tests
  - helm-unittest
sources:
  - id: ci-charts
    title: helm-charts CI, test-charts (helm unittest --strict on each chart's tests/*_test.yaml)
    resource: ../../ci/src/helm_charts_ci/charts.py
  - id: ci-lock
    title: helm-charts CI tool versions (helm-unittest)
    resource: ../../ci/mise.lock
  - id: unittest-move
    title: Move chart render tests to helm-unittest (7957b9d)
    resource: https://github.com/a-homelab/helm-charts/commit/7957b9d
    author: human:ben
  - id: dragonflydb-review
    title: Review of the dragonflydb credentials change (0.3.0)
    resource: https://github.com/a-homelab/helm-charts/pull/7
    author: human:ben
generated:
  by: claude-code/claude-opus-5-5
  at: 2026-12-08T22:01:14Z
---

# Chart tests

## Rule

Test what a chart renders with helm-unittest suites in
`charts/<chart>/tests/*_test.yaml`. CI finds every suite on its own and runs
`helm unittest --strict` on each chart a change touches, on Helm 4 and Helm
3.[^ci-charts] Use pytest only for code: scripts a chart ships into containers,
and repository tooling.[^unittest-move]

Assert the values a test sets and the fields the chart owns. Do not pin copied
file bodies, default checksums, default image tags or whole-render snapshots,
which break on ordinary edits.[^unittest-move]

## Select documents by template

When a suite lists several templates, point each assertion at one with
`template:`. CI runs helm-unittest v1.3.0,[^ci-lock] which applies a
`documentSelector` to every template in the suite and fails with "document not
found" on each template that has no matching document.[^dragonflydb-review]

```yaml
      - equal:
          path: spec.refreshPolicy
          value: CreatedOnce
        template: templates/externalsecret-password.yaml
```

Use `documentSelector` for one template that renders several documents, such as
a `common.all` chart's `templates/all.yaml`. When several resources there share
a name, select on a field only one kind has, such as
`spec.template.metadata.labels["app.kubernetes.io/component"]` for a
Deployment.

## Failure assertions

A `failedTemplate` assertion in a multi-template suite needs the `template:` that
raises the error. Find it with `helm template`, whose message names the file:
`execution error at (dragonflydb/templates/dragonflydb.yaml:...)`. Match on the
message's own words, because the message is behaviour.

A schema error names the value differently on each Helm major: a dotted path on
Helm 3, a JSON pointer on Helm 4. Write the pattern to match both, such as
`backup(\.|/)enabled`.[^unittest-move]

## Prove a test can fail

Before trusting a new test, break the template it covers once, for example in a
scratch copy of the chart, and check that the test fails. An assertion on the
wrong document, or on a value the change does not affect, can pass without
testing anything.

[^ci-charts]: helm-charts CI, test-charts (helm unittest --strict on each chart's tests/*_test.yaml)
[^unittest-move]: Move chart render tests to helm-unittest (7957b9d)
[^ci-lock]: helm-charts CI tool versions (helm-unittest)
[^dragonflydb-review]: Review of the dragonflydb credentials change (0.3.0)
