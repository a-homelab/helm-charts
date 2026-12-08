"""Select, lint, unit-test and schema-check this repository's charts.

`list-changed-charts` prints, as JSON, the charts each check covers, for the charts
component's per-chart matrix: every chart a change touches, plus every chart on
the local common library when common changes, or every chart when the change
touches CI itself or there is no base.

`lint-charts` runs `helm lint --strict` on each chart, once per values file in
its ci/ and examples/ directories, or with its defaults when it has none. With
--baseline REV it also lints the charts at REV and fails only on failures REV
doesn't have, as pull requests do.

`test-charts` runs `helm unittest --strict` on each chart with helm-unittest
suites (tests/*_test.yaml), then pytest on each chart with Python tests
(tests/test_*.py).

`check-schemas` checks that each generated values.schema.json is current
(common, common-tests, and every chart with schema/extensions.json). For
common it also checks that the vendored output schemas match their pinned
upstream sources, and for postgresql and kafka, and for common, whose vendored
schemas they use, that their examples validate against their pinned CRDs.

Each takes --chart NAME, repeatable, for the charts to check, or --base REV to
check the charts list-changed-charts would select; with neither, every chart.

Usage:
  list-changed-charts [--base HEAD^1]
  lint-charts --chart blender [--baseline HEAD^1]
  test-charts [--base HEAD^1]
  check-schemas --chart postgresql --cache DIR
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from helm_charts_ci import render

COMMON = "common"
# Charts whose values.schema.json common_schema generates without extensions.
SCHEMA_BASES = ("common", "common-tests")
# Example validators, per chart they validate; common's run them too, because
# they read the common library's vendored schemas.
EXAMPLE_VALIDATORS = {
    "postgresql": "validate-postgresql-examples",
    "kafka": "validate-kafka-examples",
}
# Files that change how every chart is checked: CI's code, tools and settings,
# and the workflows that run the charts checks.
CI_FILES = re.compile(
    r"^(ci/(?!tests/)|\.github/workflows/(charts-|ci-pr\.yaml$|ci-main\.yaml$|config/)"
    r"|pyproject\.toml$|uv\.lock$)"
)


def all_charts(repo: Path) -> list[Path]:
    return sorted(p.parent for p in (repo / "charts").glob("*/Chart.yaml"))


def on_local_common(repo: Path, chart: Path) -> bool:
    meta = yaml.safe_load((chart / "Chart.yaml").read_text()) or {}
    version = render.local_common_version(repo)
    return any(
        d.get("name") == COMMON and str(d.get("version")) == version
        for d in meta.get("dependencies") or []
    )


def changed_files(repo: Path, base: str) -> list[str]:
    done = render.run(["git", "diff", "--name-only", base, "HEAD"], cwd=repo)
    if done.returncode != 0:
        raise SystemExit(f"git diff failed: {done.stderr.strip()}")
    return done.stdout.splitlines()


def select(repo: Path, files: list[str] | None) -> list[Path]:
    """The charts a change touches, or every chart without a list of files."""
    charts = all_charts(repo)
    if files is None or any(CI_FILES.match(f) for f in files):
        return charts
    names = {
        Path(f).parts[1]
        for f in files
        if len(Path(f).parts) >= 3 and f.startswith("charts/")
    }
    picked = [c for c in charts if c.name in names]
    if COMMON in names:
        picked += [c for c in charts if c not in picked and on_local_common(repo, c)]
    return sorted(picked)


def is_library(chart: Path) -> bool:
    meta = yaml.safe_load((chart / "Chart.yaml").read_text()) or {}
    return meta.get("type") == "library"


def has_tests(chart: Path) -> bool:
    tests = chart / "tests"
    return any(tests.glob("*_test.yaml")) or any(tests.glob("test_*.py"))


def has_schema_checks(chart: Path) -> bool:
    return (
        chart.name in SCHEMA_BASES
        or chart.name in EXAMPLE_VALIDATORS
        or (chart / "schema/extensions.json").exists()
    )


def matrix(charts: list[Path]) -> dict[str, list[str]]:
    """The charts each check covers."""
    return {
        "lint": [c.name for c in charts],
        "test": [c.name for c in charts if has_tests(c)],
        "schemas": [c.name for c in charts if has_schema_checks(c)],
        "render": [c.name for c in charts if not is_library(c)],
    }


def values_files(chart: Path) -> list[Path | None]:
    """The values files a chart is linted with, as render.values_sets picks them."""
    return list(render.values_sets(chart).values())


def report(kind: str, total: int, failed: list[str]) -> int:
    print(f"{kind} {total} chart(s); {len(failed)} failed.")
    for name in failed:
        print(f"Failed: {name}")
    return 1 if failed else 0


def lint_failures(tree: Path, chart_name: str, show: bool) -> set[str]:
    """Labels of the values sets that fail `helm lint --strict` for a chart in tree."""
    chart = tree / "charts" / chart_name
    if not (chart / "Chart.yaml").exists():
        return set()
    error = render.prepare_dependencies(tree, chart)
    if error:
        if show:
            print(f"{chart_name}: {error}")
        return {f"{chart_name} (dependencies)"}
    failed = set()
    for values in values_files(chart):
        args = ["helm", "lint", "--strict", str(chart)]
        if values:
            args += ["-f", str(values)]
        done = render.run(args)
        if done.returncode != 0:
            label = f"{chart_name} ({values.name if values else 'defaults'})"
            failed.add(label)
            if show:
                print(f"::group::helm lint failed: {label}")
                print(done.stdout + done.stderr)
                print("::endgroup::")
    return failed


def lint(repo: Path, charts: list[Path], baseline: str | None = None) -> int:
    """Lint each chart; with a baseline, fail only on failures it doesn't have."""
    failed = set()
    for chart in charts:
        failed |= lint_failures(repo, chart.name, show=True)
    existing: set[str] = set()
    if baseline and failed:
        with tempfile.TemporaryDirectory(prefix="lint-baseline-") as scratch:
            tree = render.checkout(repo, baseline, Path(scratch) / "base")
            try:
                for chart in charts:
                    existing |= lint_failures(tree, chart.name, show=False)
            finally:
                render.run(
                    ["git", "worktree", "remove", "--force", str(tree)], cwd=repo
                )
    for label in sorted(failed & existing):
        print(f"Fails before and after the change too: {label}")
    return report("Linted", len(charts), sorted(failed - existing))


