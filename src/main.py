"""
Command-line entry point for MusicVision, a gesture-controlled music player.

Reads the command-line arguments and carries out the requested operations in
this order, so several can be combined in one call:
  --run              Start the player with hand-gesture controls
  --update           Convert M4A files, scan the music folder, update
                     library.json and warn about playlist tracks that are gone
  --library          Show every track in the library with its metadata
  --list-playlists   List all playlists
  --playlist NAME    Show, create or edit a playlist (together with --add,
                     --pick, --remove, --unpick, --delete and the --artist,
                     --genre and --year filters)

The Controller class links the parts together: gestures detected in
commands.py call its methods (pause, volume, skip, playback mode, loop,
playlist selection and quit), and the now-playing screen in display.py reads
its state to draw each frame. Selection mode lets the user pick the full
library or one of the playlists made with --playlist; the switch happens
after the current song ends unless SWITCH_AFTER_SONG is False.

Paths: music and the generated JSON files live in 'library/' in the project
root, and the hand-tracking model in 'models/hand_landmarker.task'.

Examples:
    python src/main.py --update --run
    python src/main.py --library
    python src/main.py --playlist "Road Trip" --add "Jeff Buckley"
"""

# External Imports
import sys
import time
import argparse
from pathlib import Path

import pygame

# Internal Imports
from library import update_library, show_library
from playlist import run_cli as run_playlist_cli, report_missing, load_playlists, playlist_tracks, PlaylistError
from player import load_library, PlayQueue, Player, VOLUME_STEP, PLAY_MODES
from tracking import HandTracker
from display import NowPlayingScreen


# Define paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
LIBRARY_FOLDER = PROJECT_ROOT / "library"
LIBRARY_JSON = LIBRARY_FOLDER / "library.json"
MODEL_PATH_HAND = PROJECT_ROOT / "models" / "hand_landmarker.task"


# Define Playlist Variables
FULL_LIBRARY = "Library"
SWITCH_AFTER_SONG = True        # False -> jump to the chosen playlist immediately


# ---------------------------------------------------------------------------
# Define Helper Functions
# ---------------------------------------------------------------------------

def fmt(seconds: float) -> str:
    return f"{int(seconds // 60)}:{int(seconds % 60):02d}"

def announce():
    t = play_queue.current
    print(f"[{play_queue.mode}] Now playing: {t.label} ({fmt(t.length)})")

