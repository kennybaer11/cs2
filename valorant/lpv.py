"""cs2.liquipedia pointed at the Valorant wiki, with its own cache."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from cs2 import liquipedia as lp  # noqa: E402

lp.API = "https://liquipedia.net/valorant/api.php"
lp.CACHE = ROOT / "cache" / "valorant"
