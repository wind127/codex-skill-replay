"""Offline comparisons of visible text for specific, independently checked tasks.

Baseline: command plus complete input. Recipe: SKILL.md once per case plus
each modeled command and its actual in-memory result, counted separately.
These are text sizes, excluding model reasoning, wrappers and cache pricing.
The Git cases cover only the status parser, not Git execution or manifests.
"""
import base64
from functools import lru_cache
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import runpy
import tempfile
from types import FunctionType
from .bundle import _check_link


_ROOT = Path(__file__).resolve().parents[2] / "assets" / "recipes"
_SCRIPTS = {
    "focused-read": "focus.py",
    "figure-evidence": "evidence.py",
    "output-delta": "delta.py",
    "repo-finish-check": "check.py",
}
_READ = "Get-Content -Raw -Encoding utf8 "
_TOKEN_ERROR = (
    "Token counting needs tiktoken and a valid local o200k_base cache. "
    "Set TIKTOKEN_CACHE_DIR to a populated cache or omit --tokens. "
    "No downloads are attempted."
)


@lru_cache(maxsize=1)
def _encoding(directory):
    """Use the installed encoding definition with a read-only local loader."""
    try:
        from tiktoken import Encoding
        from tiktoken_ext import openai_public

        if directory is None:
            directory = str(Path(tempfile.gettempdir()) / "data-gym-cache")
        if not directory or directory.startswith(("\\\\", "//")):
            raise ValueError

        def ranks(url, expected_hash):
            key = hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()
            data = (Path(directory) / key).read_bytes()
            if hashlib.sha256(data).hexdigest() != expected_hash:
                raise ValueError
            return {base64.b64decode(token): int(rank)
                    for token, rank in (line.split() for line in data.splitlines() if line)}

        # The regular factory can delete or download cache entries. Give its
        # definition only the local loader, without monkey-patching the package.
        factory = FunctionType(openai_public.o200k_base.__code__, {
            "load_tiktoken_bpe": ranks,
            "ENDOFTEXT": openai_public.ENDOFTEXT,
            "ENDOFPROMPT": openai_public.ENDOFPROMPT,
        })
        return Encoding(**factory())
    except (ImportError, OSError, ValueError, AttributeError, TypeError, NameError):
        raise ValueError(_TOKEN_ERROR) from None


def measure(text: str, tokens: bool = False) -> int:
    """Count Unicode code points or ordinary o200k_base tokens, including literals."""
    if not tokens:
        return len(text)
    directory = os.environ.get("TIKTOKEN_CACHE_DIR", os.environ.get("DATA_GYM_CACHE_DIR"))
    return len(_encoding(directory).encode_ordinary(text))


def _helper(name):
    return runpy.run_path(str(_source(name, "scripts", _SCRIPTS[name])))


def _source(name, *relative):
    if name not in _SCRIPTS:
        raise ValueError("Unknown recipe.")
    path = _ROOT.parent
    _check_link(path)
    for piece in (_ROOT.name, name, *relative):
        path = path / piece
        _check_link(path)
    return path


def _overhead(name, tokens):
    return measure(_source(name, "SKILL.md").read_text(encoding="utf-8"), tokens)


def _command(name, args):
    return f"python -I -B -X utf8 skills/{name}/scripts/{_SCRIPTS[name]} {args}"


def replay_focus(text: str, query: str, tokens: bool = False) -> dict:
    """Check every matching line and position without returning any source text."""
    if not query or any(c in query for c in "\r\n\0") or "\0" in text:
        raise ValueError("Use plain text and a nonempty single-line literal query.")
    name = "focused-read"
    focus = _helper(name)["focus"]
    before = measure(_READ + "replay.log", tokens) + measure(text, tokens)
    after = _overhead(name, tokens)
    literal = query.replace("'", "''")
    for context, budget in ((2, 4000), (0, 16000)):
        args = f"replay.log --find='{literal}' --context {context} --budget {budget}"
        reply = focus(text, query, context=context, budget=budget)
        after += measure(_command(name, args), tokens) + measure(reply, tokens)
        header, _, body = reply.partition("\n")
        if not any(marker in header for marker in ("省略", "缺 ", "长行截断")):
            break

    # Only the helper's omission notice triggers a retry. The full scan below
    # is an independent oracle, never a source of text for the second call.
    rows = [row for row in body.split("\n") if query in row.partition(": ")[2]]
    matched, ok = 0, True
    for number, raw in enumerate(StringIO(text, newline=None), 1):
        line = raw.rstrip("\n")
        if query in line:
            ok = ok and matched < len(rows) and rows[matched] == f"{number}: {line}"
            matched += 1
    ok = ok and matched == len(rows) and (matched > 0 or reply == "无匹配")
    return dict(before=before, after=after, ok=ok, matched=matched)


