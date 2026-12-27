"""Bounded, content-free counters for recurring prompts and tool work."""
import hashlib
import json
import re
from collections import Counter, defaultdict

SKILLS = ("focused-read", "figure-evidence", "output-delta", "repo-finish-check")
SHORT = re.compile(r"^(?:继续|好的?|同意|确认|行|可以|ok|y|yes|go on|continue|proceed)[!?。！？ ]*$", re.I)
ITERATE = re.compile(r"继续优化|再优化|进一步完善|继续完善|再改|optimi[sz]e again|improve (?:it|this) (?:again|further)", re.I)
VAGUE = re.compile(r"优化|改进|完善|美化|polish|improve|optimi[sz]e", re.I)
ACCEPT = re.compile(r"验收|测试|检查|通过|保留|不得|只改|最多|停止|验证|until|only|test|verify|keep|limit|stop|\d", re.I)
FIG = re.compile(r"论文|稿件|paper\b|manuscript|thesis", re.I)
PLOT = re.compile(r"插图|图题|图注|图号|配图|画图|绘图|图表|figures?\b|plots?\b|diagram", re.I)
REPO = re.compile(r"仓库|github|\bgit\b|repo(?:sitory)?\b", re.I)
SHIP = re.compile(r"收尾|预检|构建|同步|推送|测试|上游|preflight|tests?|build|push|publish|sync|upstream", re.I)
COMPARE = re.compile(r"比较|变化|差异|是否一致|对比|compar|diff\b|chang|identical", re.I)
LOG = re.compile(r"输出|日志|长文本|快照|output|logs?\b|snapshot", re.I)
NOISE = ("# AGENTS.md instructions", "<environment_context>", "<permissions", "<turn_aborted",
         "<subagent", "<send_user_message", "<collaboration_mode", "<user_action",
         "<instructions>", "<INSTRUCTIONS>", "Automation ID:")
CATEGORIES = (
    ("poll", r"\b(?:write_stdin|wait_agent|poll_process)\b"),
    ("skill reads", r"skill\.md"),
    ("patch", r"apply_patch|write_text\(|set-content\b"),
    ("git", r"\bgit(?:\.exe)?\s+(?:-[a-z]\s+\S+\s+)*(?:status|diff|log|show|branch|ls-files|remote|rev-parse)\b"),
    ("search", r"\b(?:rg|grep|select-string|findstr)\b"),
    ("file reads", r"\b(?:get-content|cat|head|tail|readfile(?:sync)?|read_text|readalllines|readlines|readalltext|sed)\b"),
    ("directory", r"get-childitem|\bls\b|os\.listdir|\.r?glob\("),
    ("tests/build", r"\b(?:pytest|unittest|vitest|cargo test|npm|pnpm|yarn|cmake|build)\b"),
    ("web", r"web__run|web_search|https?://"),
    ("agents", r"spawn_agent|send_message|followup_task"),
)
PATTERNS = [(label, re.compile(pattern, re.I)) for label, pattern in CATEGORIES]
CLIPPED = re.compile(r"tokens truncated|warning: truncated output|output truncated", re.I)
WRAPPER = re.compile(r"^(?:Script completed\r?\nWall time [^\n]*\nOutput:\r?\n|Chunk ID:[^\n]*\n(?:[^\n]{0,200}\n){0,7}?Output:\r?\n)")


def tag(text):
    return hashlib.blake2s(text.encode("utf-8", "replace"), digest_size=16).digest()


def plain(content):
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        value = content.get("text")
        return value if isinstance(value, str) else ""
    if isinstance(content, list):
        return "\n".join(plain(item) for item in content if isinstance(item, (str, dict)))
    return ""


def category(name, body):
    probe = name + " " + body[:32000]
    return next((label for label, rule in PATTERNS if rule.search(probe)), "other")