class Controller:
    """Everything a command may need. Commands in commands.py call these methods."""

    def __init__(self, player, play_queue, all_tracks=None, folder=None):
        self.player = player
        self.play_queue = play_queue
        self.running = True
        self.notice = ("", 0.0)          # (text, time it was set)
        self.selecting = False
        self.loop = False
        self.all_tracks = all_tracks or play_queue.library
        self.folder = folder
        self.choices = [FULL_LIBRARY]
        self.choice_index = 0
        self.active_source = FULL_LIBRARY

    def notify(self, text):
        self.notice = (text, time.time())
    
    def announce(self):                                                     # TODO Remove When Finalised
        t = self.play_queue.current
        print(f"[{self.play_queue.mode}] Now playing: {t.label} ({fmt(t.length)})")

    
    # Pause Command
    def toggle_pause(self):
        self.player.toggle_pause()
        self.notify("Paused" if self.player.paused else "Resumed")


    # Volume Commands
    def volume_up(self):
        self.player.adjust_volume(VOLUME_STEP)
        self.notify(f"Volume {self.player.volume:.0%}")

    def volume_down(self):
        self.player.adjust_volume(-VOLUME_STEP)
        self.notify(f"Volume {self.player.volume:.0%}")


    # Skip Commands
    def play_next(self):    # Advance To The Next Track (Even When In Selection Mode)
        self.player.play(self.play_queue.next())
        self.announce()                                                     # TODO Remove When Finalised
    
    def next(self):
        if self.selecting:
            self._step_choice(1)
        else:
            self.player.play(self.play_queue.next())
            self.announce()                                                 # TODO Remove When Finalised
            self.notify("Next")

    def prev(self):
        if self.selecting:
            self._step_choice(-1)
        else:
            self.player.play(self.play_queue.prev())
            self.announce()                                                 # TODO Remove When Finalised
            self.notify("Previous")

    
    # Mode Change Commands
    def change_mode(self, step=1):
        # Retrieve Modes
        modes = list(PLAY_MODES)

        # Define New Mode
        index = modes.index(self.play_queue.mode)
        new_mode = modes[(index + step) % len(modes)]

        # Keep Current Track Playing But Update Mode
        self.play_queue.set_mode(new_mode)
        self.notify(f"Changed Mode To: {new_mode.replace('_', ' ').upper()}")

    
    # Playlist Selection Commands
    def _refresh_choices(self):
        try:
            names = sorted(load_playlists(self.folder)["playlists"], key=str.lower)
        except PlaylistError:
            names = []
        self.choices = [FULL_LIBRARY] + names
        self.choice_index = self.choices.index(self.active_source) if self.active_source in self.choices else 0

    def _step_choice(self, step):
        self.choice_index = (self.choice_index + step) % len(self.choices)

    def _apply_choice(self):
        choice = self.choices[self.choice_index]
        if choice == self.active_source:
            self.notify(f"Staying on: <{choice}>")
            return

        if choice == FULL_LIBRARY:
            tracks = self.all_tracks
        else:
            tracks = playlist_tracks(self.folder, choice, self.all_tracks)
            if not tracks:
                self.notify(f"<{choice}> Is Empty")
                return

        start_now = self.play_queue.set_library(tracks, immediate=not SWITCH_AFTER_SONG)
        self.active_source = choice

        if start_now:
            self.player.play(self.play_queue.current)
            self.notify(f"Playing: {choice}")
        elif self.play_queue._pending is not None:
            self.notify(f"<{choice}> Starts After Song")
        else:
            self.notify(f"Playing: {choice}")

    def toggle_select_playlist(self):
        if not self.selecting:
            self._refresh_choices()
            self.selecting = True
        else:
            self.selecting = False
            self._apply_choice()
            #self.notify("Selection Mode: Exiting...")

    
    # Loop Commands
    def toggle_loop(self):
        self.loop = not self.loop
        self.notify("Loop On" if self.loop else "Loop Off")

    def track_finished(self):
        """Called when a song ends on its own: replay it if looping, else move on."""
        if self.loop:
            self.player.play(self.play_queue.current)
        else:
            self.play_next()

    
    # Quit Music Player Command
    def quit(self):
        self.selecting = False
        self.notify("Quitting...")
        self.running = False


# ---------------------------------------------------------------------------
# Define CLI Commands
# ---------------------------------------------------------------------------

