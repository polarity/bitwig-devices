#!/usr/bin/env python3
"""Validate the public README using Patchbay Launcher's catalog contract.

The optional local pre-push hook checks the commits being pushed, never the
working tree.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import shlex
import subprocess
import sys


DEFAULT_REPOSITORY = Path(__file__).resolve().parents[1]
# Devices.java parseReadme: linked name, type, description, trailing column.
README_ROW = re.compile(r"^\|\s*\[([^\]]+)\]\([^)]*\)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|.*$")
ARTIFACT = re.compile(r"Bitwig-[^/]+/(?:.*/)?([^/]+)\.(bwdevice|bwmodulator|bwmodule)$")
HOOK_MARKER = "# Polarity distribution catalog guard"


def git(repository: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repository), *args], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout


def catalog_findings(readme: str, paths: set[str]) -> list[str]:
    """Check every published build, including modules and modulators."""
    rows: dict[str, tuple[str, str]] = {}
    findings = []
    for line in readme.splitlines():
        match = README_ROW.fullmatch(line.strip())
        if match:
            name, kind, description = match.groups()
            if name in rows:
                findings.append(f"{name}: duplicate launcher metadata row")
            rows[name] = (kind.strip(), description.strip())
    names = {match.group(1) for path in paths if (match := ARTIFACT.fullmatch(path))}
    if not names:
        findings.append("no artifacts found in top-level Bitwig-* build folders")
    for name in sorted(names):
        if name not in rows:
            findings.append(f"{name}: missing launcher-readable README table row (name | type | description | panel)")
        elif not all(rows[name]):
            findings.append(f"{name}: launcher type and description must be non-empty")
        preview = f"previews/{name.lower().replace(' ', '-')}.png"
        if preview not in paths:
            findings.append(f"{name}: missing launcher preview {preview}")
    return findings


def check(repository: Path, revision: str | None = None) -> list[str]:
    if revision is None:
        paths = {path.relative_to(repository).as_posix()
                 for folder in ("Bitwig-*", "previews")
                 for root in repository.glob(folder) if root.is_dir()
                 for path in root.rglob("*") if path.is_file()}
        readme = (repository / "README.md").read_text(encoding="utf-8")
    else:
        # Resolve first: no ambiguous ref/path syntax or option injection.
        commit = git(repository, "rev-parse", "--verify", "--end-of-options",
                     revision + "^{commit}").decode().strip()
        paths = set(git(repository, "ls-tree", "-rz", "--name-only", commit)
                    .decode("utf-8").rstrip("\0").split("\0"))
        readme = git(repository, "show", f"{commit}:README.md").decode("utf-8")
    return catalog_findings(readme, paths)


def pushed_revisions(lines: list[str]) -> list[str]:
    revisions = set()
    for line in lines:
        fields = line.split()
        if len(fields) != 4 or not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", fields[1]):
            raise ValueError("invalid Git pre-push input")
        if set(fields[1]) != {"0"}:  # A deleted ref publishes no commit.
            revisions.add(fields[1])
    return sorted(revisions)


def install_hook(repository: Path) -> Path:
    custom = subprocess.run(["git", "-C", str(repository), "config", "--get", "core.hooksPath"],
                            capture_output=True, text=True)
    if custom.returncode not in (0, 1):
        raise ValueError("could not inspect core.hooksPath")
    if custom.stdout.strip():
        raise ValueError("core.hooksPath is configured; integrate the catalog command into that hook manually")
    hooks = Path(git(repository, "rev-parse", "--git-path", "hooks").decode().strip())
    if not hooks.is_absolute():
        hooks = repository / hooks
    hook = hooks / "pre-push"
    if hook.exists() and HOOK_MARKER not in hook.read_text(encoding="utf-8"):
        raise ValueError(f"existing hook was preserved: {hook}; integrate the catalog command manually")
    command = shlex.join([Path(sys.executable).as_posix(), Path(__file__).resolve().as_posix(),
                          "--repository", repository.as_posix(), "--pre-push"])
    hooks.mkdir(parents=True, exist_ok=True)
    hook.write_text(f"#!/bin/sh\n{HOOK_MARKER}\nexec {command}\n", encoding="utf-8", newline="\n")
    hook.chmod(hook.stat().st_mode | 0o111)
    return hook


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, default=DEFAULT_REPOSITORY)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--revision", help="validate a committed snapshot instead of local files")
    mode.add_argument("--pre-push", action="store_true", help="read Git's ref updates from stdin")
    mode.add_argument("--install-pre-push-hook", action="store_true", help="install a local guard; preserve unrelated hooks")
    args = parser.parse_args(argv)
    repository = args.repository.resolve()
    try:
        if args.install_pre_push_hook:
            print(f"Installed catalog guard: {install_hook(repository)}")
            return 0
        revisions = pushed_revisions(sys.stdin.readlines()) if args.pre_push else [args.revision]
        for revision in revisions:
            findings = check(repository, revision)
            label = revision or "working tree"
            for finding in findings:
                print(f"FAIL [{label}] {finding}", file=sys.stderr)
            if findings:
                return 1
        print("PASS: launcher catalog descriptions and preview paths")
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"FAIL: catalog validation could not complete: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
