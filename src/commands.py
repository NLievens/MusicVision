"""
Hand gesture recognition and command triggering for the music player.

Defines MediaPipe hand landmark indices, calculates geometric hand
measurements, and uses configurable thresholds to recognise gestures.
Detected gestures are associated with commands through a registration
system and triggered after a configurable hold duration and cooldown.

Gesture detection is based on normalised fingertip distances and finger
orientations, making it less sensitive to the apparent size of the hand.
Directions are angles in the coordinates of the mirrored camera image:
0° = right, 90° = up, 180° = left, 270° = down.

Registered gestures (checked in registration order, the first match wins):
    OK sign                        Pause / resume
    Index finger up / down         Volume up / down (repeats while held)
    Index finger left / right      Previous / next track
    Peace sign left / right        Toggle playlist selection mode
    Flat hand left / right         Cycle the playback mode
    Pinky finger only              Toggle loop
    Fist, thumb left / right       No command attached yet
    Rock sign (index and pinky)    No command attached yet
    Peace sign up                  Quit

The thresholds below can be adjusted to improve recognition reliability
for different hand sizes, camera positions, and gesture execution.
"""

# External Imports
import math
import time

# Debug Code
def debug_text(points):
    """Live values to display while tuning."""
    curls, gap = hand_metrics(points)
    return [
        "curls: " + " ".join(f"{c:.2f}" for c in curls),
        f"gap: {gap:.2f}  angle: {pointing_angle(points):.0f}  thumb: {thumb_extension(points):.2f} / {thumb_angle(points):.0f}",
    ]


# ---------------------------------------------------------------------------
# Landmark Indices
# ---------------------------------------------------------------------------

# MediaPipe Hand Landmark Indices
WRIST = 0
THUMB_MCP = 2                   # Thumb Base Joint
THUMB_TIP = 4
INDEX_MCP = 5                   # Index Finger Knuckle
INDEX_TIP = 8
MIDDLE_MCP = 9                  # Middle Finger Knuckle
MIDDLE_TIP = 12
RING_MCP = 13                   # Ring Finger Knuckle
RING_TIP = 16
PINKY_MCP = 17                   # Pinky Knuckle
PINKY_TIP = 20

# Fingertips In Index, Middle, Ring, Pinky Order
FINGER_TIPS = [INDEX_TIP, MIDDLE_TIP, RING_TIP, PINKY_TIP]
FINGER_MCPS = [INDEX_MCP, MIDDLE_MCP, RING_MCP, PINKY_MCP]


# ---------------------------------------------------------------------------
# Tunable Thresholds
# ---------------------------------------------------------------------------

# Finger Extension: Fingertip-to-Wrist Distance / Hand Size
EXTENDED = 1.6                 # Minimum ratio for a finger to count as extended
CURLED = 1.3                   # Maximum ratio for a finger to count as folded
FIST_MAX = 1.0                 # Maximum ratio for a tightly closed fist

# Pinch Detection: Thumb-Index Distance / Hand Size
OK_PINCH_MAX = 0.3             # Maximum gap for the thumb and index finger to form an OK sign

# Peace Sign: Index-Middle Fingertip Distance / Hand Size
PEACE_SPREAD_MIN = 0.25        # Minimum separation to distinguish a V from two closed fingers

# C-Gesture Detection
C_CURL_RANGE = (1.1, 1.6)      # Accepted finger extension range for the C-shaped gesture
C_GAP_RANGE = (0.4, 1.2)       # Accepted thumb-index separation range for the C-shaped gesture

# Thumb Gesture: Thumb Tip-to-Palm Centre Distance / Hand Size
THUMB_OUT_MIN = 0.7            # Minimum ratio for the thumb to count as stuck out (a tucked thumb is far lower)

# Direction Detection
DIRECTION_TOLERANCE = 35       # Maximum angular deviation from the target direction [degrees]

# Gesture Trigger Timing
HOLD_FRAMES = 8                # Consecutive frames required to recognise a gesture
COOLDOWN_SECONDS = 1.0         # Minimum interval between one-shot command executions [s]
REPEAT_SECONDS = 0.2           # Minimum interval between repeated command executions [s]


