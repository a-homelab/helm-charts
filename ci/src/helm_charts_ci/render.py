"""Render charts before and after a change, and check what they render.

Each chart is rendered at both sides of the change with each values file in its
ci/ and examples/ directories, or with its defaults when it has none (each a
"values set").
Every render that succeeds is checked:

- kubeconform, strict, against the Kubernetes schemas for ci/config.yaml's
  kubeVersion. Custom resources have no schema here; the PostgreSQL and Kafka
  example validators check those against their pinned upstream CRDs.
- pluto: APIs removed by kubeVersion are errors; APIs the next minor removes
  or deprecates are notes.
- kube-linter, with ci/kube-linter.yaml.

A finding the change introduces fails the run with --fail-on-error; one that
was there before fails it only with --fail-on-existing, which pushes to main
use. A render that fails after the change but not before is always an error.

Output, for the Renovate review and the job summary:

  <out>/index.md                              per chart and values set
  <out>/manifests/<chart>--<values>.diff      the rendered difference

A chart that depends on `common` at the version in charts/common/Chart.yaml
gets that local chart packaged into its charts/ directory, so it renders with no
registry login. Any other dependency comes from `helm dependency build`, which
needs `helm registry login registry.benfu.me` for the private charts.

Usage:
  render-charts --base HEAD^1 --head HEAD --out DIR --fail-on-error
  render-charts --base HEAD^1 --head HEAD --out DIR --all --fail-on-existing
  render-charts --base HEAD^1 --head HEAD --out DIR --chart blender --fail-on-error
  render-charts --base HEAD --out DIR --fail-on-error    # head: working tree
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
CI_ROOT = ROOT / "ci"
VALUES_DIRS = ("ci", "examples")


@dataclass
class Render:
    manifests: str = ""
    error: str = ""
    findings: set[str] = field(default_factory=set)
    notes: set[str] = field(default_factory=set)


@dataclass
class ChartSide:
    exists: bool = False
    version: str = ""
    app_version: str = ""
    renders: dict[str, Render] = field(default_factory=dict)


@dataclass
class Outcome:
    lines: list[str]
    introduced: int = 0
    existing: int = 0


def run(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=False)


def chart_names(tree: Path) -> set[str]:
    return {p.parent.name for p in (tree / "charts").glob("*/Chart.yaml")}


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
    """Each ci/ and examples/ values file, or the defaults when there are none.

    A chart that ships such files usually requires values its defaults lack,
    so rendering it bare would only report that.
    """
    sets: dict[str, Path | None] = {}
    for sub in VALUES_DIRS:
        for path in sorted((chart_dir / sub).glob("*.yaml")):
            sets[f"{sub}-{path.stem}"] = path
    return sets or {"default": None}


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
    # `helm dependency build` resolves an HTTP repository only by a name added
    # with `helm repo add`; OCI and file:// dependencies need none.
    for dep in deps:
        url = str(dep.get("repository") or "")
        if url.startswith(("http://", "https://")):
            name = "ci-" + hashlib.sha256(url.encode()).hexdigest()[:12]
            run(["helm", "repo", "add", "--force-update", name, url])
    done = run(["helm", "dependency", "build", str(chart_dir), "--skip-refresh"])
    if done.returncode != 0:
        done = run(["helm", "dependency", "build", str(chart_dir)])
    return (
        ""
        if done.returncode == 0
        else f"helm dependency build: {helm_error(done.stderr)}"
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


class Checks:
    """kubeconform, pluto and kube-linter on one render; a missing tool is skipped."""

    def __init__(self, kube_version: str, scratch: Path):
        self.kube_version = kube_version
        self.scratch = scratch

    def check(self, label: str, manifests: str) -> tuple[set[str], set[str]]:
        path = self.scratch / f"{label}.yaml"
        path.write_text(manifests)
        findings = self.schema(path) | self.lint(path)
        removed, notes = self.apis(path)
        return findings | removed, notes

    def schema(self, path: Path) -> set[str]:
        if not shutil.which("kubeconform"):
            return set()
        done = run(
            [
                "kubeconform",
                "-strict",
                "-output",
                "json",
                "-kubernetes-version",
                self.kube_version.lstrip("v"),
                "-schema-location",
                "default",
                "-ignore-missing-schemas",
                str(path),
            ]
        )
        try:
            resources = json.loads(done.stdout or "{}").get("resources") or []
        except json.JSONDecodeError:
            return {f"kubeconform: {done.stderr.strip() or done.stdout.strip()}"}
        return {
            f"schema: {r.get('kind')}/{r.get('name')}: {r.get('msg')}"
            for r in resources
            if r.get("status") in ("statusInvalid", "statusError")
        }

    def pluto(self, path: Path, target: str) -> list[dict]:
        if not shutil.which("pluto"):
            return []
        done = run(["pluto", "detect", str(path), "-o", "json", "-t", f"k8s={target}"])
        try:
            return json.loads(done.stdout).get("items") or []
        except json.JSONDecodeError:
            # pluto prints plain text when it finds nothing.
            return []

    def apis(self, path: Path) -> tuple[set[str], set[str]]:
        major, minor = self.kube_version.lstrip("v").split(".")[:2]
        upcoming = f"v{major}.{int(minor) + 1}.0"

        def describe(item: dict, what: str) -> str:
            api = item.get("api") or {}
            replacement = api.get("replacement-api") or "no replacement"
            return (
                f"pluto: {api.get('kind')}/{item.get('name')} uses {api.get('version')}, "
                f"{what}; replace it with {replacement}"
            )

        removed = {
            describe(i, f"removed in {(i.get('api') or {}).get('removed-in')}")
            for i in self.pluto(path, self.kube_version)
            if i.get("removed")
        }
        notes = {
            describe(i, f"deprecated or removed by Kubernetes {upcoming}")
            for i in self.pluto(path, upcoming)
            if i.get("deprecated") or i.get("removed")
        }
        return removed, notes - removed

    def lint(self, path: Path) -> set[str]:
        if not shutil.which("kube-linter"):
            return set()
        done = run(
            [
                "kube-linter",
                "lint",
                "--config",
                str(CI_ROOT / "kube-linter.yaml"),
                "--format",
                "json",
                str(path),
            ]
        )
        try:
            reports = json.loads(done.stdout).get("Reports") or []
        except json.JSONDecodeError:
            return {f"kube-linter: {done.stderr.strip() or done.stdout.strip()}"}
        findings = set()
        for r in reports:
            obj = (r.get("Object") or {}).get("K8sObject") or {}
            kind = (obj.get("GroupVersionKind") or {}).get("Kind")
            where = f"{obj.get('Namespace') or '-'}/{obj.get('Name')}"
            message = (r.get("Diagnostic") or {}).get("Message")
            findings.add(f"kube-linter {r.get('Check')}: {kind} {where}: {message}")
        return findings


def render_chart(tree: Path, name: str, checks: Checks | None) -> ChartSide:
    chart_dir = tree / "charts" / name
    side = ChartSide()
    if not (chart_dir / "Chart.yaml").exists():
        return side
    meta = yaml.safe_load((chart_dir / "Chart.yaml").read_text()) or {}
    side.exists = True
    side.version = str(meta.get("version", ""))
    side.app_version = str(meta.get("appVersion", ""))
    if meta.get("type") == "library":
        return side
    error = prepare_dependencies(tree, chart_dir)
    for label, values in values_sets(chart_dir).items():
        if error:
            side.renders[label] = Render(error=error)
            continue
        args = ["helm", "template", name, str(chart_dir), "--namespace", "default"]
        if values:
            args += ["-f", str(values)]
        done = run(args)
        if done.returncode != 0:
            side.renders[label] = Render(error=helm_error(done.stderr))
            continue
        render = Render(manifests=normalize(done.stdout))
        if checks:
            render.findings, render.notes = checks.check(
                f"{name}--{label}", render.manifests
            )
        side.renders[label] = render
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


def compare(name: str, base: ChartSide, head: ChartSide, out: Path) -> Outcome:
    """Index lines for one chart, with counts of introduced and existing errors."""
    outcome = Outcome([f"### {name}", ""])
    lines = outcome.lines
    if not head.exists:
        lines += ["- Removed by this change.", ""]
        return outcome
    if not base.exists:
        lines.append("- Added by this change.")
    if base.version != head.version:
        lines.append(f"- Chart version: {base.version or '-'} -> {head.version}")
    if base.app_version != head.app_version:
        lines.append(
            f"- appVersion: {base.app_version or '-'} -> {head.app_version or '-'}"
        )
    if not head.renders:
        lines += [
            "- Library chart: rendered through its dependents, not on its own.",
            "",
        ]
        return outcome
    for label, after in head.renders.items():
        before = base.renders.get(label, Render(error="not present before"))
        if after.error and before.error:
            lines.append(
                f"- Error before and after the change ({label}): {after.error}"
            )
            outcome.existing += 1
            continue
        if after.error:
            lines.append(f"- Error the change introduces ({label}): {after.error}")
            outcome.introduced += 1
            continue
        if before.error:
            lines.append(f"- Error the change fixes ({label}): {before.error}")
        old = set() if before.error else before.findings
        for finding in sorted(after.findings - old):
            lines.append(f"- Error the change introduces ({label}): {finding}")
            outcome.introduced += 1
        for finding in sorted(after.findings & old):
            lines.append(f"- Error before and after the change ({label}): {finding}")
            outcome.existing += 1
        for finding in sorted(old - after.findings):
            lines.append(f"- Error the change fixes ({label}): {finding}")
        for note in sorted(after.notes):
            lines.append(f"- Note ({label}): {note}")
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
        old_images, new_images = images(before.manifests), images(after.manifests)
        for image in sorted(old_images - new_images):
            lines.append(f"  - image removed: `{image}`")
        for image in sorted(new_images - old_images):
            lines.append(f"  - image added: `{image}`")
    lines.append("")
    return outcome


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
        "--all", action="store_true", help="render every chart, not only changed ones"
    )
    parser.add_argument(
        "--chart",
        action="append",
        help="render this chart, by name, instead of the changed ones; repeatable",
    )
    parser.add_argument(
        "--fail-on-error",
        action="store_true",
        help="exit 1 on an error the change introduces",
    )
    parser.add_argument(
        "--fail-on-existing",
        action="store_true",
        help="exit 1 on any error, including ones from before the change",
    )
    parser.add_argument(
        "--no-checks",
        action="store_true",
        help="render and diff only, without kubeconform, pluto or kube-linter",
    )
    args = parser.parse_args()

    for tool in ("git", "helm"):
        if not shutil.which(tool):
            raise SystemExit(f"{tool} is not on PATH")
    repo = args.repo.resolve()
    config = yaml.safe_load((CI_ROOT / "config.yaml").read_text())
    out = args.out
    (out / "manifests").mkdir(parents=True, exist_ok=True)
    index = ["# Rendered chart changes", ""]

    introduced = existing = 0
    with tempfile.TemporaryDirectory(prefix="render-charts-") as scratch:
        base_tree = checkout(repo, args.base, Path(scratch) / "base")
        head_tree = (
            checkout(repo, args.head, Path(scratch) / "head") if args.head else repo
        )
        try:
            if args.chart:
                names = sorted(set(args.chart))
            elif args.all:
                names = sorted(chart_names(base_tree) | chart_names(head_tree))
            else:
                names = changed_charts(repo, args.base, args.head)
            if not names:
                index.append("No chart under charts/ changed.")
            for name in names:
                checks = None
                if not args.no_checks:
                    work = Path(scratch) / "checks" / name
                    work.mkdir(parents=True)
                    checks = Checks(config["kubeVersion"], work)
                outcome = compare(
                    name,
                    render_chart(base_tree, name, checks),
                    render_chart(head_tree, name, checks),
                    out,
                )
                index += outcome.lines
                introduced += outcome.introduced
                existing += outcome.existing
        finally:
            run(["git", "worktree", "remove", "--force", str(base_tree)], cwd=repo)
            if args.head:
                run(["git", "worktree", "remove", "--force", str(head_tree)], cwd=repo)
    (out / "index.md").write_text("\n".join(index) + "\n")
    print(f"{introduced} error(s) the change introduces, {existing} from before it.")
    if introduced and (args.fail_on_error or args.fail_on_existing):
        return 1
    if existing and args.fail_on_existing:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