def test(repo: Path, charts: list[Path]) -> int:
    unittest = [c for c in charts if any((c / "tests").glob("*_test.yaml"))]
    pytest = [c for c in charts if any((c / "tests").glob("test_*.py"))]
    failed = []
    for chart in unittest:
        error = render.prepare_dependencies(repo, chart)
        if error:
            failed.append(f"{chart.name}: {error}")
    if unittest:
        done = subprocess.run(
            ["helm", "unittest", "--strict", *map(str, unittest)], check=False
        )
        if done.returncode != 0:
            failed.append("helm unittest")
    if pytest:
        done = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", *(str(c / "tests") for c in pytest)],
            check=False,
        )
        if done.returncode != 0:
            failed.append("pytest")
    if not unittest and not pytest:
        print("No chart with tests to run.")
    return report("Tested", len(set(unittest) | set(pytest)), failed)


def schemas(repo: Path, charts: list[Path], cache: Path) -> int:
    failed = []
    for chart in charts:
        extensions = chart / "schema/extensions.json"
        if chart.name not in SCHEMA_BASES and not extensions.exists():
            continue
        args = ["common-schema", str(chart), "--check"]
        if extensions.exists():
            args += ["--extensions", str(extensions)]
        if chart.name != COMMON and render.prepare_dependencies(repo, chart):
            failed.append(f"{chart.name}: dependencies")
            continue
        if subprocess.run(args, check=False).returncode != 0:
            failed.append(f"{chart.name}: values.schema.json is out of date")
    names = {c.name for c in charts}
    commands = []
    if COMMON in names:
        commands.append(
            ("vendored output schemas", ["update-common-schemas", "--check"], "common")
        )
    for chart, command in EXAMPLE_VALIDATORS.items():
        if chart in names or COMMON in names:
            commands.append((f"{chart} examples", [command], chart))
    for label, command, folder in commands:
        done = subprocess.run([*command, "--cache", str(cache / folder)], check=False)
        if done.returncode != 0:
            failed.append(label)
    return report("Schema-checked", len(charts), failed)


def parse(
    description: str, cache: bool = False, baseline: bool = False
) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=description, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--repo", type=Path, default=render.ROOT, help="checkout (default: this one)"
    )
    which = parser.add_mutually_exclusive_group()
    which.add_argument(
        "--chart", action="append", help="a chart to check, by name; repeatable"
    )
    which.add_argument(
        "--base", help="check the charts a change since this revision touches"
    )
    if baseline:
        parser.add_argument(
            "--baseline",
            help="fail only on lint failures this revision doesn't have",
        )
    if cache:
        parser.add_argument(
            "--cache",
            type=Path,
            required=True,
            help="directory for pinned upstream downloads",
        )
    return parser.parse_args()


def selected(args: argparse.Namespace) -> tuple[Path, list[Path]]:
    repo = args.repo.resolve()
    if args.chart:
        charts = {c.name: c for c in all_charts(repo)}
        unknown = sorted(set(args.chart) - set(charts))
        if unknown:
            raise SystemExit(f"No chart named {', '.join(unknown)} under charts/")
        return repo, [charts[name] for name in sorted(set(args.chart))]
    files = changed_files(repo, args.base) if args.base else None
    return repo, select(repo, files)


def list_main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--repo", type=Path, default=render.ROOT, help="checkout (default: this one)"
    )
    parser.add_argument(
        "--base", help="select the charts a change since this revision touches"
    )
    args = parser.parse_args()
    repo = args.repo.resolve()
    files = changed_files(repo, args.base) if args.base else None
    print(json.dumps(matrix(select(repo, files)), separators=(",", ":")))
    return 0


def lint_main() -> int:
    args = parse(__doc__, baseline=True)
    return lint(*selected(args), baseline=args.baseline)


def test_main() -> int:
    return test(*selected(parse(__doc__)))


def schemas_main() -> int:
    args = parse(__doc__, cache=True)
    repo, charts = selected(args)
    return schemas(repo, charts, args.cache)
