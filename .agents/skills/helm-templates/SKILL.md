---
name: helm-templates
description: Author, refactor or review Helm charts in this repository to its readability standards. Use when writing or changing files under charts/*/templates, a chart's values.yaml or its tests, adding or removing named templates in _helpers.tpl, changing a chart that a-homelab/gitops deploys, reviewing template readability, or asking where template logic or validation belongs.
---

# Helm template authoring

`docs/` holds the standards. Read them rather than working from this summary.

## Before you write

Read [the core rule](../../../docs/templates/readable-templates.md), then the
docs for your task:

- Adding or moving a named template: [Helpers](../../../docs/templates/helpers.md).
- Optional blocks, overrides or merges: [Rendering idioms](../../../docs/templates/rendering-idioms.md).
- Checking values: [Validation](../../../docs/templates/validation.md).
- Changing how a template is written but not what it renders:
  [Prove a template refactor](../../../docs/templates/prove-a-refactor.md).
- Changing a chart's `values.yaml`: [Values files](../../../docs/values/values-file.md).
- Adding or changing tests: [Chart tests](../../../docs/testing/helm-unittest.md).
- Any change to a chart gitops deploys from `HEAD`:
  [Change a chart that gitops deploys](../../../docs/playbooks/change-a-deployed-chart.md).

For charts that only call `common.all`, skip the template pages; the values,
tests and deployed-chart pages still apply.

## Check before you finish

- [ ] Each template reaches `apiVersion` after at most its guards or `range`, a
      validation include and one alias.
- [ ] Each alias and variable is used enough to earn it. Inline any used once
      or twice, and write out a value built only to fill one key.
- [ ] No resource is built in variables and serialized with `toYaml`.
- [ ] Each variable sits in the smallest block that uses it.
- [ ] Every helper has two or more callers, or fits an allowed exception. Count
      the callers of each `define`.
- [ ] No helper decides for its callers: each guard reads as a condition on
      values, each choice between branches sits beside its key, and no helper
      returns a map read back with `fromYaml` for fields.
- [ ] `required` and `fail` sit on the key or in its branch, or in a
      `validate` helper that renders nothing.
- [ ] Every chart field has one source, with no key able to render twice.
- [ ] Render output changed only where you meant it to.
- [ ] Every `values.yaml` key has a comment, examples sit above their keys,
      and yamllint `--strict` passes on the file.
- [ ] Each new test fails when the template it covers is broken; multi-template
      suites select by `template:`.
- [ ] Every gitops consumer that reads the chart at `HEAD` renders as intended,
      and renamed keys keep working as aliases.
- [ ] Tests pass, and the chart version is bumped when the templates changed.

When a standard does not fit, follow its reasoning, and say so in your report.
