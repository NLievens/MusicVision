"""Load landmark recordings made with testing/record.py."""
import json
from pathlib import Path

from commands import classify

DATA = Path(__file__).parent / "data"


def load():
    return [(p.stem, json.loads(p.read_text())) for p in sorted(DATA.glob("*.json"))]


def accuracy(recording):
    """Fraction of frames classified as the recorded label."""
    expected = None if recording["label"] == "NONE" else recording["label"]
    frames = recording["frames"]
    return sum(classify(f) == expected for f in frames) / len(frames)
