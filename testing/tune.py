"""
Score the recordings, or try a range of values for one threshold:
    python testing/tune.py
    python testing/tune.py CURLED 1.1 1.5 0.05
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "testing")]

import commands
from recordings import accuracy, load


def main():
    recordings = load()
    if not recordings:
        sys.exit("No recordings yet. Make some with testing/record.py.")

    if len(sys.argv) == 1:
        for name, r in recordings:
            print(f"{accuracy(r):6.1%}  {name}")
        return

    if len(sys.argv) != 5 or not isinstance(getattr(commands, sys.argv[1], None), (int, float)):
        sys.exit("Usage: tune.py [THRESHOLD START STOP STEP]")
    name = sys.argv[1]
    start, stop, step = map(float, sys.argv[2:])

    current = getattr(commands, name)
    print(f"{name} is currently {current}")
    for i in range(round((stop - start) / step) + 1):
        setattr(commands, name, start + i * step)
        scores = [accuracy(r) for _, r in recordings]
        print(f"{start + i * step:8.3f}  mean {sum(scores) / len(scores):6.1%}  worst {min(scores):6.1%}")


if __name__ == "__main__":
    main()
