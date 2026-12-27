"""Audit four bundled recipes from static event evidence. Never run a recorded command."""
from collections import Counter, defaultdict
from datetime import datetime
import json
import posixpath
import re
import shlex

from .signals import NOISE, SKILLS, plain, tag


SCRIPTS = {"focused-read": "focus.py", "figure-evidence": "evidence.py",
           "output-delta": "delta.py", "repo-finish-check": "check.py"}
FILENAMES = ("skill.md", *SCRIPTS.values())
NAMES = re.compile(r"(?<![a-z0-9_-])(" + "|".join(SKILLS) + r")(?![a-z0-9_-])", re.I)
MENTIONS = re.compile(r"(?<![a-z0-9_$\\])\$(" + "|".join(SKILLS) + r")(?![a-z0-9_-])", re.I)
PYTHON = re.compile(r"(?:python(?:3(?:\.\d+)?)?|py)(?:\.exe)?$")
READERS = {"get-content", "cat", "gc", "type", "head", "tail", "sed", "more", "less"}
JS_TOKEN = re.compile(
    r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'"""
    r"""|(?:String\.raw)?`(?:\\.|[^`\\])*`|[\w$]+|\S"""
)
BAD_EXIT = re.compile(
    r"(?im)^\s*(?:Process exited with (?:code|status) |Exit code:\s*|returncode[:=]\s*)-?[1-9]"
    r"|^\s*Script (?:failed|terminated)\b"
)
DELTA = re.compile(r"^(?:UNCHANGED|CHANGED|BASELINE) sha256=[0-9a-f]{64}\b")
FIGURES = re.compile(r"^(?:locations=\d+ omitted=\d+|图题=\d+ 引用=\d+ 方法=\d+ 结果=\d+ omitted=\d+)\b")
FOCUS = re.compile(r"^(?:命中|区间) [1-9]\d* 行(?:，|$)")