# ---------------------------------------------------------------------------
# Calculation Functions 
# ---------------------------------------------------------------------------

# Hand Measurements
def dist(a, b, tolerance=1e-8):
    """Calculate the Euclidean distance between two 2D points."""
    return math.hypot(a[0] - b[0], a[1] - b[1]) + tolerance

def hand_metrics(points):
    """
    Calculate normalised finger extension and thumb-index separation.

    Finger extension is measured as the distance from each fingertip to the
    wrist, normalised by the wrist-to-middle-knuckle distance. This makes
    the measurements less sensitive to the apparent size of the hand.

    Args:
        points: Detected hand landmark positions.

    Returns:
        tuple: Finger extension values and the normalised thumb-index gap.
    """

    # Use hand size as a reference to make measurements scale-independent
    hand_size = dist(points[WRIST], points[MIDDLE_MCP])

    # Measure how extended each finger is relative to the wrist
    curls = [dist(points[t], points[WRIST]) / hand_size for t in FINGER_TIPS]

    # Measure the separation between the thumb and index fingertip.
    pinch_gap = dist(points[THUMB_TIP], points[INDEX_TIP]) / hand_size

    return curls, pinch_gap

def thumb_extension(points):
    """
    Calculate how far the thumb sticks out, normalised by hand size.

    Measured as the distance from the thumb tip to the centre of the palm
    (the average of the wrist and the four finger knuckles). A thumb folded
    across the fist gives a small value and a thumb held out to the side
    gives a large one, whichever side it points to.
    """

    hand_size = dist(points[WRIST], points[MIDDLE_MCP])

    palm = [points[i] for i in (WRIST, *FINGER_MCPS)]
    centre = (sum(p[0] for p in palm) / len(palm), sum(p[1] for p in palm) / len(palm))

    return dist(points[THUMB_TIP], centre) / hand_size


# Angle Measurements
def pointing_angle(points):
    """
    Calculate the direction of the index finger in screen coordinates.

    Uses the vector from the index knuckle to the fingertip. Angles are measured
    counter-clockwise, with 0° = right, 90° = up, 180° = left, 270° = down.
    """

    # Define Directions
    dx = points[INDEX_TIP][0] - points[INDEX_MCP][0]
    dy = points[INDEX_TIP][1] - points[INDEX_MCP][1]

    # Make dy negative since image coordinates increase downwards
    return math.degrees(math.atan2(-dy, dx)) % 360

def angle_diff(a, b):
    """Calculate the smallest absolute angular difference between two angles."""
    return abs((a - b + 180) % 360 - 180)

def v_angle(points):
    """
    Calculate the direction of a V-shaped hand gesture.

    Uses the vector from the midpoint of the index and middle knuckles
    to the midpoint of their fingertips. Uses the same angle convention
    as pointing_angle(): 0° = right, 90° = up, 180° = left, 270° = down.
    """

    # Calculate the midpoint between the two finger knuckles.
    base_x = (points[INDEX_MCP][0] + points[MIDDLE_MCP][0]) / 2
    base_y = (points[INDEX_MCP][1] + points[MIDDLE_MCP][1]) / 2

    # Calculate the midpoint between the two fingertips.
    tip_x = (points[INDEX_TIP][0] + points[MIDDLE_TIP][0]) / 2
    tip_y = (points[INDEX_TIP][1] + points[MIDDLE_TIP][1]) / 2

    # Determine the direction from the knuckle midpoint to the fingertip midpoint.
    return math.degrees(math.atan2(-(tip_y - base_y), tip_x - base_x)) % 360

def fingers_angle(points):
    """
    Calculate the direction of the four fingers together.

    Uses the vector from the average of the four finger knuckles to the
    average of the four fingertips. Uses the same angle convention as
    pointing_angle(): 0° = right, 90° = up, 180° = left, 270° = down.
    """

    # Calculate The Average Knuckle Position
    base_x = sum(points[i][0] for i in FINGER_MCPS) / len(FINGER_MCPS)
    base_y = sum(points[i][1] for i in FINGER_MCPS) / len(FINGER_MCPS)

    # Calculate The Average Fingertip Position
    tip_x = sum(points[i][0] for i in FINGER_TIPS) / len(FINGER_TIPS)
    tip_y = sum(points[i][1] for i in FINGER_TIPS) / len(FINGER_TIPS)

    # Determine The Direction From The Knuckles To The Fingertips
    return math.degrees(math.atan2(-(tip_y - base_y), tip_x - base_x)) % 360