def _paper():
    lines = [f"Sample {i} was stored in a labeled vial at room temperature."
             for i in range(1, 121)]
    lines[9] = "Figure 1. Vial layout."
    lines[77] = "See Fig. 1 and Figure 2 for the labeling convention."
    lines[100] = "Figure 2. Label positions."
    paper = "\n".join(lines) + "\n"
    reply = _helper("figure-evidence")["parse"](paper.encode(), ".md", index=True)
    result = reply.splitlines()
    ok = (result[:1] == ["locations=3 omitted=0"] and
          result[2:] == ["L10 Figure 1", "L78 Fig. 1 | Figure 2", "L101 Figure 2"])
    return (_READ + "paper.md", paper), ("paper.md --index", reply + "\n"), ok


def _delta():
    old = "".join(f"test_{i:03d} passed in 0.12s\n" for i in range(1, 241))
    new = old.replace("test_119 passed", "test_119 failed")
    delta = _helper("output-delta")
    reply = delta["_report"](new, delta["fingerprint"](old), 4000, before=old)
    header, _, body = reply.partition("\n")
    ok = (header.startswith("CHANGED ") and "suspect_lines=1 " in header
          and header.endswith("clipped=0") and body ==
          "span from L119 old_count=1 new_count=1\n"
          "- 'test_119 passed in 0.12s\\n'\n+ 'test_119 failed in 0.12s\\n'\n")
    return ((_READ + "old.log,new.log", old, new),
            ("--file new.log --before old.log", reply + "\n"), ok)


def _status(mixed):
    records = ["# branch.head main", "# branch.upstream origin/main", "# branch.ab +2 -1"]
    expected = dict(staged=0, unstaged=0, untracked=0, conflicts=0, risk_names=0,
                    upstream="local", ahead=2, behind=1)
    if mixed:
        oid = "a" * 40
        modes = "100644 100644 100644"
        records += [f"1 MM N... {modes} {oid} {oid} src/main.py",
                    f"1 .M N... {modes} {oid} {oid} src/lib.py",
                    f"2 R. N... {modes} {oid} {oid} R100 config.txt", ".env.local",
                    f"u UU N... {modes} 100644 {oid} {oid} {oid} docs/intro.md",
                    "? config/test.pem"]
        records += [f"? build/reports/unit-{n:03d}.txt" for n in range(100)]
        expected.update(staged=2, unstaged=2, untracked=101, conflicts=1, risk_names=2)
    raw = "\0".join(records) + "\0"
    actual = _helper("repo-finish-check")["status_summary"](raw.encode())
    command = "git status --porcelain=v2 -z --branch --untracked-files=all --ignore-submodules=dirty"
    return ((command, raw), (".", json.dumps(actual, separators=(",", ":")) + "\n"),
            actual == expected)


def run(recipe: str | None = None, tokens: bool = False) -> dict:
    """Compare fixed synthetic tasks. Accuracy is independent of text savings."""
    if recipe is not None and recipe not in _SCRIPTS:
        raise ValueError("Unknown recipe. Choose " + ", ".join(_SCRIPTS) + ".")
    cases = []
    if recipe in (None, "focused-read"):
        for label, length in (("long log", 240), ("short log", 3)):
            log = "".join(f"worker {i:03d} returned status {503 if i in (2, 156) else 200}\n"
                          for i in range(1, length + 1))
            scores = replay_focus(log, "status 503", tokens)
            cases.append(dict(skill="focused-read", case=label,
                              before=scores["before"], after=scores["after"], ok=scores["ok"]))

    for name, case, fixture in (
        ("figure-evidence", "explicit figure references in Markdown", _paper),
        ("output-delta", "one changed test result", _delta),
        ("repo-finish-check", "porcelain v2 counts only, mixed tree", lambda: _status(True)),
        ("repo-finish-check", "porcelain v2 counts only, clean tree", lambda: _status(False)),
    ):
        if recipe is None or recipe == name:
            baseline, (args, reply), ok = fixture()
            before = sum(measure(part, tokens) for part in baseline)
            after = (_overhead(name, tokens) + measure(_command(name, args), tokens)
                     + measure(reply, tokens))
            cases.append(dict(skill=name, case=case, before=before, after=after, ok=ok))
    return dict(unit="tokens" if tokens else "chars", cases=cases,
                ok=all(row["ok"] for row in cases))
