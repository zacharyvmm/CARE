"""Makes `judge` (and the sibling baseline `repro`) importable when pytest runs from any directory."""
import os
import sys

EXPERIMENT = os.path.dirname(os.path.abspath(__file__))
BASELINE = os.path.abspath(os.path.join(EXPERIMENT, "..", "baseline_reproduction"))
for path in (EXPERIMENT, BASELINE):
    if path not in sys.path:
        sys.path.insert(0, path)
