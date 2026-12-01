import os
import sys

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (KIT, os.path.join(KIT, "gate1"), os.path.join(KIT, "gate2")):
    if p not in sys.path:
        sys.path.insert(0, p)
