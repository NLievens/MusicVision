"""
Load a music library, manage track playback order, and control audio playback.

Provides a Track data structure, load_library() to read the tracks stored in
'library.json', a PlayQueue for organising tracks into playback modes, and a
Player interface for controlling audio through pygame.

PlayQueue can also switch to a different pool of tracks (the full library or a
playlist): immediately, or after the current song has finished. Volume is a
value between 0.0 and 1.0 that changes in steps of VOLUME_STEP.

The playback modes are defined in PLAY_MODES: shuffle, alphabetical by title,
alphabetical by artist and chronological (oldest first, unknown years last).
A new mode is added by adding an entry to that dictionary.
"""

# External Imports
import json
import random
import pygame
from pathlib import Path
from dataclasses import dataclass


# ---------------------------------------------------------------------------
# Read Music Library & Define Tracks
# ---------------------------------------------------------------------------

@dataclass
class Track:
    """Store the metadata and file path of an individual music track."""

    title: str                      # Song Title
    artist: str                     # Artist Name
    length: float                   # Song Duration [s]
    path: Path                      # Filesystem Path To Audio File
    year: int | None = None         # Release Year (None If Unknown)
    genre: str | None = None        # Genre (None If Unknown)

    @property
    def label(self) -> str:
        # Define track.label
        return f"{self.artist} - {self.title}"


def load_library(json_path: Path) -> list[Track]:
    """Load tracks from a JSON music library.

    Reads the metadata stored by music_library.py and creates a Track object
    for each entry. Entries whose audio files no longer exist are skipped.

    Args:
        json_path (Path): Path to the JSON music library.

    Returns:
        list[Track]: Loaded tracks with their metadata and file paths.
    """

    # Read JSON File
    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)

    tracks = []
    for path_str, info in data.items():
        # Keys Are Relative To The Library Folder
        path = json_path.parent / path_str

        # Skip File And Warn If Missing
        if not path.is_file():
            print(f"[warn] skipping missing file: {path}  (re-run the scan?)")
            continue

        # Convert The Year To An Int, Treating Anything Unusable As Unknown
        try:
            year = int(info.get("year"))
        except (TypeError, ValueError):
            year = None

        # Append File To Tracklist
        tracks.append(Track(
            title=info.get("title") or path.stem,
            artist=info.get("artist") or "Unknown",
            length=float(info.get("length_seconds", 0)),
            path=path,
            year=year,
            genre=info.get("genre")
        ))
    
    return tracks


# ---------------------------------------------------------------------------
# Define Music Playing Modes (Order The Tracks In A Specific Way) (Sort Modes Alphabetically!)
# ---------------------------------------------------------------------------

PLAY_MODES = {
    # Sort Alphabetically By Title First, Then By Artist
    "alph_title": lambda tracks: sorted(tracks, key=lambda t: (t.title.lower(), t.artist.lower())),

    # Sort Alphabetically By Artist First, Then By Title
    "alph_artist": lambda tracks: sorted(tracks, key=lambda t: (t.artist.lower(), t.title.lower())),

    # Sort Oldest To Newest By Year, With Unknown Years Last
    "chronological": lambda tracks: sorted(tracks, key=lambda t: (t.year is None, t.year or 0, t.title.lower(), t.artist.lower())),

    # Use A Random Sort To Shuffle
    "shuffle": lambda tracks: random.sample(tracks, len(tracks)),
}


# ---------------------------------------------------------------------------
# Define Music Queue
# ---------------------------------------------------------------------------

