"""Double-click launcher (pythonw, no console window)."""
import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.join(_ROOT, "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from openscreentime.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
