# MusicVision
 
Control your music with hand gestures. A Python music player that watches your webcam with [MediaPipe](https://developers.google.com/mediapipe) hand tracking, so you can pause, skip, change the volume and more without touching anything.
 
<p align="center">
  <img src="docs/screenshot.png" alt="The now-playing screen" width="480">
</p>
 
## Features
 
- **Gesture control** for play/pause, next/previous, volume, playback mode, loop and quit
- **Now-playing screen** (pygame) with title, artist, progress bar, volume, current mode and short on-screen notices for every command
- **Four playback modes:** shuffle, alphabetical by title, alphabetical by artist and chronological (oldest first, tracks without a year last)
- **Repeat-one toggle** that works independently of the playback mode
- **Music library scanner** that reads title, artist, year and genre from the file tags, falls back to the filename, and only re-reads files that changed
- **Automatic `.m4a` conversion** to MP3 so every file in your library is playable
- Works with **MP3, FLAC, OGG, WAV and Opus** (and M4A through conversion)
 
## Gestures
 
Hold a gesture for a moment before it triggers. This prevents accidental commands.
 
| Gesture | Action | Notes |
|---|---|---|
| OK sign (thumb and index touching, other fingers straight) | Play / pause | |
| Index finger pointing **up** | Volume up | Repeats while held |
| Index finger pointing **down** | Volume down | Repeats while held |
| Index finger pointing **right** | Next track | |
| Index finger pointing **left** | Previous track | |
| Flat hand, fingers pointing **left or right** | Cycle playback mode | |
| Pinky finger only | Toggle loop (repeat the current track) | |
| Peace sign pointing **left or right** | Toggle selection mode | Work in progress, see [Status](#status) |
| Peace sign pointing **up** | Quit | |
 
The camera window also shows the detected gesture next to each hand, along with live finger measurements that are useful when tuning (see [Customising](#customising)).
 
## Requirements
 
- **Python 3.10 or newer**
- A **webcam**
- **Audio output** (speakers or headphones)
 
The hand-tracking model (`models/hand_landmarker.task`) is included in the repository, so there is nothing extra to download.
 
## Installation
 
```bash
git clone https://github.com/NLievens/MusicVision.git
cd MusicVision
 
# Recommended: use a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
 
pip install -r requirements.txt
```
 
`requirements.txt` includes `imageio-ffmpeg`, which bundles an ffmpeg binary. If ffmpeg is already installed on your system, that one is used instead.
 
## Usage
 
**1. Add your music.** Create a `library` folder in the project root and copy your music into it. Subfolders are scanned too. The folder is git-ignored, so your music never ends up in the repository.
 
```
MusicVision/
└── library/
    ├── Lover, You Should've Come Over - Jeff Buckley.mp3
    └── ...
```
 
**2. Build the library index.**
 
```bash
python src/main.py --update
```
 
This converts any `.m4a` files to MP3, reads the metadata of every track and saves it to `library/library.json`. Run it again whenever you add or remove music. Unchanged files are skipped, so repeat scans are fast.
 
**3. Start the player.**
 
```bash
python src/main.py --run
```
 
Playback starts in shuffle mode. Stand in front of the camera and use the gestures above. To quit, make the peace sign pointing up, press `q` in the camera window, close the player window, or press `Ctrl+C` in the terminal.
 
You can combine both steps: `python src/main.py --update --run`.
 
## The music library
 
- **Filenames:** if a file has no title or artist tags, the player reads them from the filename, which should look like `Title - Artist.mp3`.
- **Tags read:** title, artist, year, genre (the first genre if there are several) and duration. The year comes from the `date` tag, or `originaldate` if that is missing.
- **Chronological mode** sorts by year, oldest first. Tracks without a year are played last.
- **M4A files** can't be played by pygame, so `--update` converts each one to an MP3 with the same name and tags. **After a successful conversion the original `.m4a` is deleted.** To keep the originals, set `DELETE_ORIGINAL = False` in `src/library.py`.
- **Missing files:** tracks listed in `library.json` whose files no longer exist are skipped with a warning. Run `--update` to clean the index.
 
## Customising
 
**Gesture thresholds.** Gestures are recognised from finger measurements that are normalised by hand size. If a gesture is triggered too easily, or not at all, adjust the constants at the top of `src/commands.py` (`EXTENDED`, `CURLED`, `OK_PINCH_MAX`, `DIRECTION_TOLERANCE`, ...) while watching the `curls`, `gap` and `angle` values shown in the camera window.
 
**Adding a gesture.** Write a detector and register it with the `gesture` decorator in `src/commands.py`:
 
```python
def cmd_my_command(ctrl):
    ctrl.some_controller_method()
 
@gesture("MY GESTURE", command=cmd_my_command, hold=15)
def is_my_gesture(points):
    curls, _ = hand_metrics(points)
    return all(c < FIST_MAX for c in curls)        # example: a closed fist
```
 
Gestures are checked in the order they are registered, and the first match wins. `hold` is the number of consecutive frames needed, and `repeat=True` keeps firing the command while the gesture is held.
 
**Adding a playback mode.** Add an entry to `PLAY_MODES` in `src/player.py`. It is a function that takes a list of tracks and returns them in the order they should play, and it automatically becomes part of the mode cycle.
 
**Screen.** Colours, size and timing (`LOGICAL_SIZE`, `UI_FPS`, `NOTICE_SECONDS`, ...) are constants at the top of `src/display.py`. To use a custom font, put a `font.ttf` in an `assets/` folder in the project root. Without it, pygame's built-in font is used.
 
## Project structure
 
```
MusicVision/
├── src/
│   ├── main.py        # Entry point, command-line arguments and the Controller
│   ├── tracking.py    # Webcam capture and MediaPipe hand tracking
│   ├── commands.py    # Gesture detection and the gesture-to-command registry
│   ├── player.py      # Track data, playback queue and modes, pygame audio player
│   ├── library.py     # Library scan, tag reading and M4A to MP3 conversion
│   └── display.py     # The now-playing screen
├── models/
│   └── hand_landmarker.task
├── requirements.txt
└── LICENSE
```
 
The `Controller` in `main.py` is the link between the parts: gestures in `commands.py` call its methods, and the screen in `display.py` reads its state.
 
## Troubleshooting
 
- **`pygame.error: XMP: Unrecognized file format`:** pygame can't decode that file (usually `.m4a`). Run `python src/main.py --update` so it is converted to MP3.
- **The camera doesn't open or the window stays black:** the player uses the first camera (index 0). If you have more than one, pass a different `camera_index` to `HandTracker` in `src/main.py`.
- **Gestures trigger too often, or never:** tune the thresholds as described under [Customising](#customising). Hand size, camera angle and lighting all matter.
- **`FileNotFoundError` for `library.json`:** you haven't built the library index yet. Run `python src/main.py --update` first.
- **"No playable tracks found":** the index exists but contains no tracks that still exist on disk. Check that your music is in the `library` folder and run `--update` again.
 
## Status
 
This is a work in progress. Currently in development:
 
- **Playlist selection mode:** the gestures toggle the mode and the screen shows a "Selection Mode: Active" notice, but playlists themselves aren't implemented yet.
- **Running on a Raspberry Pi** with a small screen, using a USB webcam.
 
## License
 
Released under the [MIT License](LICENSE).
    