def command_text(b):
    """Keep literal shell commands; ignore cwd, descriptions and JS source where possible."""
    raw = b.get("arguments") or b.get("input")
    if isinstance(raw, str) and raw.lstrip().startswith("{"):
        try:
            raw = json.loads(raw)
        except (ValueError, RecursionError):
            pass
    if isinstance(raw, dict):
        raw = raw.get("cmd") or raw.get("command") or raw.get("code")
    if isinstance(raw, list):
        return " ".join(x for x in raw if isinstance(x, str))
    code = plain(raw)
    if "exec_command(" in code:
        match = re.search(r"""\bcmd\s*:\s*(?:String\.raw)?(["'\x60])(.{1,8192}?)\1""", code[:16384], re.S)
        if match:
            return match.group(2)
    return code


def body_text(output):
    text = WRAPPER.sub("", plain(output)).strip()
    if text.startswith("{") and '"output"' in text:
        try:
            obj = json.loads(text)
            if (isinstance(obj, dict) and "chunk_id" in obj and
                    ("exit_code" in obj or "wall_time_seconds" in obj) and isinstance(obj.get("output"), str)):
                return obj["output"].strip()
        except (ValueError, RecursionError):
            pass
    return text


LOOKUP = re.compile(
    r"""(?:^\s*(?:rg|grep|select-string)\s+(?:-[A-Za-z]+\s+)*|"""
    r"""^\s*select-string\b[^\r\n;|]*?\s-pattern\s+|^\s*(?:python|py)\b[^\r\n;|]*?focus\.py["']?\s+[^\r\n;|]+?--find\s+)"""
    r"""['"]?([\w]{4,80})['"]?(?=\s|$)""", re.I)


