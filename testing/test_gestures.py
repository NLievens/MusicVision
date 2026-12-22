import pytest

from commands import classify
from hands import THUMB_OUT, hand, mirror, ok_sign, rotate


@pytest.mark.parametrize("points, expected", [
    (ok_sign(), "OK"),
    (hand(straight=(0,)), "UP"),
    (rotate(hand(straight=(0,)), 180), "DOWN"),
    (rotate(hand(straight=(0,)), 90), "LEFT"),
    (rotate(hand(straight=(0,)), -90), "RIGHT"),
    (hand(thumb=THUMB_OUT), "THUMB LEFT"),
    (mirror(hand(thumb=THUMB_OUT)), "THUMB RIGHT"),
    (hand(straight=(0, 1)), "PEACE"),
    (hand(straight=(0, 3)), "ROCK"),
    (hand(straight=(3,)), "PINKY"),
    (hand(), None),                                  # plain fist
    (hand(straight=(0, 1, 2, 3)), None),             # flat hand
])
def test_classify(points, expected):
    assert classify(points) == expected


@pytest.mark.parametrize("scale", [0.5, 3])
def test_classify_ignores_hand_size_and_position(scale):
    points = [(x * scale + 400, y * scale + 300) for x, y in hand(straight=(0, 1))]
    assert classify(points) == "PEACE"
