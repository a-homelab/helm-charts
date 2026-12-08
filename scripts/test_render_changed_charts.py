"""Tests for render_changed_charts.py's comparison logic; Helm itself is not run."""

from render_changed_charts import (
    ChartSide,
    Render,
    compare,
    helm_error,
    images,
    normalize,
    values_sets,
)


def test_helm_error_keeps_the_final_execution_error():
    stderr = (
        "Error: template: a.yaml:1:4: executing ... error calling tpl: "
        "execution error at (x/all.yaml:1:3): recyclarr.config is empty\n"
        "Use --debug flag to render out invalid YAML\n"
    )
    assert (
        helm_error(stderr)
        == "Error: execution error at (x/all.yaml:1:3): recyclarr.config is empty"
    )


def test_normalize_orders_documents_by_identity():
    text = "kind: Service\nmetadata: {name: b}\n---\nkind: ConfigMap\nmetadata: {name: a}\n"
    assert normalize(text).index("ConfigMap") < normalize(text).index("Service")


def test_images_finds_container_images_only():
    manifests = "spec:\n  containers:\n  - image: app:1\n  image: {repository: x}\n"
    assert images(manifests) == {"app:1"}


def test_values_sets_lists_ci_and_examples(tmp_path):
    (tmp_path / "ci").mkdir()
    (tmp_path / "ci/a.yaml").write_text("{}")
    (tmp_path / "examples").mkdir()
    (tmp_path / "examples/b.yaml").write_text("{}")
    assert list(values_sets(tmp_path)) == ["default", "ci-a", "examples-b"]


def test_compare_reports_introduced_errors_and_image_changes(tmp_path):
    (tmp_path / "manifests").mkdir()
    base = ChartSide(
        True,
        "1.0.0",
        "1",
        {"default": Render("image: app:1\n"), "ci-x": Render("a: 1\n")},
    )
    head = ChartSide(
        True,
        "1.0.1",
        "2",
        {"default": Render("image: app:2\n"), "ci-x": Render(error="Error: boom")},
    )
    lines, introduced = compare("app", base, head, tmp_path)
    assert introduced
    assert "- Chart version: 1.0.0 -> 1.0.1" in lines
    assert "  - image added: `app:2`" in lines
    assert "- Error the change introduces (ci-x): Error: boom" in lines
    assert (tmp_path / "manifests/app--default.diff").exists()


def test_compare_does_not_blame_the_change_for_an_old_error(tmp_path):
    (tmp_path / "manifests").mkdir()
    side = ChartSide(
        True, "1.0.0", "1", {"default": Render(error="Error: needs values")}
    )
    _, introduced = compare("app", side, side, tmp_path)
    assert not introduced
