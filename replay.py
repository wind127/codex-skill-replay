"""Run from a checkout or installed skill. Python 3.10+."""
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent / "skills" / "codex-skill-replay" / "scripts"))
    from replaylib.cli import main
    raise SystemExit(main())
