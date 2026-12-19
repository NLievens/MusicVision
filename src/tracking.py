"""
Webcam hand tracking for the music player, wrapped as a class so the main
loop can drive it.

HandTracker opens the camera, mirrors each frame and detects up to two hands
with the MediaPipe Hand Landmarker. For every hand it draws the landmarks, a
motion trail and the detected gesture name on the camera window, classifies
the pose with commands.classify() and lets a per-hand GestureTrigger run the
matching command on the controller. Live finger measurements can be shown to
help tune the gesture thresholds. Press 'q' in the camera window to stop.

Gestures are recognised per hand, so two hands can give commands independently.
The camera window shows the landmarks, the gesture name and (optionally) debug
measurements, and 'q' closes it. Closing the camera or failing to read a
frame sets tracker.alive to False so the main loop can end.

Usage:
    with HandTracker(MODEL_PATH_HAND, ctrl) as tracker:
        while tracker.alive and ctrl.running:
            tracker.step()      # Process one camera frame
"""

# External Imports
import time
from collections import deque

import cv2
import mediapipe as mp

# Internal Imports
from commands import classify, GestureTrigger, debug_text


WINDOW_NAME = "MediaPipe Hand Motion Tracking"
NUM_HANDS = 2


class HandTracker:
    def __init__(self, model_path, ctrl, camera_index=0, show_debug=True, show_window=True):
        self.ctrl = ctrl
        self.show_debug = show_debug
        self.show_window = show_window
        self.alive = True

        # MediaPipe setup
        options = mp.tasks.vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_hands=NUM_HANDS,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self.landmarker = mp.tasks.vision.HandLandmarker.create_from_options(options)
        self.connections = mp.tasks.vision.HandLandmarksConnections.HAND_CONNECTIONS

        # Per-hand state
        self.trails = {i: deque(maxlen=50) for i in range(NUM_HANDS)}
        self.triggers = {i: GestureTrigger() for i in range(NUM_HANDS)}

        # Camera
        self.cap = cv2.VideoCapture(camera_index)
        self.start_time = time.time()

    # ------------------------------------------------------------------
    # Context manager so the camera/window always get cleaned up
    # ------------------------------------------------------------------

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.alive = False
        self.landmarker.close()
        self.cap.release()
        cv2.destroyAllWindows()

    # ------------------------------------------------------------------
    # One iteration of the old `while cap.isOpened()` loop
    # ------------------------------------------------------------------

    def step(self):
        """Process one camera frame. Returns a list of gesture names that fired."""
        fired = []

        if not self.cap.isOpened():
            self.alive = False
            return fired

        success, frame = self.cap.read()
        if not success:
            self.alive = False
            return fired

        frame = cv2.flip(frame, 1)  # mirror
        height, width, _ = frame.shape

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        timestamp = int((time.time() - self.start_time) * 1000)  # must increase
        results = self.landmarker.detect_for_video(mp_image, timestamp)

        hands = results.hand_landmarks or []

        # Reset triggers for hands that are not visible. This runs even when
        # NO hands are detected (in the original it sat inside `if hands:`,
        # so a hand leaving the frame never reset its trigger).
        for idx in range(len(hands), NUM_HANDS):
            self.triggers[idx].update(None, self.ctrl)
            self.trails[idx].clear()

        for hand_idx, hand_landmarks in enumerate(hands):
            points = [(int(l.x * width), int(l.y * height)) for l in hand_landmarks]

            gesture = self._process_hand(frame, hand_idx, points)
            if gesture:
                fired.append(gesture)

        if self.show_window:
            cv2.imshow(WINDOW_NAME, frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                self.alive = False

        return fired

    # ------------------------------------------------------------------
    # Per-hand work: draw, classify, update trigger
    # ------------------------------------------------------------------

    def _process_hand(self, frame, hand_idx, points):
        # Landmarks + connections
        for x, y in points:
            cv2.circle(frame, (x, y), 4, (0, 255, 0), -1)
        for c in self.connections:
            cv2.line(frame, points[c.start], points[c.end], (255, 0, 255), 2)

        # Hand centre + trail
        cx = int(sum(p[0] for p in points) / len(points))
        cy = int(sum(p[1] for p in points) / len(points))
        self.trails[hand_idx].append((cx, cy))
        cv2.circle(frame, (cx, cy), 8, (0, 0, 255), -1)

        trail = list(self.trails[hand_idx])
        for i in range(1, len(trail)):
            cv2.line(frame, trail[i - 1], trail[i], (255, 255, 0), 2)

        cv2.putText(frame, f"Hand {hand_idx + 1}", (cx + 10, cy - 10),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)

        # Classify
        name = classify(points)
        # ASSUMPTION: update() returns the gesture name when the trigger
        # fires (held long enough / cooldown passed), otherwise None.
        fired = self.triggers[hand_idx].update(name, self.ctrl)

        if name:
            cv2.putText(frame, name, (cx + 10, cy + 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)

        if self.show_debug:
            for i, line in enumerate(debug_text(points)):
                cv2.putText(frame, line, (10, 30 + 25 * i + 60 * hand_idx),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

        return fired