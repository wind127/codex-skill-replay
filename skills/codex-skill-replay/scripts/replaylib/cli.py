"""Terminal and JSON interfaces. The default demo never reads a home directory."""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import bench, bundle, demo, ledger
from .signals import SKILLS, Signals
from .triggers import TriggerAudit


def bounded(maximum):
    def check(value):
        number = int(value)
        if number < 1 or number > maximum:
            raise argparse.ArgumentTypeError(f"Choose a number between 1 and {maximum}.")
        return number
    return check


def parser():
    p = argparse.ArgumentParser(description="Find repeated Codex work and verify skill use locally.")
    commands = p.add_subparsers(dest="command", required=True)
    for name, desc in (
        ("demo", "Run a synthetic audit and helper checks without reading your sessions."),
        ("audit", "Scan local sessions and archived sessions. Aggregate data only."),
        ("triggers", "Count evidence of skill use in session logs."),
        ("bench", "Benchmark the four bundled recipes with synthetic examples."),
        ("install", "Preview installation. Add --apply to create new skill directories."),
        ("stage", "Create review copies of selected recipes without installing them."),
        ("rules", "Print suggested AGENTS.md rules without changing any files."),
    ):
        sub = commands.add_parser(name, help=desc, description=desc)
        if name != "rules":
            sub.add_argument("--json", action="store_true", help="Print JSON to stdout.")
        if name in ("audit", "triggers"):
            sub.add_argument("--home", type=Path, help="Codex home (defaults to CODEX_HOME or ~/.codex).")
            bounds = sub.add_mutually_exclusive_group()
            bounds.add_argument("--days", type=bounded(3650), default=30)
            bounds.add_argument("--start", help="Inclusive ISO 8601 time with an offset, instead of --days.")
            sub.add_argument("--end", help="Exclusive ISO 8601 end including UTC offset. Default: now.")
        if name in ("audit", "bench", "demo"):
            sub.add_argument("--tokens", action="store_true", help="Use cached tiktoken for text comparisons only.")
        if name == "audit":
            sub.add_argument("--replay", type=bounded(1000), default=0, metavar="N",
                             help="Check up to N local symbol lookups in memory.")
            sub.add_argument("--stage", type=Path, metavar="DIR", help="Write copies of recommended skills for review.")
        if name == "bench":
            sub.add_argument("--skill", choices=SKILLS)
        if name in ("stage", "rules", "install"):
            options = list(SKILLS) + ([bundle.SELF] if name == "install" else [])
            sub.add_argument("skills", nargs="*", metavar="SKILL", help="Choose from: " + ", ".join(options))
        if name == "stage":
            sub.add_argument("--out", type=Path, required=True)
        if name == "install":
            sub.add_argument("--dest", type=Path, help="Personal skills directory or a test destination.")
            sub.add_argument("--apply", action="store_true", help="Write the selected skills. Never overwrite.")
        if name == "rules":
            sub.add_argument("--lang", choices=("en", "zh"), default="en",
                             help="Language of the suggested rules only (default: en).")
    return p


def window(end, days):
    try:
        now = datetime.fromisoformat(end.replace("Z", "+00:00")) if end else datetime.now(timezone.utc)
        if now.utcoffset() is None:
            raise ValueError
        now = now.astimezone(timezone.utc)
        return now - timedelta(days=days), now
    except (OverflowError, ValueError):
        raise ValueError("Use a valid end time with an offset, e.g. 2026-01-02T00:00:00Z.") from None


