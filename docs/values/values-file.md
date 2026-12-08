---
type: Authoring Standard
title: Values files
description: How a chart's own values.yaml documents its keys, keeps examples lint-clean, and keeps renamed keys working.
tags:
  - helm
  - values
  - readability
sources:
  - id: gitops-helm-values
    title: a-homelab/gitops, Helm values files, Our own charts
    resource: https://github.com/a-homelab/gitops/blob/main/docs/helm-values.md
  - id: yamllint-config
    title: This repository's yamllint hook, run with --strict
    resource: ../../.pre-commit-config.yaml
  - id: helm-schema
    title: Helm charts, Schema files
    resource: https://helm.sh/docs/topics/charts/#schema-files
  - id: common-schema
    title: Common library chart, Schemas and validation
    resource: ../../charts/common/README.md
  - id: dragonflydb-review
    title: Review of the dragonflydb credentials change (0.3.0)
    resource: https://github.com/a-homelab/helm-charts/pull/7
    author: human:ben
generated:
  by: claude-code/claude-opus-5-5
  at: 2026-12-08T22:01:14Z
---

# Values files

## Rule

A chart's `values.yaml` is the reference for its keys. Every key has a comment
that says what it does, its options, when it takes effect and any hazard, with a
link to the upstream API it passes through.[^gitops-helm-values] This inverts
the omit rule that gitops applies to the values files it writes for these
charts.

## Comments and examples

- Put each comment on the lines above its key, indented like the key.
- Put a commented example above the key it illustrates, never under it:

  ```yaml
  # existingSecret:
  #   name: my-existing-secret
  #   key: my-secret-key
  existingSecret: {}
  ```

- Write an optional key the templates read as a real key with an empty value,
  such as `clientCaCertSecret: {}`, rather than as a comment.

CI runs yamllint with `--strict` on every file a change touches, so a
`comments-indentation` warning fails the change, including one that predates
it.[^yamllint-config] The dragonflydb chart's examples were moved above their
keys for this reason.[^dragonflydb-review]

## Schema

Give the chart a `values.schema.json` when it can have one. Helm rejects
unknown keys and wrong types against it before rendering, and reports every
violation at once.[^helm-schema] Charts on the common library generate theirs
with `scripts/common_schema.py` from `schema/extensions.json`.[^common-schema]

Without a schema, Helm ignores a key it does not know. A renamed key then does
nothing for a consumer that still sets the old name, and the chart falls back to
its default without an error. See
[Change a chart that gitops deploys](../playbooks/change-a-deployed-chart.md).

## Renamed and removed keys

- Keep an old key working as an alias until every consumer has moved, and say
  in its comment which key replaces it.
- Group compatibility aliases at the end of their section, after the keys that
  replace them.[^gitops-helm-values]
- Remove a key no template reads, in the same change that stops reading it.

The dragonflydb chart kept `auth.password.existingSecret` as an alias for
`credentials.mode: existing`, because argocd, codecov and oauth2-proxy set it
and the chart has no schema.[^dragonflydb-review]

[^gitops-helm-values]: a-homelab/gitops, Helm values files, Our own charts
[^yamllint-config]: This repository's yamllint hook, run with --strict
[^dragonflydb-review]: Review of the dragonflydb credentials change (0.3.0)
[^helm-schema]: Helm charts, Schema files
[^common-schema]: Common library chart, Schemas and validation
