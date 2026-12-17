"""Command line for preparing a project: inspect it, propose and validate ``agent.yaml``, stage the image build files.

  python -m agentpub inspect <project> [--json]     checklist of what blocks publishing; exit 1 if anything fails
  python -m agentpub init <project> [--write]       propose agent.yaml; --write saves it (never overwrites)
  python -m agentpub validate <project>             load agent.yaml and report errors
  python -m agentpub stage <project> <out_dir>      write checks.sh, init-workspace.sh and the skills folder for an image build

None of these commands runs project code or calls AWS.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from .inspect import inspect, propose_manifest
from .manifest import Manifest, ManifestError, load

MARK = {"ok": "ok  ", "warn": "WARN", "fail": "FAIL"}


def checks_script(m: Manifest) -> str:
    body = "\n".join(m.checks) if m.checks else 'echo "agent.yaml declares no checks"'
    return f"#!/bin/sh\n# Generated from agent.yaml: the project's own checks. Run from the project folder.\nset -e\n{body}\n"


def init_workspace_script(m: Manifest) -> str:
    """Per-session setup: the project is read-only, so link it into a workspace and copy only the writable folders."""
    writable = " ".join(m.writable)
    return f"""#!/usr/bin/env bash
# Generated from agent.yaml (writable: {writable or 'nothing'}). Usage: init-workspace.sh [workspace]
set -euo pipefail
PROJECT="${{PROJECT_DIR:-/opt/project}}"
WORK="${{1:-/mnt/workspace/project}}"
WRITABLE=" {writable} "
mkdir -p "$WORK"
for e in "$PROJECT"/* "$PROJECT"/.[!.]*; do
  [ -e "$e" ] || continue
  n="$(basename "$e")"
  case "$n" in outputs|.git) continue ;; esac
  [ -e "$WORK/$n" ] && continue
  case "$WRITABLE" in
    *" $n "*) cp -R "$e" "$WORK/$n" ;;
    *) ln -s "$e" "$WORK/$n" ;;
  esac
done
for n in $WRITABLE; do mkdir -p "$WORK/$n"; done
echo "workspace ready at $WORK"
"""


def cmd_inspect(args) -> int:
    report = inspect(args.project)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        for f in report.findings:
            print(f"{MARK[f.status]}  {f.id}: {f.message}")
            for w in f.where[:10]:
                print(f"        {w}")
            if len(f.where) > 10:
                print(f"        ... and {len(f.where) - 10} more")
        fails = sum(f.status == "fail" for f in report.findings)
        print(f"\n{'Not ready' if fails else 'Ready for agent.yaml'}: {fails} to fix, "
              f"{sum(f.status == 'warn' for f in report.findings)} to review")
    return 1 if report.failed else 0


def cmd_init(args) -> int:
    report = inspect(args.project)
    text = propose_manifest(report, model=args.model)
    target = report.root / "agent.yaml"
    if not args.write:
        print(text)
        return 0
    if target.exists():
        print(f"{target} already exists; not overwriting. Edit it, or remove it first.", file=sys.stderr)
        return 2
    target.write_text(text)
    print(f"wrote {target}")
    return 0


def cmd_validate(args) -> int:
    try:
        m = load(Path(args.project) / "agent.yaml")
    except FileNotFoundError:
        print("no agent.yaml in the project; run: python -m agentpub init <project> --write", file=sys.stderr)
        return 2
    except ManifestError as e:
        print(f"agent.yaml is not valid: {e}", file=sys.stderr)
        return 1
    missing = [p for p in (m.publish_script, *m.instructions) if p and not m.path(p).exists()]
    if missing:
        print("agent.yaml names files that do not exist: " + ", ".join(missing), file=sys.stderr)
        return 1
    print(f"agent.yaml is valid: {m.name}; profiles {', '.join(m.profiles)}; "
          f"writable {', '.join(m.writable) or 'nothing'}; checks {len(m.checks)}; "
          f"roles {', '.join(m.role_profiles) or 'not mapped (every signed-in user may use every profile)'}")
    return 0


def cmd_stage(args) -> int:
    m = load(Path(args.project) / "agent.yaml")
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "checks.sh").write_text(checks_script(m))
    (out / "init-workspace.sh").write_text(init_workspace_script(m))
    skills = out / "skills"
    if skills.exists():
        shutil.rmtree(skills)
    if m.skills_dir and m.path(m.skills_dir).is_dir():
        shutil.copytree(m.path(m.skills_dir), skills)
    else:
        skills.mkdir()
    (skills / ".keep").write_text("")
    print(f"staged build files in {out}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="agentpub", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("inspect"); i.add_argument("project"); i.add_argument("--json", action="store_true"); i.set_defaults(fn=cmd_inspect)
    n = sub.add_parser("init"); n.add_argument("project"); n.add_argument("--write", action="store_true")
    n.add_argument("--model", default="us.anthropic.claude-sonnet-5-5"); n.set_defaults(fn=cmd_init)
    v = sub.add_parser("validate"); v.add_argument("project"); v.set_defaults(fn=cmd_validate)
    s = sub.add_parser("stage"); s.add_argument("project"); s.add_argument("out_dir"); s.set_defaults(fn=cmd_stage)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
