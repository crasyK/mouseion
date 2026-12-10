"""Write harness.yaml from harness-head.yaml and little-coder 1.20.0's AGENTS.md.

    python3 -I checks/build_yaml.py <AGENTS.md of the pinned package> [--check]

The prompt is AGENTS.md as `pi --system-prompt <file>` reads it, then pi's line "\\nCurrent working directory: <cwd>"
(the cwd as the standard host value ${CWD}); AGENTS.md has no "$", so nothing in it reads as a placeholder. With
--check the file on disk must equal what this writes (exit 1 otherwise).
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
agents = Path(sys.argv[1]).read_text()
assert agents.endswith("\n") and "\t" not in agents and "$" not in agents
lines = (agents + "\nCurrent working directory: ${CWD}").split("\n")
text = (HERE / "harness-head.yaml").read_text() + "prompt: |-\n" + "\n".join(("  " + l) if l else "" for l in lines) + "\n"
target = HERE.parent / "harness.yaml"
if "--check" in sys.argv:
    sys.exit(0 if target.read_text() == text else 1)
target.write_text(text)
