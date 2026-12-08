"""Render the charts a change touches, before and after, for review.

For every chart under charts/ that the change between --base and the head
touches, render it at both sides with its default values and with each values
file in its ci/ and examples/ directories, then write:

  <out>/index.md                 what changed, per chart and values set
  <out>/manifests/<chart>--<values>.diff
                                 unified diff of the rendered manifests

The Renovate review reads this as its rendered diff, and autofix's verify step
runs it with --fail-on-new-error against the patched working tree.

A chart that depends on `common` at the version in charts/common/Chart.yaml
gets that local chart packaged into its charts/ directory, so rendering needs
no registry login. Any other dependency comes from `helm dependency build`,
which needs `helm registry login registry.benfu.me` for the private charts.
"""

from __future__ import annotations

import argparse
import difflib
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
VALUES_DIRS = ("ci", "examples")


@dataclass
class Render:
    manifests: str = ""
    error: str = ""


@dataclass
class ChartSide:
    exists: bool = False
    version: str = ""
    app_version: str = ""
    renders: dict[str, Render] = field(default_factory=dict)


def run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)


def changed_charts(repo: Path, base: str, head: str | None) -> list[str]:
    """Chart directories under charts/ that the change touches."""
    args = ["git", "diff", "--name-only", base]
    if head:
        args.append(head)
    done = run(args, cwd=repo)
    if done.returncode != 0:
        raise SystemExit(f"git diff failed: {done.stderr.strip()}")
    names = set()
    for line in done.stdout.splitlines():
        parts = Path(line).parts
        if len(parts) >= 3 and parts[0] == "charts":
            names.add(parts[1])
    return sorted(names)


def values_sets(chart_dir: Path) -> dict[str, Path | None]:
    """Default values first, then each ci/ and examples/ values file."""
    sets: dict[str, Path | None] = {"default": None}
    for sub in VALUES_DIRS:
        for path in sorted((chart_dir / sub).glob("*.yaml")):
            sets[f"{sub}-{path.stem}"] = path
    return sets


def local_common_version(tree: Path) -> str:
    chart = tree / "charts/common/Chart.yaml"
    if not chart.exists():
        return ""
    return str((yaml.safe_load(chart.read_text()) or {}).get("version", ""))


def prepare_dependencies(tree: Path, chart_dir: Path) -> str:
    """Make the chart's dependencies available; returns an error, or ""."""
    meta = yaml.safe_load((chart_dir / "Chart.yaml").read_text()) or {}
    deps = meta.get("dependencies") or []
    if not deps:
        return ""
    common = local_common_version(tree)
    if all(d.get("name") == "common" and str(d.get("version")) == common for d in deps):
        (chart_dir / "charts").mkdir(exist_ok=True)
        done = run(
            [
                "helm",
                "package",
                str(tree / "charts/common"),
                "--destination",
                str(chart_dir / "charts"),
            ]
        )
        return (
            ""
            if done.returncode == 0
            else f"helm package common: {done.stderr.strip()}"
        )
    done = run(["helm", "dependency", "build", str(chart_dir), "--skip-refresh"])
    if done.returncode != 0:
        done = run(["helm", "dependency", "build", str(chart_dir)])
    return (
        "" if done.returncode == 0 else f"helm dependency build: {done.stderr.strip()}"
    )


def helm_error(stderr: str) -> str:
    """Helm's own error line, without the chain of includes that led to it.

    Helm prints hints such as "Use --debug" after the error, and a failure
    deep in the common library names every template on the way.
    """
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    line = next(
        (line for line in lines if line.startswith("Error:")),
        lines[-1] if lines else "",
    )
    marker = "execution error at "
    if marker in line:
        line = "Error: " + marker + line.rsplit(marker, 1)[1]
    return line or "helm template failed"


def normalize(text: str) -> str:
    """Rendered documents in a stable order, so a diff shows content changes only."""
    docs = [d for d in yaml.safe_load_all(text) if isinstance(d, dict)]

    def ident(doc: dict) -> tuple:
        meta = doc.get("metadata") or {}
        return (
            str(doc.get("apiVersion", "")),
            str(doc.get("kind", "")),
            str(meta.get("namespace", "")),
            str(meta.get("name", "")),
        )

    docs.sort(key=ident)
    return "".join("---\n" + yaml.safe_dump(d, sort_keys=True) for d in docs)


