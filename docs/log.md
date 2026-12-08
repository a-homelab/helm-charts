# Update log

## 2026-12-08

* Added [Values files](values/values-file.md), [Chart tests](testing/helm-unittest.md)
  and [Change a chart that gitops deploys](playbooks/change-a-deployed-chart.md),
  from the Immich and dragonflydb work (pull requests #3 and #7).
* [Helpers](templates/helpers.md) and [Readable templates](templates/readable-templates.md):
  a render guard or a choice between branches stays in the template, even with
  several callers, and no helper returns a map for callers to pick fields from.
* [Validation](templates/validation.md): `required` and `fail` stay out of helpers
  that return data.
* [Rendering idioms](templates/rendering-idioms.md): branch on several sources with
  `if`, because `with` takes no `else if`.

## 2026-11-15

* Replaced the pair exception in [Readable templates](templates/readable-templates.md)
  with one resource per file, without exceptions, and listed the PostgreSQL
  templates that still render more than one kind.

## 2026-11-06

* Added the template authoring standards and the refactor playbook, from the
  PostgreSQL chart refactor and Helm's published guidance.