def thumb_angle(points):
    """
    Calculate the direction of the thumb in screen coordinates.

    Uses the vector from the thumb base joint to the thumb tip. Uses the
    same angle convention as pointing_angle(): 0° = right, 90° = up,
    180° = left, 270° = down.
    """

    dx = points[THUMB_TIP][0] - points[THUMB_MCP][0]
    dy = points[THUMB_TIP][1] - points[THUMB_MCP][1]

    return math.degrees(math.atan2(-dy, dx)) % 360

def horns_angle(points):
    """
    Calculate the direction of the index and pinky fingers together.

    Uses the vector from the midpoint of the index and pinky knuckles to the
    midpoint of their fingertips. Uses the same angle convention as
    pointing_angle(): 0° = right, 90° = up, 180° = left, 270° = down.
    """

    base_x = (points[INDEX_MCP][0] + points[PINKY_MCP][0]) / 2
    base_y = (points[INDEX_MCP][1] + points[PINKY_MCP][1]) / 2

    tip_x = (points[INDEX_TIP][0] + points[PINKY_TIP][0]) / 2
    tip_y = (points[INDEX_TIP][1] + points[PINKY_TIP][1]) / 2

    return math.degrees(math.atan2(-(tip_y - base_y), tip_x - base_x)) % 360


# Gesture Detection
def is_pointing(points):
    """
    Check whether the index finger is extended while the other fingers are folded.

    The thumb is ignored. Finger extension is determined using the
    thresholds defined by EXTENDED and CURLED.
    """

    curls, _ = hand_metrics(points)

    return curls[0] > EXTENDED and all(c < CURLED for c in curls[1:])

def points_toward(points, target_angle):
    """Check whether the hand is pointing within tolerance of a target direction"""
    return (is_pointing(points) and angle_diff(pointing_angle(points), target_angle) < DIRECTION_TOLERANCE)

def thumb_toward(points, target_angle):
    """
    Check whether a fist has its thumb stuck out toward a target direction.

    All four fingers must be folded and the thumb must be extended, so a
    plain fist (thumb tucked in) and a flat or pointing hand do not match.
    """

    curls, _ = hand_metrics(points)

    return (
        all(c < CURLED for c in curls)                                  # four fingers folded
        and thumb_extension(points) > THUMB_OUT_MIN                     # thumb stuck out
        and angle_diff(thumb_angle(points), target_angle) < DIRECTION_TOLERANCE
    )


# ---------------------------------------------------------------------------
# Gesture Registry
# ---------------------------------------------------------------------------

# Initialise Gestures Registry
GESTURES = {}

def gesture(name, command=None, hold=None, repeat=False):
    """
    Register a gesture detector and its associated command.

    Returns a decorator that stores the detection function and its
    configuration in GESTURES. The detector can then be used by
    classify() to identify gestures.

    Args:
        name (str): Unique name identifying the gesture.
        command (callable | None): Optional command executed when the
            gesture is triggered.
        hold (int | None): Number of consecutive frames required to
            trigger the gesture. Defaults to HOLD_FRAMES.
        repeat (bool): If True, repeatedly execute the command while
            the gesture remains detected.

    Returns:
        callable: Decorator that registers the gesture detector.
    """

    def decorator(detect_fn):
        # Store Detector And Configuration In Gesture Registry
        GESTURES[name] = {
            "detect": detect_fn,
            "command": command,
            "hold": HOLD_FRAMES if hold is None else hold,
            "repeat": repeat,
        }
        # Return Original Function To Preserve Its Behaviour
        return detect_fn
    
    return decorator


# ---------------------------------------------------------------------------
# Gesture Command Functions
# ---------------------------------------------------------------------------

