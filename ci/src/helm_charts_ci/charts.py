"""Lint, unit-test and schema-check this repository's charts.

`lint-charts` runs `helm lint --strict` on each chart, once per values file in
its ci/ and examples/ directories, or with its defaults when it has none.

`test-charts` runs `helm unittest --strict` on each chart with helm-unittest
suites (tests/*_test.yaml), then pytest on each chart with Python tests
(tests/test_*.py).

`check-schemas` checks that each generated values.schema.json is current
(common, common-tests, and every chart with schema/extensions.json), that the
common library's vendored output schemas match their pinned upstream sources,
and that the PostgreSQL and Kafka examples validate against their pinned CRDs.

With --base, only the charts with a file that changed since that revision are
checked, plus every chart built on the local common library when common
changes. Pushes to main check everything.

Usage:
  lint-charts [--base HEAD^1]
  test-charts [--base HEAD^1]
  check-schemas [--base HEAD^1] --cache DIR
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import yaml

from helm_charts_ci import render

COMMON = "common"
# Charts whose values.schema.json common_schema generates without extensions.
SCHEMA_BASES = ("common", "common-tests")


def all_charts(repo: Path) -> list[Path]:
    return sorted(p.parent for p in (repo / "charts").glob("*/Chart.yaml"))


def on_local_common(repo: Path, chart: Path) -> bool:
    meta = yaml.safe_load((chart / "Chart.yaml").read_text()) or {}
    version = render.local_common_version(repo)
    return any(
        d.get("name") == COMMON and str(d.get("version")) == version
        for d in meta.get("dependencies") or []
    )


def changed(repo: Path, charts: list[Path], base: str | None) -> list[Path]:
    """The charts a change touches, or every chart without a base."""
    if not base:
        return charts
    names = set(render.changed_charts(repo, base, "HEAD"))
    picked = [c for c in charts if c.name in names]
    if COMMON in names:
        picked += [c for c in charts if c not in picked and on_local_common(repo, c)]
    return sorted(picked)


def values_files(chart: Path) -> list[Path | None]:
    """The values files a chart is linted with, as render.values_sets picks them."""
    return list(render.values_sets(chart).values())


def report(kind: str, total: int, failed: list[str]) -> int:
    print(f"{kind} {total} chart(s); {len(failed)} failed.")
    for name in failed:
        print(f"Failed: {name}")
    return 1 if failed else 0


def lint(repo: Path, charts: list[Path]) -> int:
    failed = []
    for chart in charts:
        error = render.prepare_dependencies(repo, chart)
        if error:
            failed.append(f"{chart.name}: {error}")
            continue
        for values in values_files(chart):
            args = ["helm", "lint", "--strict", str(chart)]
            if values:
                args += ["-f", str(values)]
            done = render.run(args)
            if done.returncode != 0:
                label = f"{chart.name} ({values.name if values else 'defaults'})"
                failed.append(label)
                print(f"::group::helm lint failed: {label}")
                print(done.stdout + done.stderr)
                print("::endgroup::")
    return report("Linted", len(charts), failed)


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
        print("No chart with tests changed.")
    return report("Tested", len(set(unittest) | set(pytest)), failed)


def schemas(repo: Path, charts: list[Path], base: str | None, cache: Path) -> int:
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
    if not base or COMMON in names:
        commands.append(
            ("vendored output schemas", ["update-common-schemas", "--check"], "common")
        )
    for chart, command in (
        ("postgresql", "validate-postgresql-examples"),
        ("kafka", "validate-kafka-examples"),
    ):
        if not base or chart in names or COMMON in names:
            commands.append((f"{chart} examples", [command], chart))
    for label, command, folder in commands:
        done = subprocess.run([*command, "--cache", str(cache / folder)], check=False)
        if done.returncode != 0:
            failed.append(label)
    return report("Schema-checked", len(charts), failed)


def parse(description: str, cache: bool = False) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=description, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--repo", type=Path, default=render.ROOT, help="checkout (default: this one)"
    )
    parser.add_argument("--base", help="check only charts changed since this revision")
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
    return repo, changed(repo, all_charts(repo), args.base)


def lint_main() -> int:
    return lint(*selected(parse(__doc__)))


def test_main() -> int:
    return test(*selected(parse(__doc__)))


def schemas_main() -> int:
    args = parse(__doc__, cache=True)
    repo, charts = selected(args)
    return schemas(repo, charts, args.base, args.cache)
