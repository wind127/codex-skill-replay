"""Read-only, local Git preflight. No file contents or path names in the report."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


RISK = re.compile(
    rb"(?:^|/)(?:\.env(?:\..*)?|\.npmrc|\.pypirc|\.netrc|id_(?:rsa|ed25519|ecdsa)|"
    rb".*\.(?:pem|key|pfx|p12|kdbx)|.*(?:credentials?|secrets?|private[-_]?key|token|cookies?|password).*)$",
    re.I,
)
NODE = ("build", "test", "test:unit", "test:e2e", "lint", "typecheck", "type-check", "check", "verify")


def status_summary(raw):
    """Parse NUL-terminated Git porcelain v2 including renamed paths and conflicts."""
    out = dict(staged=0, unstaged=0, untracked=0, conflicts=0, risk_names=0,
               upstream="none", ahead=None, behind=None)
    items = iter(raw.split(b"\0"))
    for entry in items:
        if not entry:
            continue
        if entry.startswith(b"# branch.upstream "):
            out["upstream"] = "unknown"
        elif entry.startswith(b"# branch.ab "):
            ahead, behind = entry.split()[-2:]
            out.update(upstream="local", ahead=int(ahead), behind=-int(behind))
        elif entry[:1] in (b"#", b"!"):
            continue
        else:
            kind = entry[:1]
            if kind == b"?":
                out["untracked"] += 1
                name = entry[2:]
            elif kind == b"u":
                out["conflicts"] += 1
                name = entry.split(b" ", 10)[10]
            elif kind in (b"1", b"2"):
                x, y = entry[2:4]
                out["staged"] += x != ord(".")
                out["unstaged"] += y != ord(".")
                fields = 9 if kind == b"2" else 8
                name = entry.split(b" ", fields)[fields]
                if kind == b"2":
                    old = next(items)
                    out["risk_names"] += bool(RISK.search(old))
            else:
                raise ValueError("unrecognized status")
            out["risk_names"] += bool(RISK.search(name))
    return out


def git_status(root, warnings):
    if not (root / ".git").exists():
        raise ValueError("not a repository root")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="",
               GIT_NO_LAZY_FETCH="1", GIT_PAGER="cat")
    cmd = ["git", "--no-pager", "-C", str(root), "-c", "core.fsmonitor=false",
           "-c", "core.hooksPath=" + os.devnull, "-c", "core.untrackedCache=false"]

    def run(*args):
        return subprocess.run([*cmd, *args], env=env, stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=45)

    # Never launch a configured clean/process filter just to inspect the worktree.
    filters = run("config", "--null", "--name-only", "--get-regexp",
                  r"^filter\..*\.(clean|process|smudge)$")
    if filters.returncode not in (0, 1):
        raise ValueError("config")
    for key in set(filters.stdout.split(b"\0")) - {b""}:
        if not re.fullmatch(rb"filter\.[a-zA-Z0-9._-]+\.(clean|process|smudge)", key):
            raise ValueError("filter")
        driver = key.decode("ascii").rsplit(".", 1)[0]
        cmd.extend(["-c", key.decode("ascii") + "=", "-c", driver + ".required=false"])
    if filters.stdout:
        warnings.append("filters_disabled")
    result = run("status", "--porcelain=v2", "-z", "--branch", "--untracked-files=all",
                 "--ignore-submodules=dirty")
    result.check_returncode()
    return status_summary(result.stdout)


def discover(root, warnings):
    """Inspect root manifests only. All emitted labels are constants."""
    def text(name):
        path = root / name
        try:
            if path.is_symlink():
                warnings.append("manifest_link_skipped")
                return ""
            if not path.is_file():
                return ""
            with path.open("rb") as stream:
                raw = stream.read(1048577)
            if len(raw) > 1048576:
                raise ValueError()
            return raw.decode("utf-8-sig")
        except (OSError, ValueError):
            warnings.append("manifest_unreadable")
            return ""

    node, py, tool = [], [], None
    manifest = text("package.json")
    if manifest:
        try:
            package = json.loads(manifest)
            scripts = package.get("scripts") or {}
            if not isinstance(scripts, dict):
                raise ValueError()
            node = [key for key in NODE if isinstance(scripts.get(key), str) and scripts[key].strip()]
            manager = str(package.get("packageManager", "")).split("@")[0]
            tools = {name for marker, name in (
                ("package-lock.json", "npm"), ("yarn.lock", "yarn"),
                ("pnpm-lock.yaml", "pnpm"), ("bun.lock", "bun"), ("bun.lockb", "bun"))
                     if (root / marker).is_file()}
            if manager in ("npm", "pnpm", "yarn", "bun"):
                tool = manager
                tools.add(tool)
            if len(tools) > 1:
                warnings.append("multiple_package_managers")
            elif tools:
                tool = next(iter(tools))
        except (ValueError, AttributeError, RecursionError):
            warnings.append("invalid_package_json")

    project = text("pyproject.toml")
    config = text("setup.cfg") + "\n" + text("tox.ini")
    if re.search(r"(?m)^\s*\[build-system\]", project) or (root / "setup.py").is_file():
        py.append("build")
    if ((root / "pytest.ini").is_file() or
            re.search(r"(?m)^\s*\[(?:tool\.|tool:)?pytest(?:\.ini_options)?\]", project+"\n"+config)
            or re.search(r"(?im)^\s*pytest\b", text("requirements-dev.txt"))):
        py.append("pytest")
    if re.search(r"(?m)\bpython\S* +-m +unittest\b", config):
        py.append("unittest")
    if not ("pytest" in py or "unittest" in py) and (
            (root / "tests").is_dir() or any(root.glob("test_*.py"))):
        py.append("tests")
    return dict(node=node, node_tool=tool, python=py)


def inspect_repo(root):
    root = Path(root)
    if str(root).startswith(("\\\\", "//")):
        raise ValueError("local directory required")
    warnings = []
    data = git_status(root, warnings)
    data.update(discover(root, warnings))
    data["warnings"] = sorted(set(warnings))
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots", nargs="+", type=Path)
    args = parser.parse_args(argv)
    rc = 0
    for root in args.roots:
        try:
            result = inspect_repo(root)
        except (OSError, ValueError, IndexError, StopIteration, subprocess.SubprocessError) as exc:
            result = dict(error=type(exc).__name__)
            rc = 2
        print(json.dumps(result, separators=(",", ":")))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