class PlayQueue:
    """Manage track ordering and navigation through a music library.

    Supports alphabetical ordering by title or artist, as well as shuffled
    playback. Automatically starts a new round when the current order ends.
    """

    def __init__(self, tracks: list[Track], mode: str = "shuffle"):
        self.library = tracks                       # Store Music Library
        self.mode = mode                            # Store Playback Mode
        self.order = PLAY_MODES[mode](tracks)       # Generate Playback Order From Mode
        self.index = 0                              # Start Playing At Start Of Order
        self._pending = None                        # Store Pending Track To Play Next

    @property
    def current(self) -> Track:
        # Return Current Track Selected By Queue Index
        return self.order[self.index]

    def next(self) -> Track:
        if self._pending is not None:
            self.library, self._pending = self._pending, None
            self.order = PLAY_MODES[self.mode](self.library)
            self.index = 0
            return self.current

        self.index += 1
        if self.index >= len(self.order):
            self._start_new_round()
        return self.current

    def prev(self) -> Track:
        # Move One Position Back In Playlist
        if self.index > 0:
            self.index -= 1
        
        return self.current

    def set_mode(self, mode: str) -> None:
        """Change the playback mode while preserving the current track.

        Reorders the library according to the selected mode and updates the
        queue index so playback can continue with the same track.

        Args:
            mode (str): Playback mode defined in PLAY_MODES.

        Returns:
            None
        """

        # Save Current Song
        playing = self.current

        # Update Mode And Create New Playlist Order
        self.mode = mode
        self.order = PLAY_MODES[mode](self.library)

        if mode == "shuffle":
            # Keep the current song at the front, shuffle everything after it.
            self.order.remove(playing)
            self.order.insert(0, playing)

            # Reset Index Since Current Song Is First
            self.index = 0

        else:
            # Update Index To Index Of Current Song In New Order
            self.index = self.order.index(playing)

    def _start_new_round(self) -> None:
        # Remember Last Song Played
        last = self.order[-1]

        # Create New Playback Order From Mode
        self.order = PLAY_MODES[self.mode](self.library)

        # Avoid playing the same song twice in a row across shuffle rounds.
        if len(self.order) > 1 and self.order[0] is last:
            # Select a random position other than the first
            swap = random.randrange(1, len(self.order))

            # Swap the first track with the randomly selected track
            self.order[0], self.order[swap] = self.order[swap], self.order[0]

        # Reset Index For New Round
        self.index = 0

    def set_library(self, tracks: list[Track], immediate: bool = False) -> bool:
        playing = self.current

        # Current Song Is In The New Pool -> Swap Seamlessly, Keep Playing It
        if playing in tracks:
            self.library = tracks
            self._pending = None
            self.set_mode(self.mode)
            return False

        # Skip Straight To The New Pool
        if immediate:
            self.library = tracks
            self._pending = None
            self.order = PLAY_MODES[self.mode](tracks)
            self.index = 0
            return True

        # Otherwise Wait Until The Current Song Is Over
        self._pending = tracks
        return False


# ---------------------------------------------------------------------------
# Define Music Player & Commands
# ---------------------------------------------------------------------------

# Initialise Volume Configuration
DEFAULT_VOLUME = 0.5       # Initial playback volume [0.0 - 1.0]
VOLUME_STEP = 0.05         # Volume change per adjustment [0.0 - 1.0]

class Player:
    """Control audio playback through the pygame mixer.

    Provides basic playback controls and playback-state information,
    while keeping the audio backend isolated from the queue logic.
    """

    def __init__(self):
        self._pg = pygame
        pygame.mixer.init()
        self.paused = False

        # Initialise Playback Volume
        self.volume = DEFAULT_VOLUME
        self._pg.mixer.music.set_volume(self.volume)

    def play(self, track: Track) -> None:
        self._pg.mixer.music.load(str(track.path))
        self._pg.mixer.music.play()
        self.paused = False

    def toggle_pause(self) -> None:
        if self.paused:
            # Unpause When Toggled
            self._pg.mixer.music.unpause()
        else:
            # Pause When Toggled
            self._pg.mixer.music.pause()

        # Update State To Inverse
        self.paused = not self.paused

    def is_finished(self) -> bool:
        # get_busy() Returns True While Playing -> Combine With Paused!
        return not self.paused and not self._pg.mixer.music.get_busy()

    def position(self) -> float:
        # Retrieve Position In Track In [ms] (get_pos() returns -1 if playback has not started or the position cannot be determined)
        return max(0, self._pg.mixer.music.get_pos()) / 1000

    def stop(self) -> None:
        # Stop Music And Music Player
        self._pg.mixer.music.stop()
        self._pg.mixer.quit()

    def set_volume(self, volume: float) -> None:
        """Set playback volume, clamped to the range [0.0, 1.0]."""
        self.volume = max(0.0, min(1.0, volume))
        self._pg.mixer.music.set_volume(self.volume)


    def adjust_volume(self, change: float) -> None:
        """Adjust playback volume by the supplied increment."""
        self.set_volume(self.volume + change)