# Pause Command
def cmd_ok(ctrl):
    ctrl.toggle_pause()


# Volume Commands
def cmd_up(ctrl):
    ctrl.volume_up()

def cmd_down(ctrl):
    ctrl.volume_down()


# Skip Commands
def cmd_left(ctrl):
    ctrl.prev()

def cmd_right(ctrl):
    ctrl.next()


# Playlist Selection Commands
def cmd_select_playlist(ctrl):
    ctrl.toggle_select_playlist()


# Mode Change Commands
def cmd_change_mode(ctrl):
    ctrl.change_mode()


# Loop Commands
def cmd_toggle_loop(ctrl):
    ctrl.toggle_loop()


# Quit Music Player Command
def cmd_peace(ctrl):
    ctrl.quit()


# ---------------------------------------------------------------------------
# Hand Gesture Definitions
# ---------------------------------------------------------------------------

# Pause Command
@gesture("OK", command=cmd_ok)
def is_ok(points):
    curls, gap = hand_metrics(points)
    return (
        gap < OK_PINCH_MAX                          # thumb and index tips touching
        and curls[0] < EXTENDED                     # index is bent into the loop, not straight
        and all(c > EXTENDED for c in curls[1:])    # middle, ring, pinky straight
    )


# Volume Commands
@gesture("UP", command=cmd_up, repeat=True, hold=20)
def is_forward(points):
    return points_toward(points, 90)

@gesture("DOWN", command=cmd_down, repeat=True, hold=20)
def is_backward(points):
    return points_toward(points, 270)


# Skip Commands
@gesture("LEFT", command=cmd_left, repeat=False, hold=10)
def is_left(points):
    return points_toward(points, 180)

@gesture("RIGHT", command=cmd_right, repeat=False, hold=10)
def is_right(points):
    return points_toward(points, 0)


# Playlist Selection Commands
@gesture("LT SDW PEACE", command=cmd_select_playlist, hold=15)
def is_peace(points):
    curls, _ = hand_metrics(points)
    hand_size = dist(points[WRIST], points[MIDDLE_MCP])
    spread = dist(points[INDEX_TIP], points[MIDDLE_TIP]) / hand_size

    return (
        curls[0] > EXTENDED and curls[1] > EXTENDED                     # index + middle straight
        and curls[2] < CURLED and curls[3] < CURLED                     # ring + pinky folded
        and spread > PEACE_SPREAD_MIN                                   # fingers apart, a real V
        and angle_diff(v_angle(points), 180) < DIRECTION_TOLERANCE      # pointing left
    )

@gesture("RT SDW PEACE", command=cmd_select_playlist, hold=15)
def is_peace(points):
    curls, _ = hand_metrics(points)
    hand_size = dist(points[WRIST], points[MIDDLE_MCP])
    spread = dist(points[INDEX_TIP], points[MIDDLE_TIP]) / hand_size

    return (
        curls[0] > EXTENDED and curls[1] > EXTENDED                     # index + middle straight
        and curls[2] < CURLED and curls[3] < CURLED                     # ring + pinky folded
        and spread > PEACE_SPREAD_MIN                                   # fingers apart, a real V
        and angle_diff(v_angle(points), 0) < DIRECTION_TOLERANCE        # pointing right
    )


# Mode Change Commands
@gesture("LT SDW FLAT", command=cmd_change_mode, hold=15)
def is_flat_right(points):
    curls, _ = hand_metrics(points)

    return (
        all(c > EXTENDED for c in curls)                                    # all four fingers straight
        and angle_diff(fingers_angle(points), 180) < DIRECTION_TOLERANCE    # pointing left
    )

@gesture("RT SDW FLAT", command=cmd_change_mode, hold=15)
def is_flat_right(points):
    curls, _ = hand_metrics(points)

    return (
        all(c > EXTENDED for c in curls)                                # all four fingers straight
        and angle_diff(fingers_angle(points), 0) < DIRECTION_TOLERANCE  # pointing right
    )