def _json(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (ValueError, RecursionError):
            return None
    return value


def _js_commands(code):
    """Recognize literal exec_command objects, skipping JS comments and quoted examples."""
    tokens = [t for t in JS_TOKEN.findall(code) if not t.startswith(("//", "/*"))]
    for i, word in enumerate(tokens):
        if word != "exec_command" or tokens[i+1:i+3] != ["(", "{"]:
            continue
        args = {}
        for j in range(i + 3, len(tokens) - 2):
            if tokens[j] == "}":
                break
            key = tokens[j].strip("'\"")
            if key not in {"cmd", "workdir"} or tokens[j+1] != ":":
                continue
            value = tokens[j+2]
            if value.startswith("String.raw`"):
                args[key] = value[11:-1]
            elif len(value) > 1 and value[0] in "'\"`":
                args[key] = re.sub(r"""\\([\\'"`nrt$])""",
                                   lambda m: {"n": "\n", "r": "\r", "t": "\t"}.get(m[1], m[1]),
                                   value[1:-1])
        if "cmd" in args:
            yield args["cmd"], args.get("workdir", "")


def _commands(b):
    name = plain(b.get("name")).split(".")[-1]
    raw = b.get("arguments") or b.get("input")
    if isinstance(raw, str):
        head = raw[:65536].lower()
        if not any(filename in head for filename in FILENAMES):
            return  # Most calls need neither JS tokenization nor shell parsing.
    args = _json(raw)
    if name == "exec" or (not name and isinstance(raw, str) and "exec_command(" in raw):
        code = args.get("code") if isinstance(args, dict) else raw
        if isinstance(code, str):
            yield from _js_commands(code[:65536])
    elif name in {"exec_command", "shell", "shell_command", "read_file", ""}:
        if isinstance(args, dict):
            cmd = args.get("cmd") or args.get("command")
            cwd = plain(args.get("workdir") or args.get("cwd"))
            if name == "read_file":
                yield ["cat", plain(args.get("path") or args.get("file_path"))], cwd
            elif isinstance(cmd, (str, list)):
                yield cmd, cwd
        elif isinstance(raw, str) and not raw.lstrip().startswith(("{", "[")):
            yield raw, ""


def _words(cmd):
    """Split simple shell pipelines while keeping quoted paths and Windows separators."""
    if isinstance(cmd, list):
        if not all(isinstance(w, str) for w in cmd):
            return
        if len(cmd) >= 3 and cmd[-2].lower() in ("-lc", "-c", "-command") and (
                re.search(r"(?:^|[/\\])(?:ba)?sh$|(?:powershell|pwsh)(?:\.exe)?$", cmd[0], re.I)):
            cmd = cmd[-1]
        else:
            yield cmd
            return
    if "\n" in cmd and re.search(r"""<<-?|@['"]""", cmd):
        return  # Do not interpret the body of a here-document as shell commands.
    lexer = shlex.shlex(cmd[:65536], posix=True, punctuation_chars=";&|\n")
    lexer.whitespace_split, lexer.whitespace, lexer.escape = True, " \t\r", ""
    words = []
    try:
        for word in lexer:
            if word and not word.strip(";&|\n"):
                if words:
                    yield words
                words = []
            else:
                words.append(word)
    except ValueError:
        return  # Incomplete quoting.
    if words:
        yield words


def _path(value, cwd=""):
    return posixpath.normpath(posixpath.join(cwd, value.replace("\\", "/"))).lower()


def _script(argv):
    i = 0
    while i < len(argv) and argv[i].startswith("-"):
        option = argv[i]
        if option in ("-c", "-m", "-"):
            return ""
        i += 2 if option in ("-X", "-W") else 1
    return argv[i] if i < len(argv) else ""


def _actions(b, loaded):
    reads, runs = set(), set()
    for command, cwd in _commands(b):
        cwd = _path(cwd)
        variables = {}
        for words in _words(command):
            if not words:
                continue
            program = posixpath.basename(_path(words[0]))
            args = words[1:]
            assignment = re.fullmatch(r"(\$?\w+)\s*=\s*(\S.*)", " ".join(words))
            if assignment:
                variables["$" + assignment[1].lstrip("$")] = assignment[2]
            elif program in {"cd", "set-location", "push-location"} and args:
                cwd = _path(args[-1], cwd)
            elif program in READERS:
                for arg in args:
                    parts = _path(variables.get(arg, arg), cwd).split("/")
                    if len(parts) >= 2 and parts[-1] == "skill.md" and parts[-2] in SKILLS:
                        reads.add(parts[-2])
            elif PYTHON.fullmatch(program):
                target = _script(args)
                if not target:
                    continue
                target = variables.get(target, target)
                path = "/" + _path(target, cwd)
                for skill, filename in SCRIPTS.items():
                    # check.py is too generic to attribute based on a prior manual read.
                    relative = (filename != "check.py" and (skill in loaded or skill in reads)
                                and _path(target) == "scripts/" + filename)
                    if path.endswith(f"/{skill}/scripts/{filename}") or relative:
                        runs.add((skill, "--fingerprint-only" in args))
    return reads, runs


def _failed(result):
    if not isinstance(result, dict):
        return False
    return (any(result.get(key) not in (None, 0, "0")
                for key in ("exit_code", "exitCode", "returncode"))
            or bool(result.get("is_error") or result.get("isError"))
            or result.get("status") in ("failed", "error", "cancelled", "in_progress")
            or result.get("session_id") is not None and result.get("exit_code") is None)


def _lines(b):
    """Return None for failures, including failures inside an otherwise successful JS call."""
    if _failed(b) or _failed(b.get("metadata")):
        return None
    raw = b.get("output")
    if isinstance(raw, list) and any(_failed(item) for item in raw):
        return None
    text = json.dumps(raw, ensure_ascii=False) if isinstance(raw, dict) else plain(raw)
    if BAD_EXIT.search(text):
        return None
    lines = []
    for row in text.splitlines():
        row = row.strip()
        if row.startswith("{"):
            obj = _json(row)
            if isinstance(obj, dict):
                if _failed(obj) or _failed(obj.get("metadata")):
                    return None
                if "output" in obj or "stdout" in obj or "text" in obj:
                    body = plain(obj.get("output") or obj.get("stdout") or obj.get("text"))
                    if BAD_EXIT.search(body):
                        return None
                    lines.extend(body.splitlines())
                    continue
        lines.append(row)
    return lines


def _signature(skill, fingerprint, line):
    if skill == "focused-read":
        return bool(FOCUS.match(line))
    if skill == "figure-evidence":
        return bool(FIGURES.match(line))
    if skill == "output-delta":
        if fingerprint:
            return bool(re.fullmatch("[0-9a-f]{64}", line))
        return bool(DELTA.match(line) and not re.search(r"\bsource_exit=-?[1-9]", line))
    if skill == "repo-finish-check" and line.startswith("{"):
        obj = _json(line)
        return (isinstance(obj, dict) and "error" not in obj
                and all(type(obj.get(k)) is int and obj[k] >= 0
                        for k in ("staged", "unstaged", "untracked")))
    return False


class TriggerAudit:
    """Count distinct (session, turn) pairs. Retain only hashes, flags and recipe labels."""

    def __init__(self):
        self.turns = set()
        self.users = set()
        self.counted = defaultdict(set)
        self.reads = Counter()
        self.pending = {}

    def _message(self, key, sub, typ, b):
        if typ == "message":
            role, message = b.get("role"), plain(b.get("content"))
        elif typ == "user_message":
            role, message = "user", plain(b.get("message"))
        elif typ == "item_completed" and isinstance(b.get("item"), dict):
            item = b["item"]
            if item.get("type") != "UserMessage":
                return
            role, message = "user", plain(item.get("content"))
        else:
            return
        message = message.strip()
        if not message or role not in ("system", "developer", "user"):
            return
        if role != "user" or message.startswith(("# AGENTS.md", "<INSTRUCTIONS>", "<instructions>",
                                                "<skills_instructions>", "<skill>")):
            for recipe in NAMES.findall(message):
                self.counted[recipe.lower(), "listed"].add(key)
        elif not sub and not message.startswith(NOISE):
            self.users.add(key)
            for recipe in MENTIONS.findall(message):
                self.counted[recipe.lower(), "explicit"].add(key)

    def observe(self, sid: str, turn: str, sub: bool, ts: datetime, typ: str, b: dict):
        key = tag(sid), tag(turn)
        self.turns.add(key)
        if typ not in ("function_call", "custom_tool_call", "function_call_output", "custom_tool_call_output"):
            self._message(key, sub, typ, b)
            return
        cid = b.get("call_id")
        call = (key, typ.removesuffix("_output"), tag(cid)) if isinstance(cid, str) and cid else None
        if typ.endswith("_call"):
            loaded = {skill for skill in SKILLS if self.reads[key, skill]}
            reads, runs = _actions(b, loaded)
            for skill in reads:
                self.reads[key, skill] += 1
            for skill, _ in runs:
                self.counted[skill, "invoked"].add(key)
            if call and (reads or runs):
                self.pending[call] = reads, runs
            return
        if not call or call not in self.pending:
            return
        reads, runs = self.pending.pop(call)
        lines = _lines(b)
        if lines is None:
            for skill in reads:
                self.reads[key, skill] -= 1
            return
        if runs:
            for line in lines:
                for skill, fingerprint in runs:
                    if _signature(skill, fingerprint, line.strip()):
                        self.counted[skill, "confirmed"].add(key)

    def result(self) -> dict:
        rows = {}
        for skill in SKILLS:
            explicit = self.counted[skill, "explicit"]
            confirmed = self.counted[skill, "confirmed"]
            rows[skill] = dict(
                listed=len(self.counted[skill, "listed"]),
                explicit=len(explicit),
                loaded=sum(1 for (_, name), n in self.reads.items() if name == skill and n > 0),
                invoked=len(self.counted[skill, "invoked"]),
                confirmed=len(confirmed),
                explicit_confirmed=len(confirmed & explicit),
                unprompted_confirmed=len((confirmed & self.users) - explicit),
                unknown_confirmed=len(confirmed - self.users),
            )
        return {"turns": len(self.turns), "skills": rows}
