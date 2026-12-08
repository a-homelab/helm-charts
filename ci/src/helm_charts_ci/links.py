"""Check the links between this repository's Markdown files with lychee, offline.

Open Knowledge Format bundles, the directories whose index.md declares
`okf_version` (docs/), write links from the bundle's root, such as
`/templates/helpers.md`; every other file links relative to itself or from the
repository root. So each file is checked with lychee's
--root-dir set to its bundle, or to the repository. External links are left
out: sites change and fail at random, which doesn't belong in a merge check.

With --base, only the Markdown files that changed since that revision are
checked.

Usage:
  check-links
  check-links --base HEAD^1
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

OKF = re.compile(r"\A---\n(?:.*\n)*?okf_version:", re.MULTILINE)


def git(repo: Path, *args: str) -> list[str]:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    )
    return done.stdout.splitlines()


def markdown_files(repo: Path, base: str | None) -> list[str]:
    if base:
        files = git(repo, "diff", "--name-only", "--diff-filter=d", base, "HEAD")
    else:
        files = git(repo, "ls-files")
    return sorted(f for f in files if f.endswith(".md"))


def bundle_root(repo: Path, path: str) -> Path:
    """The nearest directory above the file whose index.md is an OKF bundle, or the repository."""
    directory = (repo / path).parent
    while directory != repo and repo in directory.parents:
        index = directory / "index.md"
        if index.exists() and OKF.match(index.read_text()):
            return directory
        directory = directory.parent
    return repo


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--repo", type=Path, default=Path("."), help="checkout (default: .)"
    )
    parser.add_argument("--base", help="check only files changed since this revision")
    args = parser.parse_args()

    repo = args.repo.resolve()
    groups: dict[Path, list[str]] = {}
    for f in markdown_files(repo, args.base):
        groups.setdefault(bundle_root(repo, f), []).append(f)
    failed = False
    for root, files in sorted(groups.items()):
        done = subprocess.run(
            ["lychee", "--offline", "--no-progress", "--root-dir", str(root), *files],
            cwd=repo,
            check=False,
        )
        failed = failed or done.returncode != 0
    if not groups:
        print("No Markdown file to check.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