def parse_args():

    # Setup ArgumentParser
    p = argparse.ArgumentParser(description="-=-=- MusicVision -=-=-", add_help=False)


    # ---------------------------------------------------------------------------
    # Define Main Command Group
    # ---------------------------------------------------------------------------

    # Initialise Group And Show Group Header
    main_group = p.add_argument_group(
        "main commands",
        "Core MusicVision operations: launch the player or update your music library."
    )
    
    # Define Argument To Run Code
    main_group.add_argument("--run", action="store_true", help="Start The MusicVision Player With Motion Controls")

    # Define Argument To Update Music Library
    main_group.add_argument("--update", action="store_true", help=f"Scan Your Music Folder And Update The Music Library")

    # Define Argument To Show Everything In The Music Library
    main_group.add_argument("--library", action="store_true", help="Show All Tracks And Their Info In The Music Library")

    # Define Argument For Help
    main_group.add_argument("-h", "--help", action="help", help="Show This Help Message And Exit")


    # ---------------------------------------------------------------------------
    # Define Playlist Command Group
    # ---------------------------------------------------------------------------

    # Initialise Group And Show Group Header
    playlist_group = p.add_argument_group(
        "playlist commands",
        "Every option in this group except --list-playlists requires\n"
        "--playlist NAME to say which playlist to use"
    )

    # Define Argument To List All Playlists
    playlist_group.add_argument("--list-playlists", action="store_true", help="List All Playlists")

    # Define Argument To Create And Show Playlist
    playlist_group.add_argument("--playlist", metavar="NAME", help="Open A Playlist. Creates It Automatically When Used With --add")

    # Define Arguments To Adds Songs To A Playlist
    playlist_group.add_argument("--add", nargs="*", metavar="TERM", help="Add Tracks Matching A Title, Artist, Folder, Or File Path")
    playlist_group.add_argument("--pick", action="store_true", help="Search The Music Library And Interactively Select Tracks To Add")

    # Define Arguments To Remove Songs From A Playlist
    playlist_group.add_argument("--remove", nargs="*", metavar="TERM", help="Remove Tracks Matching A Title Or Artist")
    playlist_group.add_argument("--unpick", action="store_true", help="Show The Songs In The Playlist And Choose Which To Remove")
    
    # Define Argument To Delete Playlist
    playlist_group.add_argument("--delete", action="store_true", help="Delete The Specified Playlist")

    # Define Filters For --pick
    playlist_group.add_argument("--artist", help="[Search Filter For --Pick] Only Consider Tracks Whose Artist Contains This Text")
    playlist_group.add_argument("--genre", help="[Search Filter For --Pick] Only Consider Tracks Whose Genre Contains This Text")
    playlist_group.add_argument("--year", help="[Search Filter For --Pick] Only Consider Tracks From This Year Or Range (1999, 1990-1999, 1990-, -1999)")


    # ---------------------------------------------------------------------------
    # Parse Arguments And Process Eventual Errors
    # ---------------------------------------------------------------------------

    # Parse Arguments
    args = p.parse_args()

    # Playlist Options Only Make Sense Together With A Playlist Name
    if not args.list_playlists and args.playlist is None:
        wanted = [flag for flag, used in (
            ("--add", args.add is not None), ("--pick", args.pick), ("--remove", args.remove),
            ("--unpick", args.unpick), ("--delete", args.delete),
        ) if used]
        if wanted:
            p.error(f"{wanted[0]} needs --playlist NAME")

    # Show Help Message If Nothing To Do (Only other possibility is help either way)
    if not (args.run or args.update or args.library or args.list_playlists or args.playlist is not None):
        p.print_help()

    return args


# ---------------------------------------------------------------------------
# Run Main Script
# ---------------------------------------------------------------------------

if __name__ == "__main__":

    # Load Arguments From Config
    args = parse_args()


    # ---------------------------------------------------------------------------
    # Setup/Update Music Library
    # ---------------------------------------------------------------------------

    if args.update:
        update_library(LIBRARY_FOLDER)
        report_missing(LIBRARY_FOLDER)          # Warn About Playlist Tracks That Are Gone

        pygame.mixer.init()
        for t in load_library(LIBRARY_JSON):
            try:
                pygame.mixer.music.load(str(t.path))
            except pygame.error as e:
                print(f"FAIL {t.path.suffix:5} {t.path.name}: {e}")

    
    # ---------------------------------------------------------------------------
    # Show Music Library
    # ---------------------------------------------------------------------------

    if args.library:
        show_library(LIBRARY_FOLDER)

    
    # ---------------------------------------------------------------------------
    # Manage Playlists
    # ---------------------------------------------------------------------------

    if args.list_playlists or args.playlist is not None:
        run_playlist_cli(args, LIBRARY_FOLDER)


    # ---------------------------------------------------------------------------
    # Run Music Player
    # ---------------------------------------------------------------------------
    
    if args.run:
        # Define Initial PLAY_MODE
        PLAY_MODE = "shuffle"

        # Load Tracks From JSON
        tracks = load_library(LIBRARY_JSON)
        if not tracks:
            sys.exit("No playable tracks found.")

        # Setup Playlist And Player
        play_queue = PlayQueue(tracks, PLAY_MODE)
        player = Player()
        ctrl = Controller(player, play_queue, all_tracks=tracks, folder=LIBRARY_FOLDER)

        player.play(play_queue.current)
        print()
        ctrl.announce()

        # Initialize The Now Playing Screen
        screen = NowPlayingScreen()             # fullscreen=args.fullscreen=True

        try:
            with HandTracker(MODEL_PATH_HAND, ctrl) as tracker:
                while tracker.alive and ctrl.running:
                    if player.is_finished():
                        ctrl.track_finished()
                    tracker.step()
                    screen.update(ctrl)

                # Briefly Show Quit Notice Before Closing
                if not ctrl.running:
                    screen.update(ctrl, force=True)
                    time.sleep(0.5)

        except KeyboardInterrupt:
            pass

        finally:
            player.stop()
            print("\nbye")