# Loop Commands
@gesture("PINKY", command=cmd_toggle_loop, hold=15)
def is_pinky(points):
    curls, _ = hand_metrics(points)
    return curls[3] > 1.4 and all(c < CURLED for c in curls[:3])


# Quit Music Player Command
@gesture("PEACE", command=cmd_peace, hold=20)
def is_peace(points):
    curls, _ = hand_metrics(points)
    hand_size = dist(points[WRIST], points[MIDDLE_MCP])
    spread = dist(points[INDEX_TIP], points[MIDDLE_TIP]) / hand_size

    return (
        curls[0] > EXTENDED and curls[1] > EXTENDED                     # index + middle straight
        and curls[2] < CURLED and curls[3] < CURLED                     # ring + pinky folded
        and spread > PEACE_SPREAD_MIN                                   # fingers apart, a real V
        and angle_diff(v_angle(points), 90) < DIRECTION_TOLERANCE       # pointing up
    )





# Thumb Commands (No Command Attached Yet -> The Name Is Only Shown On The Camera Window)
@gesture("THUMB LEFT", command=None, hold=15)
def is_thumb_left(points):
    return thumb_toward(points, 180)

@gesture("THUMB RIGHT", command=None, hold=15)
def is_thumb_right(points):
    return thumb_toward(points, 0)

# Rock Sign (No Command Attached Yet -> The Name Is Only Shown On The Camera Window)
@gesture("ROCK", command=None, hold=15)
def is_rock(points):
    curls, _ = hand_metrics(points)

    return (
        curls[0] > EXTENDED and curls[3] > EXTENDED                     # index + pinky straight
        and curls[1] < CURLED and curls[2] < CURLED                     # middle + ring folded
        and thumb_extension(points) < THUMB_OUT_MIN                     # thumb tucked in (not an "I love you" sign)
        and angle_diff(horns_angle(points), 90) < DIRECTION_TOLERANCE   # pointing up
    )







# ---------------------------------------------------------------------------
# Gesture Detection & Command Triggering
# ---------------------------------------------------------------------------

def classify(points):
    """
    Identify the gesture represented by the detected hand landmarks.

    Checks each gesture detector in GESTURES and returns the name of the
    first matching gesture.

    Args:
        points: Detected hand landmark positions.

    Returns:
        str | None: Name of the detected gesture, or None if no gesture matches.
    """

    # Check Each Gesture For A Match
    for name, entry in GESTURES.items():
        if entry["detect"](points):
            return name

    # Return None If No Gesture Matches
    return None

class GestureTrigger:
    """Track detected gestures and trigger their associated commands."""

    def __init__(self):
        """Initialise gesture tracking and command timing."""

        self.current = None         # Currently Detected Gesture
        self.count = 0              # Consecutive Frames With The Same Gesture
        self.last_fired = 0.0       # Time Of Last Executed Command [s]

    def update(self, name, ctrl=None):
        """
        Update the detected gesture and execute its associated command.

        Tracks consecutive detections to prevent accidental activation.
        Commands are triggered after the configured hold duration and
        subject to either a repeat interval or a cooldown period.

        Args:
            name (str | None): Currently detected gesture name.
            ctrl: Optional Controller Passed To The Gesture Command.

        Returns:
            None
        """

        # Update Consecutive Detection Count
        if name == self.current:
            self.count += 1
        else:
            self.current = name
            self.count = 1

        # Retrieve Gesture Configuration
        entry = GESTURES.get(name)

        # Skip Gestures Without An Associated Command
        if not entry or not entry["command"]:
            return

        # Retrieve Current Time For Command Timing
        now = time.time()

        # Determine Whether The Gesture Is Ready To Trigger
        if entry["repeat"]:
            # Repeating Commands Require A Hold And A Repeat Interval
            ready = (self.count >= entry["hold"] and now - self.last_fired > REPEAT_SECONDS)
        else:
            # Single Commands Trigger Once Per Hold And Cooldown Period
            ready = (self.count == entry["hold"] and now - self.last_fired > COOLDOWN_SECONDS)

        # Execute Command If All Trigger Conditions Are Met
        if ready:
            entry["command"](ctrl)
            self.last_fired = now