def render_chart(tree: Path, name: str) -> ChartSide:
    chart_dir = tree / "charts" / name
    side = ChartSide()
    if not (chart_dir / "Chart.yaml").exists():
        return side
    meta = yaml.safe_load((chart_dir / "Chart.yaml").read_text()) or {}
    side.exists = True
    side.version = str(meta.get("version", ""))
    side.app_version = str(meta.get("appVersion", ""))
    sets = values_sets(chart_dir)
    if meta.get("type") == "library":
        return side
    error = prepare_dependencies(tree, chart_dir)
    for label, values in sets.items():
        if error:
            side.renders[label] = Render(error=error)
            continue
        args = ["helm", "template", name, str(chart_dir), "--namespace", "default"]
        if values:
            args += ["-f", str(values)]
        done = run(args)
        if done.returncode != 0:
            side.renders[label] = Render(error=helm_error(done.stderr))
        else:
            side.renders[label] = Render(manifests=normalize(done.stdout))
    return side


def images(manifests: str) -> set[str]:
    found = set()

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "image" and isinstance(value, str):
                    found.add(value)
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    for doc in yaml.safe_load_all(manifests):
        walk(doc)
    return found


def compare(
    name: str, base: ChartSide, head: ChartSide, out: Path
) -> tuple[list[str], bool]:
    """Index lines for one chart, and whether the change introduces an error."""
    lines = [f"### {name}", ""]
    if not head.exists:
        return lines + ["- Removed by this change.", ""], False
    if not base.exists:
        lines.append("- Added by this change.")
    if base.version != head.version:
        lines.append(f"- Chart version: {base.version or '-'} -> {head.version}")
    if base.app_version != head.app_version:
        lines.append(
            f"- appVersion: {base.app_version or '-'} -> {head.app_version or '-'}"
        )
    if not head.renders:
        return lines + [
            "- Library chart: rendered through its dependents, not on its own.",
            "",
        ], False
    introduced = False
    for label, after in head.renders.items():
        before = base.renders.get(label, Render(error="not present before"))
        if after.error and before.error:
            lines.append(
                f"- Error before and after the change ({label}): {after.error}"
            )
            continue
        if after.error:
            introduced = True
            lines.append(f"- Error the change introduces ({label}): {after.error}")
            continue
        if before.error:
            lines.append(f"- Error the change fixes ({label}): {before.error}")
        diff = "".join(
            difflib.unified_diff(
                before.manifests.splitlines(keepends=True),
                after.manifests.splitlines(keepends=True),
                f"base/{name}/{label}",
                f"head/{name}/{label}",
            )
        )
        if not diff:
            lines.append(f"- {label}: rendered output unchanged")
            continue
        path = out / "manifests" / f"{name}--{label}.diff"
        path.write_text(diff)
        lines.append(f"- {label}: rendered output changed, see `manifests/{path.name}`")
        old, new = images(before.manifests), images(after.manifests)
        for image in sorted(old - new):
            lines.append(f"  - image removed: `{image}`")
        for image in sorted(new - old):
            lines.append(f"  - image added: `{image}`")
    return lines + [""], introduced


def checkout(repo: Path, ref: str, into: Path) -> Path:
    done = run(["git", "worktree", "add", "--detach", str(into), ref], cwd=repo)
    if done.returncode != 0:
        raise SystemExit(f"git worktree add {ref} failed: {done.stderr.strip()}")
    return into


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--repo", type=Path, default=ROOT, help="repository to read (default: this one)"
    )
    parser.add_argument("--base", required=True, help="the commit before the change")
    parser.add_argument(
        "--head", help="the commit after the change; omit to use the working tree"
    )
    parser.add_argument(
        "--out", type=Path, required=True, help="directory for index.md and diffs"
    )
    parser.add_argument(
        "--fail-on-new-error",
        action="store_true",
        help="exit 1 when a render fails after the change but not before",
    )
    args = parser.parse_args()

    for tool in ("git", "helm"):
        if not shutil.which(tool):
            raise SystemExit(f"{tool} is not on PATH")
    repo = args.repo.resolve()
    names = changed_charts(repo, args.base, args.head)
    out = args.out
    (out / "manifests").mkdir(parents=True, exist_ok=True)
    index = ["# Rendered chart changes", ""]
    if not names:
        (out / "index.md").write_text(
            "\n".join(index + ["No chart under charts/ changed.", ""])
        )
        return 0

    introduced = False
    with tempfile.TemporaryDirectory(prefix="render-charts-") as scratch:
        base_tree = checkout(repo, args.base, Path(scratch) / "base")
        head_tree = (
            checkout(repo, args.head, Path(scratch) / "head") if args.head else repo
        )
        try:
            for name in names:
                lines, new_error = compare(
                    name,
                    render_chart(base_tree, name),
                    render_chart(head_tree, name),
                    out,
                )
                index += lines
                introduced = introduced or new_error
        finally:
            run(["git", "worktree", "remove", "--force", str(base_tree)], cwd=repo)
            if args.head:
                run(["git", "worktree", "remove", "--force", str(head_tree)], cwd=repo)
    (out / "index.md").write_text("\n".join(index))
    print("\n".join(index))
    if introduced and args.fail_on_new_error:
        print("A render fails after the change that passed before.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
