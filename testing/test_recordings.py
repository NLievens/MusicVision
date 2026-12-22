import pytest

from recordings import accuracy, load

MIN_ACCURACY = 0.9
RECORDINGS = load()


@pytest.mark.parametrize("recording", [r for _, r in RECORDINGS], ids=[n for n, _ in RECORDINGS])
def test_recording(recording):
    assert accuracy(recording) >= MIN_ACCURACY
