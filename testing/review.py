"""Show the measurements in one recording:  python testing/review.py testing/data/FILE.json"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from commands import classify, hand_metrics, thumb_extension, pointing_angle

frames = json.loads(Path(sys.argv[1]).read_text())["frames"]
print("Detected as:", Counter(classify(f) for f in frames).most_common())

rows = [hand_metrics(f)[0] + [hand_metrics(f)[1], thumb_extension(f), pointing_angle(f)] for f in frames]
for name, values in zip(["index", "middle", "ring", "pinky", "gap", "thumb", "angle"], zip(*rows)):
    v = sorted(values)
    print(f"{name:7} min {v[0]:6.2f}  median {v[len(v) // 2]:6.2f}  max {v[-1]:6.2f}")