def audit(args):
    sample = args.command == "demo"
    only = args.command == "triggers"
    trigger = TriggerAudit()
    sig = Signals(replay=4 if sample else getattr(args, "replay", 0), tokens=getattr(args, "tokens", False))
    if sig.tokens:
        bench.measure("check", True)

    def observe(*event):
        trigger.observe(*event)
        if not only:
            sig.observe(*event)

    if sample:
        start, end = demo.END - timedelta(days=1), demo.END
        usage = ledger.audit_sample(demo.records(), start, end, observe)
    else:
        start, end = window(args.end, args.days)
        if args.start:
            start = window(args.start, 0)[1]
            if start >= end:
                raise ValueError("Choose a start earlier than the end.")
        home = (args.home or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")).expanduser()
        if str(home).startswith(("\\\\", "//")) or not home.is_dir():
            raise ValueError("Specify an existing, local Codex home with --home.")
        usage = ledger.audit(home, start, end, observe)
        if not usage["files"]:
            raise ValueError("No local session files found. Point --home at the parent of sessions/.")
    result = dict(source="synthetic" if sample else "local", start=start.isoformat(), end=end.isoformat(),
                  usage=usage, triggers=trigger.result())
    if not only:
        result.update(sig.result())
    if sample:
        result["benchmark"] = bench.run(tokens=args.tokens)
    if getattr(args, "stage", None):
        result["staging"] = stage([c["skill"] for c in result["candidates"]], args.stage)
    return result


def stage(skills, dest):
    if not all(bench.run(recipe=skill)["ok"] for skill in skills):
        raise ValueError("A bundled check failed. No skills staged.")
    return bundle.deliver(skills, dest, apply=True)


def run(args):
    command = args.command
    if command == "bench":
        return bench.run(args.skill, args.tokens)
    if command in ("demo", "audit", "triggers"):
        return audit(args)
    names = list(dict.fromkeys(args.skills or ([bundle.SELF] if command == "install" else SKILLS)))
    allowed = (*SKILLS, bundle.SELF) if command == "install" else SKILLS
    if any(n not in allowed for n in names):
        raise ValueError("Unknown skill. Run this command with --help for the available names.")
    if command == "rules":
        return bundle.rules(names, args.lang)
    if command == "stage":
        return stage(names, args.out)
    if args.apply and not all(bench.run(n)["ok"] for n in names if n != bundle.SELF):
        raise ValueError("A bundled check failed. Installation cancelled.")
    return bundle.deliver(names, args.dest or bundle.default_dest(), apply=args.apply,
                          check_existing=args.dest is None)


def fmt_compare(r):
    b, a = r["before"], r["after"]
    change = f"{(a-b)/b:+.1%}" if b else "n/a"
    return f"{b:>8,} -> {a:>7,}  {change:>8}"


def benchmark(result):
    print(f"\nSYNTHETIC REPLAY  /  {result['unit']} incl. instructions and calls")
    for row in result["cases"]:
        print(f"  {row['case']:<25} {fmt_compare(row)}  {'PASS' if row['ok'] else 'FAIL'}")
    print("  PASS checks the answer. A positive change means more text.")


def describe(data, command):
    if command == "bench":
        return benchmark(data)
    if "action" in data:
        print(f"{data['action'].upper()}  /  " + ", ".join(data["skills"]))
        if data["action"] == "preview":
            print("  No files written. Review the sources, then add --apply to install.")
        return
    u = data["usage"]
    print(f"CODEX SKILL REPLAY  /  {data['source'].upper()}")
    print(f"  {data['start']} to {data['end']} (exclusive)")
    print(f"  Files {u['files']:,}   Active threads {u['threads']:,}   Responses {u['responses']:,}")
    if u["issues"]:
        print("  COVERAGE FLAGS  " + json.dumps(u["issues"], sort_keys=True))
    if u.get("valid_files") == 0:
        print("  No readable session headers. Usage and activation totals are unavailable.")
        return
    if command != "triggers":
        print(f"\nTOKENS  /  {u['total_tokens']:,} total, including {u['cached_input_tokens']:,} cached input")
        print(f"  {u['uncached_input_tokens']:,} uncached input + {u['output_tokens']:,} output")
        print("\nTOOL RETURNS                 calls      chars   repeated chars")
        for label, c in data["operations"].items():
            print(f"  {label:<22} {c['calls']:>9,} {c['chars']:>10,} {c['duplicate_chars']:>15,}")
        if any(data["pairing"].values()):
            print("  PAIRING FLAGS  " + json.dumps(data["pairing"], sort_keys=True))
        p = data["prompts"]
        print(f"\nPROMPTS  /  {p['messages']} messages, {p['duplicates']} repeats, "
              f"{p['short_optimization_no_check']} short optimization prompts without a check")
        for tip in data["suggestions"]:
            print("  " + tip)
        print("\nCANDIDATES  /  review before installing")
        for c in data["candidates"]:
            print(f"  {c['skill']:<22} {c['count']:>5,}  {c['reason']}")
        if not data["candidates"]:
            print("  No bundled recipe crossed its threshold.")
        r = data["replay"]
        if r["cases"]:
            print(f"\nLOOKUP REPLAY  /  {r['passed']}/{r['cases']} correct ({r['unit']}) {fmt_compare(r)}")
    print("\nACTIVATION EVIDENCE         read   run   confirmed   explicit   implicit*   unknown")
    for n, v in data["triggers"]["skills"].items():
        print(f"  {n:<23} {v['loaded']:>5} {v['invoked']:>5} {v['confirmed']:>11} "
              f"{v['explicit_confirmed']:>10} {v['unprompted_confirmed']:>11} {v['unknown_confirmed']:>9}")
    print("  * No explicit skill mention observed in a known user request.")
    if data.get("staging"):
        describe(data["staging"], "stage")
    if data.get("benchmark"):
        benchmark(data["benchmark"])
        print("\nDemo complete. No personal sessions read. No skills installed.")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = run(args)
        if isinstance(result, str):
            print(result)
        elif args.json:
            print(json.dumps(result, indent=2, ensure_ascii=True))
        else:
            describe(result, args.command)
        if isinstance(result, dict):
            if result.get("usage", {}).get("valid_files") == 0:
                return 2
            if not result.get("ok", True) or not result.get("benchmark", {}).get("ok", True):
                return 1
            r = result.get("replay", {})
            if r.get("passed") != r.get("cases"):
                return 1
        return 0
    except ValueError as exc:
        # The observer, ledger and bench must never expose arbitrary log values.
        message = str(exc)
        if type(exc) is not ValueError or not message.startswith(
            ("Use ", "Choose ", "No ", "Specify ", "Unknown ", "A bundled", "The skill",
             "Refusing ", "Offline ", "Token ", "Optional ", "Set ", "Install ", "tiktoken")
        ) and not any(message.startswith(n + " already exists") for n in (*SKILLS, bundle.SELF)):
            message = "Invalid input. Check command arguments and availability of the offline tokenizer."
        print("Error: " + message, file=sys.stderr)
    except OSError:
        print("I/O error. Check local files and permissions. Inspect any partial installation.", file=sys.stderr)
    return 2
