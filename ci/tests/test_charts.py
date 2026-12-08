"""Tests for charts.py's chart selection; Helm is not run."""

from helm_charts_ci.charts import matrix, select


def chart(root, name, deps=(), kind="application", tests=(), extensions=False):
    path = root / "charts" / name
    (path / "tests").mkdir(parents=True)
    lines = [f"name: {name}", "version: 1.0.0", f"type: {kind}", "dependencies:"]
    lines += [f"  - name: {dep}\n    version: {version}" for dep, version in deps]
    (path / "Chart.yaml").write_text("\n".join(lines) + "\n")
    for test in tests:
        (path / "tests" / test).write_text("")
    if extensions:
        (path / "schema").mkdir()
        (path / "schema/extensions.json").write_text("{}")
    return path


def repo(tmp_path):
    chart(tmp_path, "common", kind="library")
    chart(
        tmp_path,
        "app",
        deps=[("common", "1.0.0")],
        tests=["a_test.yaml"],
        extensions=True,
    )
    chart(tmp_path, "legacy", deps=[("common", "0.1.0")])
    chart(tmp_path, "postgresql", tests=["test_x.py"])
    return tmp_path


def names(charts):
    return [c.name for c in charts]


def test_select_picks_changed_charts(tmp_path):
    root = repo(tmp_path)
    assert names(select(root, ["charts/legacy/values.yaml", "README.md"])) == ["legacy"]


def test_select_adds_charts_on_the_local_common_when_common_changes(tmp_path):
    root = repo(tmp_path)
    assert names(select(root, ["charts/common/templates/_x.tpl"])) == ["app", "common"]


def test_select_takes_every_chart_for_a_ci_change_or_no_base(tmp_path):
    root = repo(tmp_path)
    every = ["app", "common", "legacy", "postgresql"]
    assert names(select(root, ["ci/src/helm_charts_ci/render.py"])) == every
    assert names(select(root, [".github/workflows/charts-lint.yaml"])) == every
    assert names(select(root, None)) == every
    assert names(select(root, ["ci/tests/test_render.py"])) == []


def test_matrix_gives_each_check_only_the_charts_it_applies_to(tmp_path):
    root = repo(tmp_path)
    assert matrix(select(root, None)) == {
        "lint": ["app", "common", "legacy", "postgresql"],
        "test": ["app", "postgresql"],
        "schemas": ["app", "common", "postgresql"],
        "render": ["app", "legacy", "postgresql"],
    }


def test_lint_with_a_baseline_fails_only_on_new_failures(tmp_path, monkeypatch):
    from helm_charts_ci import charts, render

    root = repo(tmp_path)
    head = {"app": {"app (defaults)"}, "legacy": {"legacy (defaults)"}}
    base = {"legacy": {"legacy (defaults)"}}
    monkeypatch.setattr(
        charts,
        "lint_failures",
        lambda tree, name, show: (head if tree == root else base).get(name, set()),
    )
    monkeypatch.setattr(render, "checkout", lambda repo, ref, into: into)
    monkeypatch.setattr(render, "run", lambda *a, **k: None)
    picked = [root / "charts/app", root / "charts/legacy"]
    assert charts.lint(root, picked, baseline="HEAD^1") == 1
    head["app"] = set()
    assert charts.lint(root, picked, baseline="HEAD^1") == 0
    assert charts.lint(root, picked) == 1
