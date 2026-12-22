"""
Record hand landmarks for one gesture:  python testing/record.py PEACE
Use NONE for poses that must not trigger anything.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import cv2

from commands import GESTURES
from tracking import HandTracker

COUNTDOWN = 3       # seconds to get into position
FRAMES = 60


class Recorder(HandTracker):
    """Collects landmarks and never runs any command."""

    points = None

    def _process_hand(self, frame, hand_idx, points):
        for p in points:
            cv2.circle(frame, p, 4, (0, 255, 0), -1)
        if hand_idx == 0:
            self.points = points


def main():
    label = " ".join(sys.argv[1:]).upper()
    if label != "NONE" and label not in GESTURES:
        sys.exit(f"Label must be NONE or one of: {', '.join(GESTURES)}")

    frames = []
    print(f"Show {label} with ONE hand. Recording starts in {COUNTDOWN} s, 'q' cancels.")
    with Recorder(ROOT / "models" / "hand_landmarker.task", ctrl=None, show_debug=False) as tracker:
        begin = time.time() + COUNTDOWN
        while tracker.alive and len(frames) < FRAMES:
            tracker.points = None
            tracker.step()
            if time.time() >= begin and tracker.points:
                frames.append(tracker.points)

    if len(frames) < FRAMES:
        sys.exit("Cancelled, nothing saved.")
    out = Path(__file__).resolve().parent / "data" / f"{label.replace(' ', '_')}_{int(time.time())}.json"
    out.write_text(json.dumps({"label": label, "frames": frames}))
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
