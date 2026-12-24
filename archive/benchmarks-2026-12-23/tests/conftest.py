"""pytest setup for benchmarks: makes the module's files importable (`import common`, `import semi_prices`, ...)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
