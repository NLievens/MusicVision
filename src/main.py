"""
TODO Fix Docstring
"""

# External Imports
import sys
import time
import argparse
from pathlib import Path


# Internal Imports
from library import update_library
from player import load_library, PlayQueue, Player, VOLUME_STEP
from tracking import HandTracker


# Define paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
LIBRARY_FOLDER = PROJECT_ROOT / "library"
LIBRARY_JSON = LIBRARY_FOLDER / "library.json"
MODEL_PATH_HAND = PROJECT_ROOT / "models" / "hand_landmarker.task"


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

    def __init__(self, player, play_queue):
        self.player = player
        self.play_queue = play_queue
        self.running = True

    def quit(self):
        print("quitting...")
        self.running = False

    def announce(self):
        t = self.play_queue.current
        print(f"[{self.play_queue.mode}] Now playing: {t.label} ({fmt(t.length)})")

    def next(self):
        self.player.play(self.play_queue.next())
        self.announce()

    def prev(self):
        self.player.play(self.play_queue.prev())
        self.announce()

    def toggle_pause(self):
        self.player.toggle_pause()
        print("paused" if self.player.paused else "resumed")

    def volume_up(self):
        self.player.adjust_volume(VOLUME_STEP)
        print(f"Volume: {self.player.volume:.0%}")

    def volume_down(self):
        self.player.adjust_volume(-VOLUME_STEP)
        print(f"Volume: {self.player.volume:.0%}")


# ---------------------------------------------------------------------------
# Define Config Function
# ---------------------------------------------------------------------------

def parse_args():
    # Setup ArgumentParser
    p = argparse.ArgumentParser(description="Music Player")

    # Define Argument To Run Code
    p.add_argument("--update", action="store_true", help=f"Update Library JSON Based On Current Music Files In {LIBRARY_FOLDER}")

    # Define Argument To Run Code
    p.add_argument("--run", action="store_true", help="Run The Music Player With Motion Controls")

    # Parse Arguments
    args = p.parse_args()

    # Show Help Message If Not Run Or Update (Only other possibility is help either way)
    if not (args.run or args.update):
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

        import pygame
        from pathlib import Path
        from player import load_library

        pygame.mixer.init()
        for t in load_library(LIBRARY_JSON):
            try:
                pygame.mixer.music.load(str(t.path))
            except pygame.error as e:
                print(f"FAIL {t.path.suffix:5} {t.path.name}: {e}")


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
        ctrl = Controller(player, play_queue)

        player.play(play_queue.current)
        print()
        ctrl.announce()

        try:
            with HandTracker(MODEL_PATH_HAND, ctrl) as tracker:
                while tracker.alive and ctrl.running:
                    if player.is_finished():
                        ctrl.next()
                    tracker.step()
        except KeyboardInterrupt:
            pass
        finally:
            player.stop()
            print("\nbye")