class Signals:
    """Retain hashes, never prompt text or historical commands. No network or eval."""
    def __init__(self, replay=0, tokens=False):
        self.pending = {}
        self.groups = defaultdict(Counter)
        self.prompts = Counter()
        self.seen_prompts = set()
        self.mirrors = set()
        self.commands = set()
        self.outputs = set()
        self.intent = Counter()
        self.diagnostics = Counter()
        self.replay_limit = replay
        self.tokens = tokens
        self.replays = []
        self.previous = None

    def prompt(self, sid, turn, text):
        s = text.strip()
        if not s or s.startswith(NOISE):
            return
        key = tag(" ".join(s.casefold().split()))
        # A single user item may be mirrored as response_item and event_msg.
        if (sid, turn, key) in self.mirrors:
            return
        self.mirrors.add((sid, turn, key))
        self.prompts["messages"] += 1
        self.prompts["characters"] += len(s)
        brief = bool(SHORT.fullmatch(s))
        self.prompts["short_replies"] += int(brief)
        if key in self.seen_prompts:
            self.prompts["duplicates"] += 1
            self.prompts["duplicate_characters"] += len(s)
            self.prompts["substantive_repeats"] += int(not brief and len(s) >= 16)
        self.seen_prompts.add(key)
        self.prompts["iterate_again"] += int(bool(ITERATE.search(s)))
        self.prompts["short_optimization_no_check"] += int(len(s) <= 60 and bool(VAGUE.search(s)) and not ACCEPT.search(s))
        if FIG.search(s) and PLOT.search(s):
            self.intent["figure-evidence"] += 1
        if REPO.search(s) and SHIP.search(s):
            self.intent["repo-finish-check"] += 1
        if LOG.search(s) and COMPARE.search(s):
            self.intent["output-delta"] += 1

    def followup(self, sid, turn, code):
        if self.previous is None:
            return
        psid, pturn, value = self.previous
        self.previous = None
        if (psid, pturn) != (sid, turn):
            return
        # Hindsight benchmark only. The goal is literal line retrieval, not
        # reconstruction of the user's original task or an assertion of waste.
        from .bench import replay_focus
        query = LOOKUP.search(code[:8192])
        if query and query.group(1) in value:
            self.replays.append(replay_focus(value, query.group(1), tokens=self.tokens))

    def observe(self, sid, turn, sub, ts, typ, b):
        if not sub:
            if typ == "item_completed":
                item = b.get("item")
                if isinstance(item, dict) and item.get("type") == "UserMessage":
                    self.prompt(sid, turn, plain(item.get("content")))
            elif typ == "user_message":
                self.prompt(sid, turn, plain(b.get("message")))
            elif typ == "message" and b.get("role") == "user":
                self.prompt(sid, turn, plain(b.get("content")))
        if typ not in {"function_call", "custom_tool_call", "function_call_output", "custom_tool_call_output"}:
            return
        cid = b.get("call_id")
        if not isinstance(cid, str) or not cid:
            self.diagnostics["no_call_id"] += 1
            return
        key = sid, cid
        if typ.endswith("_call"):
            code = command_text(b)
            self.followup(sid, turn, code)
            name = plain(b.get("name"))
            self.pending[key] = (category(name, code), tag(name + "\n" + code.strip()), turn)
            return
        match = self.pending.pop(key, None)
        if not match:
            self.diagnostics["unmatched_outputs"] += 1
            return
        group, cmd, source_turn = match
        body = body_text(b.get("output"))
        size = len(body)
        clipped = bool(CLIPPED.search(body))
        repeat_cmd = (sid, cmd) in self.commands
        self.commands.add((sid, cmd))
        duplicate = False
        if size >= 256:
            signature = sid, tag(body)
            duplicate = signature in self.outputs
            self.outputs.add(signature)
        self.groups[group].update(calls=1, chars=size, large=int(size >= 4000),
                                  truncated=int(clipped), empty=int(not size),
                                  repeated_commands=int(repeat_cmd),
                                  duplicate_outputs=int(duplicate), duplicate_chars=size if duplicate else 0,
                                  large_duplicate_outputs=int(duplicate and size >= 4000))
        if (len(self.replays) < self.replay_limit and group == "file reads"
                and 2400 <= size <= 100000 and body.count("\n") >= 20
                and not clipped and "\x00" not in body):
            self.previous = sid, source_turn, body

    def result(self):
        ranked = sorted(self.groups.items(), key=lambda item: (-item[1]["chars"], item[0]))
        groups = dict(ranked)
        large = sum(c["large"] for label, c in ranked if label in ("file reads", "search"))
        duplicates = sum(c["large_duplicate_outputs"] for c in groups.values())
        git = groups.get("git", Counter())["calls"]
        # Each threshold is a review hint. Totals across categories can overlap.
        signals = {
            "focused-read": (large, "long read/search returns", 2),
            "figure-evidence": (self.intent["figure-evidence"], "paper + figure requests", 2),
            "output-delta": (duplicates + self.intent["output-delta"], "long repeats or comparison requests", 2),
            "repo-finish-check": (git + self.intent["repo-finish-check"], "Git inspections or preflight requests", 3),
        }
        candidates = [dict(skill=k, count=n, reason=why)
                      for k, (n, why, minimum) in signals.items() if n >= minimum]
        p = self.prompts
        tips = []
        if p["iterate_again"] or p["short_optimization_no_check"]:
            tips.append("Specify the scope, a measurable check and a stopping condition.")
        if p["substantive_repeats"]:
            tips.append("Move repeated steps into a reviewed skill. Keep permissions task-specific.")
        if groups.get("poll", Counter())["empty"]:
            tips.append("Increase the polling interval for long-running jobs when latency permits.")
        self.diagnostics["unmatched_calls"] = len(self.pending)
        return dict(operations=groups, prompts={k:p[k] for k in (
            "messages", "characters", "duplicates", "duplicate_characters", "short_replies",
            "substantive_repeats", "iterate_again", "short_optimization_no_check")},
            candidates=candidates, suggestions=tips, pairing=dict(self.diagnostics),
            replay=dict(unit="tokens" if self.tokens else "chars", cases=len(self.replays),
                        passed=sum(bool(r["ok"]) for r in self.replays),
                        before=sum(r["before"] for r in self.replays),
                        after=sum(r["after"] for r in self.replays)))
