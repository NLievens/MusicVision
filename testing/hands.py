"""Synthetic hands in image pixel coordinates (y grows downwards)."""
import math

import commands as c

MCPS = [(-30, -95), (0, -100), (25, -95), (48, -85)]          # index .. pinky
STRAIGHT = [(-45, -185), (0, -195), (35, -185), (70, -170)]
FOLDED = [(-25, -85), (0, -90), (22, -85), (40, -75)]
THUMB_TUCKED = (-10, -60)
THUMB_OUT = (-110, -70)


def hand(straight=(), thumb=THUMB_TUCKED):
    """Build 21 landmarks. `straight` lists extended fingers (0 = index .. 3 = pinky)."""
    points = [(0, 0)] * 21                                     # unused joints stay at the wrist
    points[c.THUMB_MCP] = (-45, -40)
    points[c.THUMB_TIP] = thumb
    for i, (mcp, tip) in enumerate(zip(c.FINGER_MCPS, c.FINGER_TIPS)):
        points[mcp] = MCPS[i]
        points[tip] = STRAIGHT[i] if i in straight else FOLDED[i]
    return points


def rotate(points, degrees):
    """Rotate counter-clockwise as seen on screen, around the wrist."""
    a = math.radians(degrees)
    return [(x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)) for x, y in points]


def mirror(points):
    return [(-x, y) for x, y in points]


def ok_sign():
    points = hand(straight=(1, 2, 3), thumb=(-50, -120))
    points[c.INDEX_TIP] = (-50, -120)
    return points
