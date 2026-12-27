"""Install only known files from this distribution, never from a session record."""
import os
import stat
from pathlib import Path
from .signals import SKILLS

SELF = "codex-skill-replay"
ROOT = Path(__file__).resolve().parents[2]
RECIPES = ROOT / "assets" / "recipes"
SCRIPTS = dict(zip(SKILLS, ["focus.py", "evidence.py", "delta.py", "check.py"]))
RULES = {
    "focused-read": "For a symbol, keyword or line range in a large file, use $focused-read even when the requested slice is short.",
    "figure-evidence": "To plan figures from a paper or check figure numbers and references, use $figure-evidence.",
    "output-delta": "For a comparison of long outputs or a recheck of likely stable text, use $output-delta.",
    "repo-finish-check": "For a local Git preflight before handoff or sync, use $repo-finish-check.",
}
ZH = {
    "focused-read": "按关键词、符号或行号定位大文件片段，使用 $focused-read。按原文件大小判断，即使只取几行也适用。",
    "figure-evidence": "根据论文规划配图，或核对图号、图题和引用，使用 $figure-evidence。",
    "output-delta": "对比长输出或复查预计不变的长日志，使用 $output-delta。",
    "repo-finish-check": "检查 Git 仓库收尾或同步前的本地状态与验证入口，使用 $repo-finish-check。",
}


def rules(names, lang="en"):
    if lang == "zh":
        header = "## 按场景使用技能\n\n读取对应 SKILL.md 并运行配套脚本。短文本、简单状态查询或已有信息足够时跳过。遵守当前授权范围。"
        lines = ZH
    else:
        header = ("## Task-specific skills\n\nRead the matching SKILL.md and run its helper. "
                  "Skip short text, simple status checks and work already answered by existing evidence. "
                  "Stay within current permissions.")
        lines = RULES
    return header + "\n\n" + "\n".join("- " + lines[n] for n in names)


def default_dest():
    return Path.home() / ".agents" / "skills"


def local(path):
    """Reject explicit remote paths, traversal, symlinks and junctions in a write path."""
    path = Path(path).expanduser()
    if str(path).startswith(("//", "\\\\")) or ".." in path.parts:
        raise ValueError("Choose a local directory without parent traversal.")
    path = path.absolute()
    for part in (*reversed(path.parents), path):
        _check_link(part)
        if part.exists() and not part.is_dir():
            raise ValueError("Choose an installation directory, not a file.")
    return path


def _check_link(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
        raise ValueError("Refusing a symlink or reparse point in the file path.")


def manifest(name):
    if name not in (*SKILLS, SELF):
        raise ValueError("Unknown bundled skill.")
    base = ROOT if name == SELF else RECIPES / name
    relatives = [Path("SKILL.md"), Path("agents/openai.yaml")]
    if name == SELF:
        relatives.append(Path("scripts/replay.py"))
        relatives.extend(Path("scripts/replaylib") / (f + ".py") for f in
                         ("__init__", "cli", "bench", "ledger", "signals", "triggers", "bundle", "demo"))
        for skill in SKILLS:
            relatives.extend(Path("assets/recipes") / skill / rel for rel in manifest(skill))
    else:
        relatives.append(Path("scripts") / SCRIPTS[name])
    return {rel: base / rel for rel in relatives}


def deliver(names, target, apply=False, check_existing=False):
    """Preflight the full batch, then create files exclusively. Never update or delete."""
    target = local(target)
    names = list(dict.fromkeys(names))
    if not names:
        return {"action": "nothing to stage", "skills": []}
    batch = {}
    for name in names:
        files = manifest(name)
        dest = target / name
        _check_link(dest)
        if dest.exists():
            raise ValueError(f"{name} already exists. Choose a new destination. No overwrite.")
        if check_existing:
            codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
            for d in (default_dest(), codex / "skills", Path.home() / ".codex" / "skills"):
                if (d / name / "SKILL.md").exists():
                    raise ValueError(f"{name} already exists in a personal skill directory.")
        for src in files.values():
            # All source paths are fixed by manifest(), never derived from log contents.
            node = src
            while node != ROOT:
                _check_link(node)
                node = node.parent
            if not src.is_file():
                raise ValueError("The skill bundle is incomplete.")
        batch[dest] = files
    if apply:
        for dest, files in batch.items():
            dest.mkdir(parents=True, exist_ok=False)
            for rel, src in files.items():
                path = dest / rel
                path.parent.mkdir(exist_ok=True, parents=True)
                with path.open("xb") as f:
                    f.write(src.read_bytes())
    return dict(action="created" if apply else "preview", skills=names,
                files=sum(map(len, batch.values())))
