from unittest.mock import Mock

import pytest

import commands as c


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(c.time, "time", lambda: now[0])
    return now


def feed(trigger, name, frames, ctrl, clock, step=0.05):
    for _ in range(frames):
        clock[0] += step
        trigger.update(name, ctrl)


def test_fires_once_after_hold(clock):
    trigger, ctrl = c.GestureTrigger(), Mock()
    hold = c.GESTURES["OK"]["hold"]
    feed(trigger, "OK", hold - 1, ctrl, clock)
    ctrl.toggle_pause.assert_not_called()
    feed(trigger, "OK", 50, ctrl, clock)
    ctrl.toggle_pause.assert_called_once()


def test_cooldown_blocks_quick_retrigger(clock):
    trigger, ctrl = c.GestureTrigger(), Mock()
    hold = c.GESTURES["OK"]["hold"]
    feed(trigger, "OK", hold, ctrl, clock, step=0.01)
    feed(trigger, None, 1, ctrl, clock, step=0.01)
    feed(trigger, "OK", hold, ctrl, clock, step=0.01)
    ctrl.toggle_pause.assert_called_once()


def test_volume_repeats_while_held(clock):
    trigger, ctrl = c.GestureTrigger(), Mock()
    feed(trigger, "UP", c.GESTURES["UP"]["hold"] + 20, ctrl, clock)
    assert ctrl.volume_up.call_count > 1
