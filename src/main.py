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
from display import NowPlayingScreen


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
        self.notice = ("", 0.0)          # (text, time it was set)

    def quit(self):
        print("quitting...")                                                # TODO Remove When Finalised
        self.notify("Quitting...")
        self.running = False

    def announce(self):                                                     # TODO Remove When Finalised
        t = self.play_queue.current
        print(f"[{self.play_queue.mode}] Now playing: {t.label} ({fmt(t.length)})")

    def notify(self, text):
        self.notice = (text, time.time())

    def next(self):
        self.player.play(self.play_queue.next())
        self.announce()                                                     # TODO Remove When Finalised
        self.notify("Next")

    def prev(self):
        self.player.play(self.play_queue.prev())
        self.announce()                                                     # TODO Remove When Finalised 
        self.notify("Previous")

    def toggle_pause(self):
        self.player.toggle_pause()
        self.notify("Paused" if self.player.paused else "Playing")
        print("paused" if self.player.paused else "resumed")                # TODO Remove When Finalised

    def volume_up(self):
        self.player.adjust_volume(VOLUME_STEP)
        self.notify(f"Volume {self.player.volume:.0%}")
        print(f"Volume: {self.player.volume:.0%}")                          # TODO Remove When Finalised

    def volume_down(self):
        self.player.adjust_volume(-VOLUME_STEP)
        self.notify(f"Volume {self.player.volume:.0%}")
        print(f"Volume: {self.player.volume:.0%}")                          # TODO Remove When Finalised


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

    # Show The Player Screen Fullscreen (For The Raspberry Pi Display)
    p.add_argument("--fullscreen", action="store_true", help="Show The Player Screen Fullscreen")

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

        # Initialize The Now Playing Screen
        screen = NowPlayingScreen()             # fullscreen=args.fullscreen

        try:
            with HandTracker(MODEL_PATH_HAND, ctrl) as tracker:
                while tracker.alive and ctrl.running:
                    if player.is_finished():
                        ctrl.next()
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


