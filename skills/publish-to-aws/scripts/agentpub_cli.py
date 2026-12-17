"""Run the sample's agentpub command line from the skill folder, wherever the skill is linked from.

  uv run --with pyyaml==6.0.5 python <this file> where                 print the sample repository's root
  uv run --with pyyaml==6.0.5 python <this file> inspect <project>     (and init, validate, stage: see agentpub.cli)
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]  # resolve() follows the symlink back into the repository clone
if not (REPO / "src" / "agentpub").is_dir():
    sys.exit("This skill must stay inside (or be symlinked from) a clone of sample-claude-agents-on-aws.")
if sys.argv[1:2] == ["where"]:
    print(REPO)
    sys.exit(0)
sys.path.insert(0, str(REPO / "src"))
from agentpub.cli import main  # noqa: E402

sys.exit(main())
