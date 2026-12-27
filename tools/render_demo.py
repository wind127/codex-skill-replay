"""Regenerate the README comparison with Python 3.10+ and no extra packages."""
import json
from pathlib import Path
import subprocess
import sys
from xml.sax.saxutils import escape


ROOT = Path(__file__).resolve().parents[1]
COMMAND = ["replay.py", "bench", "--json"]
LABELS = {
    ("focused-read", "long log"): "Long log search",
    ("focused-read", "short log"): "Short log search",
    ("figure-evidence", "explicit figure references in Markdown"): "Figure references",
    ("output-delta", "one changed test result"): "One changed test",
    ("repo-finish-check", "porcelain v2 counts only, mixed tree"): "Git counts · mixed",
    ("repo-finish-check", "porcelain v2 counts only, clean tree"): "Git counts · clean",
}
INK, MUTED, BEFORE = "#f4f7fb", "#b2c2d3", "#95b5de"
LESS, MORE = "#5ce0be", "#ffc17c"


def render(report):
    rows = report["cases"]
    keys = {(row["skill"], row["case"]) for row in rows}
    if report["unit"] != "chars" or keys != LABELS.keys() or len(rows) != len(LABELS):
        raise ValueError("Expected the six character benchmarks. Review labels and layout.")
    rows = sorted(rows, key=lambda row: (row["after"] > row["before"], -row["before"]))
    n = len(rows)
    reduced = sum(row["after"] < row["before"] for row in rows)
    passed = sum(row["ok"] for row in rows)
    peak = max(max(row["before"], row["after"]) for row in rows)
    title = f"Less text in {reduced} of {n} synthetic tasks"
    checks = f"{passed}/{n} checks passed"
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="416" '
        'viewBox="0 0 1024 416" role="img" aria-labelledby="title desc" '
        'font-family="Segoe UI, Arial, sans-serif">',
        f'  <title id="title">{title}</title>',
        f'  <desc id="desc">{checks}. Bars share one character scale. '
        'Counts include commands and skill instructions. Git rows measure status counts only.</desc>',
        '  <rect width="1024" height="416" rx="14" fill="#111d2b"/>',
    ]

    def text(x, y, value, size=18, color=INK, weight=400, right=False, mono=False):
        anchor = ' text-anchor="end"' if right else ""
        font = ' font-family="Consolas, Menlo, monospace"' if mono else ""
        svg.append(f'  <text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}"{anchor}{font}>{escape(value)}</text>')

    text(32, 48, title, 29, weight=700)
    color = LESS if passed == n else MORE
    symbol = "M791 38l5 5 10-12" if passed == n else "M798 30v9m0 5v1"
    svg.append(f'  <path d="{symbol}" fill="none" stroke="{color}" stroke-width="3" '
               'stroke-linecap="round" stroke-linejoin="round"/>')
    text(820, 44, checks, 18, color, 600)
    for x, label in ((32, "Task"), (266, "Before (chars)"), (566, "With skill (chars)")):
        text(x, 92, label, 17, MUTED, 600)
    text(992, 92, "Change", 17, MUTED, 600, right=True)
    svg.append('  <path d="M32 107H992 M32 357H992" stroke="#354558"/>')

    for index, row in enumerate(rows):
        y = 138 + 40 * index
        before, after = row["before"], row["after"]
        color = MORE if after > before else LESS if after < before else MUTED
        label = LABELS[row["skill"], row["case"]]
        status = "passed" if row["ok"] else "failed"
        svg.append(f'  <g><title>{label} · {row["skill"]} · check {status}</title>')
        text(32, y, label, 19)
        for x, value, fill in ((266, before, BEFORE), (566, after, color)):
            width = 176 * value / peak
            svg.append(f'  <rect x="{x}" y="{y-12}" width="176" height="10" rx="3" fill="#27384b"/>')
            svg.append(f'  <rect x="{x}" y="{y-12}" width="{width:.2f}" height="10" rx="3" fill="{fill}"/>')
            text(x + 260, y, f"{value:,}", 19, right=True, mono=True)
        change = f"{after / before - 1:+.1%}".replace("-", "−")
        text(992, y, change, 19, color, 600, right=True, mono=True)
        svg.append("  </g>")

    text(32, 393, "$", 17, LESS, 600, mono=True)
    text(54, 393, "python " + " ".join(COMMAND), 17, mono=True)
    text(992, 393, "Counts include SKILL.md and commands", 17, MUTED, right=True)
    return "\n".join([*svg, "</svg>", ""])


def main():
    output = subprocess.check_output([sys.executable, "-I", "-B", "-X", "utf8", *COMMAND], cwd=ROOT)
    svg = render(json.loads(output))
    (ROOT / "docs" / "demo.svg").write_text(svg, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
