# Testing MusicVision

Run all commands from the **project root** (the folder with `requirements.txt`).

## 1. Set up the virtual environment (once)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # Command Prompt: .venv\Scripts\activate.bat
pip install -r requirements.txt -r requirements-dev.txt
```

On macOS or Linux, use `python3 -m venv .venv` and `source .venv/bin/activate`.

In every new terminal, run the activate line again.

## 2. Run the tests

```powershell
pytest
```

## 3. Record gestures

Each command records one gesture. Get your hand into position within about 3 seconds, then hold the gesture until the window closes. Show one hand only. Press `q` in the camera window to cancel.

```powershell
python testing/record.py OK
python testing/record.py UP
python testing/record.py DOWN
python testing/record.py LEFT
python testing/record.py RIGHT
python testing/record.py THUMB LEFT
python testing/record.py THUMB RIGHT
python testing/record.py PEACE
python testing/record.py ROCK
python testing/record.py PINKY
python testing/record.py NONE
```

For `NONE`, move your hand through relaxed and half-formed poses that should not trigger anything.

Recordings are saved in `testing/data/`.

## 4. Check how well gestures are recognised

```powershell
python testing/tune.py
```

The percentage is the share of frames recognised as the recorded label.

| Score | Meaning |
|---|---|
| 90% or higher | Passes the test |
| Below 90% | Fails |

For `NONE`, it is the share of frames where nothing was detected, so higher is still better.

## 5. Find out why a recording fails

Use the name of your own recording:

```powershell
python testing/review.py testing/data/PEACE_1797979054.json
```

It shows what the frames were detected as, and the hand measurements to compare with the thresholds at the top of `src/commands.py`.

## 6. Tune a threshold

Try a range of values, given as start, stop and step:

```powershell
python testing/tune.py CURLED 1.1 1.5 0.05
```

This only reports scores. To apply a value, change it in `src/commands.py`, then run `pytest` again.
