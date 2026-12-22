"""
Render a now-playing screen showing the track, artist, progress and volume.

The screen shows the playback mode and volume along the top, the title and
artist (long names scroll as a marquee), a progress bar with the elapsed and
total time, play/pause, previous, next and loop icons, and short notices for
commands such as "Next" or "Volume 55%" (or "Selection Mode: Active" while
selection mode is on). While selection mode is on, the notice shows the
highlighted source ("Selection: <name>"), and the active playlist is shown
below the artist. If a playlist switch is waiting for the current song to
end, "Up next: <name>" is shown.

The screen is drawn at a fixed logical resolution. pygame.SCALED stretches
that to the window (on a PC) or to the real display (on Raspberry Pi), so
the same layout code runs on both. All sizes are relative to the screen
dimensions, which lets one layout work at several resolutions. ScreenState
holds everything needed to draw one frame, which keeps the drawing code
independent of the player and controller. To use a custom font, put a
'font.ttf' in an 'assets' folder in the project root.
"""

# External Imports
import time
from pathlib import Path
from dataclasses import dataclass

import pygame


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

LOGICAL_SIZE = (480, 320)       # Resolution of the target screen [px]
UI_FPS = 15                     # Maximum redraw rate [frames/s]
NOTICE_SECONDS = 1.5            # How long a command notice stays visible [s]
SCROLL_SPEED = 0.12             # Marquee speed [screen widths per second]
SCROLL_DELAY = 1.5              # Pause before a long title starts scrolling [s]

# Define paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
FONT_PATH = PROJECT_ROOT / "assets" / "font.ttf"

# Colours (RGB)
BG = (16, 16, 20)               # Background Color
FG = (240, 240, 245)            # Main Text Color
DIM = (140, 140, 155)           # Secondary Text Color
ACCENT = (80, 200, 140)         # Highlight Color (Progress & Notifications)
BAR_BG = (50, 50, 60)           # Progress Bar Background Color

# Selection Mode Message
SELECT_NOTICE = "Selection Mode: Active"

# Show Playlist
SHOW_PLAYLIST = True            # Show The Active Playlist Below The Artist


# ---------------------------------------------------------------------------
# Screen State
# ---------------------------------------------------------------------------

@dataclass
class ScreenState:
    """
    Stores all information required to render a single frame.

    Separating the playback information from the rendering code makes the
    screen independent of the internal player and controller implementation.
    The controller can therefore provide an updated ScreenState without
    the drawing methods needing to know how playback is managed.
    """

    title: str                      # Song Title
    artist: str                     # Artist Name
    length: float                   # Song Duration [s]
    position: float                 # Playback Position [s]
    paused: bool                    # Whether Playback Is Paused
    volume: float                   # Volume [0.0 - 1.0]
    mode: str                       # Playback Mode Name
    notice: str = ""                # Notification Message (e.g. "Next" Or "Volume 55%")
    loop: bool = False              # True While The Current Song Repeats
    select_playlist: bool = False   # True While The User Is Choosing A Playlist
    playlist: str = ""              # Playlist Name (If Applicable)
    


def format_time(seconds: float) -> str:
    """Convert a duration in seconds into an hours:minutes:seconds (H:MM:SS) string."""
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


# ---------------------------------------------------------------------------
# Now Playing Screen
# ---------------------------------------------------------------------------

class NowPlayingScreen:
    """Draw the now-playing screen into a pygame window or fullscreen display."""

    def __init__(self, size=LOGICAL_SIZE, fullscreen=False):
        """
        Initialise the display, fonts and internal screen state.

        Args:
            size: Logical resolution used for drawing the interface.
            fullscreen: Whether to open the display in fullscreen mode.
        """

        # Initialise pygame's display and font modules.
        pygame.display.init()
        pygame.font.init()

        # Store the logical screen dimensions.
        self.w, self.h = size

        # Select fullscreen mode when requested.
        flags = pygame.FULLSCREEN if fullscreen else 0

        # Attempt To Enable SCALED Mode, To Stretch The Logical Size To The Window Or Display
        # (Fall Back When No Renderer Available)
        try:
            self.window = pygame.display.set_mode(size, flags | pygame.SCALED)
        except pygame.error:
            self.window = pygame.display.set_mode(size, flags)

        # Set the window title and hide the mouse cursor in fullscreen mode.
        pygame.display.set_caption("Motion Player")
        pygame.mouse.set_visible(not fullscreen)

        # Initialise fonts with sizes proportional to the screen height.
        self.font_title = self._font(self.h * 0.10)
        self.font_artist = self._font(self.h * 0.07)
        self.font_small = self._font(self.h * 0.065)

        # Store the time of the previous redraw [s], used to limit the UI frame rate.
        self.last_draw = 0.0

        # Keep track of the currently displayed track and when it appeared [s] to restart scrolling.
        self._track_key = None
        self._track_start = 0.0

        # Cache Of Pre-Rendered Loop Icons, Keyed By (Size, Colour)
        self._loop_icons = {}

    
    # ------------------------------------------------------------------
    # Public Interface
    # ------------------------------------------------------------------

    def update(self, ctrl, force=False) -> None:
        """
        Update the screen using the latest controller and playback information.

        This method is called from the main program loop. It handles window
        events, limits the redraw frequency and collects the information
        required to render the next frame.

        Args:
            ctrl: Main controller object providing access to the player,
                  playback queue and command notifications.
        """

        # Get the current system time.
        now = time.time()

        # Keep The Window Responsive And Honour The Close Button (Detect When User Closes Display)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                ctrl.quit()

        # Limit The Redraw Rate So Hand Tracking Keeps Most Of The CPU
        if not force and now - self.last_draw < 1 / UI_FPS:
            return

        # Record the time of this update.
        self.last_draw = now

        # Retrieve the current track and the latest command notice from the controller.
        track = ctrl.play_queue.current
        text, stamp = ctrl.notice

        if ctrl.selecting:
            # Show The Highlighted Source (Full Library Or A Playlist), No Timeout While Active
            notice = f"Selection: <{ctrl.choices[ctrl.choice_index]}>"
        else:
            notice = text if now - stamp < NOTICE_SECONDS else ""

            # A Playlist Switch Is Waiting For The Current Song To End
            if not notice and ctrl.play_queue._pending is not None:
                notice = f"Up next: <{ctrl.active_source}>"

        # Collect the current playback information into a ScreenState object.
        self.draw(ScreenState(
            title=track.title,
            artist=track.artist,
            length=track.length,
            position=min(ctrl.player.position(), track.length),         # Capped To Track Length To Avoid Overshoot
            paused=ctrl.player.paused,
            volume=ctrl.player.volume,
            mode=ctrl.play_queue.mode,
            notice=notice,
            loop=ctrl.loop,
            select_playlist=ctrl.selecting,
            playlist=ctrl.active_source,
        ))

    def draw(self, s: ScreenState) -> None:
        """
        Render and display one complete frame.

        Args:
            s: ScreenState containing all information to be displayed.
        """

        # Get the current system time.
        now = time.time()

        # Restart Title Scrolling When The Track Changes
        key = (s.title, s.artist)
        if key != self._track_key:
            self._track_key = key
            self._track_start = now

        # Calculate how long the current track has been displayed.
        # (Used to determine the position of scrolling text)
        elapsed = now - self._track_start

        # Retrieve the logical screen dimensions.
        w, h = self.w, self.h

        # Define the horizontal margins as 5% of the screen width and the inner width for text and progress bar.
        margin = int(w * 0.05)
        inner = w - 2 * margin

        # Fill The Background With The Background Color
        self.window.fill(BG)


        # ------------------------------------------------------------------
        # Top Row: Playback Mode and Volume
        # ------------------------------------------------------------------

        # Convert Playbock Mode To Uppercase And Replace Underscores With Spaces For Display
        mode = self.font_small.render(s.mode.replace("_", " ").upper(), True, DIM)

        # Convert Volume To Uppercase And Format As Percentage For Display
        volume = self.font_small.render(f"VOL {s.volume:.0%}", True, DIM)

        # Position both elements near the top of the screen
        top = int(h * 0.05)

        # Draw The Mode On The Left And The Volume On The Right
        self.window.blit(mode, (margin, top))
        self.window.blit(volume, (w - margin - volume.get_width(), top))


        # ------------------------------------------------------------------
        # Track Title, Artist, And Playlist
        # ------------------------------------------------------------------

        # Define Title And Artist Locations
        title_y = int(h * 0.20)
        artist_y = title_y + self.font_title.get_height() + int(h * 0.02)

        # Draw The Title And The Artist Below It
        self._draw_text(self.font_title, s.title, FG, margin, title_y, inner, elapsed)
        self._draw_text(self.font_artist, s.artist, DIM, margin, artist_y, inner, elapsed)
        
        # Draw The Active Playlist Below The Artist
        text_bottom = artist_y + self.font_artist.get_height()
        if SHOW_PLAYLIST and s.playlist:
            playlist_y = text_bottom + int(h * 0.04)
            self._draw_text(self.font_small, f"<{s.playlist}>", DIM, margin, playlist_y, inner, elapsed)
            text_bottom = playlist_y + self.font_small.get_height()


        # ------------------------------------------------------------------
        # Playback Progress Bar
        # ------------------------------------------------------------------

        # Calculate the fraction of the track that has been played
        fraction = s.position / s.length if s.length > 0 else 0.0

        # Draw the progress bar and its filled portion
        bar = pygame.Rect(margin, int(h * 0.64), inner, max(6, int(h * 0.04)))
        self._draw_bar(bar, fraction)

        # Define The Elapsed Time Location
        time_y = bar.bottom + int(h * 0.02)

        # Convert both playback times into M:SS format and render them.
        left = self.font_small.render(format_time(s.position), True, DIM)
        right = self.font_small.render(format_time(s.length), True, DIM)

        # Align the elapsed time to the left and total duration to the right
        self.window.blit(left, (margin, time_y))
        self.window.blit(right, (w - margin - right.get_width(), time_y))


        # ------------------------------------------------------------------
        # Bottom Row: Previous, Play/Pause, Next, And Loop Buttons (Centred)
        # ------------------------------------------------------------------

        # Define Play And Skip Icon Size [px]
        play = int(h * 0.09)
        skip = int(play * 0.8)

        # Define Horizontal Spacing Between Buttons [px]
        spacing = int(w * 0.15)             # Distance From The Centre To Each Skip Button [px]

        # Define Horizontal Centre Of The Screen And Vertical Centre Of The Button Row [px]
        cx = w // 2
        icon_cy = bar.bottom + int(h * 0.175)

        # Draw Icons To Screen
        self._draw_state_icon(cx, icon_cy, play, s.paused)
        self._draw_skip_icon(cx - spacing, icon_cy, skip, forward=False)
        self._draw_skip_icon(cx + spacing, icon_cy, skip, forward=True)

        # Loop Indicator (Right Side Of The Button Row): Accent When Active, Artist Colour When Off
        loop_size = skip
        self._draw_loop_icon(int(cx + spacing + skip + 2.5 * loop_size), icon_cy, loop_size, s.loop)
        # w - margin - int(loop_size * 1.25) // 2

        # ------------------------------------------------------------------
        # Notification (Centred Between The Artist And The Progress Bar)
        # ------------------------------------------------------------------

        if s.notice:
            # Define Location
            y = (text_bottom + bar.y) // 2 - self.font_artist.get_height() // 2

            # Draw Notification To Screen (Aligned Left)
            self._draw_text(self.font_artist, s.notice, ACCENT, margin, y, inner, elapsed)

        # Update the display to show the completed frame.
        pygame.display.flip()

    
    # ------------------------------------------------------------------
    # Drawing Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _font(px: float) -> pygame.font.Font:
        """
        Load the custom font or fall back to pygame's default font.

        Args:
            px: Requested font size in pixels.

        Returns:
            A pygame Font object.
        """

        # Convert the font size to an integer and enforce a minimum size
        px = max(8, int(px))

        # Use the bundled font if it exists.
        if FONT_PATH.is_file():
            return pygame.font.Font(str(FONT_PATH), px)
        
        return pygame.font.Font(None, px)

    def _draw_text(self, font, text, color, x, y, max_w, elapsed) -> None:
        """
        Draw a line of text, using a horizontal marquee if it is too wide.

        Short text is displayed normally. Longer text scrolls continuously
        from right to left within a clipped area, allowing the complete
        title or artist name to be read without changing the layout.

        Args:
            font: Font used to render the text.
            text: String to display.
            color: Text colour (RGB).
            x, y: Top-left position of the text.
            max_w: Maximum available text width.
            elapsed: Time since the current track appeared.
        """

        # Render the text into a surface, which can then be drawn onto the screen
        surf = font.render(text, True, color)

        # If the text fits within the available width, draw it normally
        if surf.get_width() <= max_w:
            self.window.blit(surf, (x, y))
            return

        # Define the empty space between consecutive copies of the text
        gap = int(self.w * 0.1)

        # Calculate the total distance required for one complete scrolling cycle
        cycle = surf.get_width() + gap

        # Calculate the current horizontal scrolling offset.
        offset = (max(0.0, elapsed - SCROLL_DELAY) * SCROLL_SPEED * self.w) % cycle

        previous_clip = self.window.get_clip()

        # Restrict drawing to the available text area.
        self.window.set_clip(pygame.Rect(x, y, max_w, surf.get_height()))

        # Draw First And Second Copy
        self.window.blit(surf, (x - offset, y))
        self.window.blit(surf, (x - offset + cycle, y))

        # Restore the previous clipping rectangle (Don't Restrict Other Elements To Text Area)
        self.window.set_clip(previous_clip)

    def _draw_bar(self, rect: pygame.Rect, fraction: float) -> None:
        """
        Draw a rounded playback progress bar.

        Args:
            rect: Rectangle defining the bar's position and dimensions.
            fraction: Filled fraction of the bar (0.0 to 1.0).
        """

        # Set the corner radius
        radius = rect.height // 2

        # Draw the complete background bar
        pygame.draw.rect(self.window, BAR_BG, rect, border_radius=radius)

        # Create a copy of the original rectangle for the filled portion.
        fill = rect.copy()

        # Define Filled With From Playback Fraction
        fill.width = int(rect.width * max(0.0, min(1.0, fraction)))

        # Draw Filled Portion If Nonzero
        if fill.width > 0:
            pygame.draw.rect(self.window, ACCENT, fill, border_radius=radius)

    def _draw_state_icon(self, cx: int, cy: int, size: int, paused: bool) -> None:
        """
        Draw the playback state icon.

        Displays two vertical bars when playback is paused and a triangle
        when playback is active.

        Args:
            cx, cy: Centre coordinates of the icon.
            size: Overall icon dimensions.
            paused: Determines whether to draw a pause or play symbol.
        """

        # Define Hald The Icon Size
        half = size // 2

        # Draw Icon
        if paused:
            # Draw Triangle Pointing Right
            pygame.draw.polygon(self.window, FG, [
                (cx - half, cy - half),
                (cx - half, cy + half),
                (cx + half, cy),
            ])
            
        else:
            # Define Bar Width
            bar = size // 3

            # Draw Left And Right Bar
            pygame.draw.rect(self.window, FG, (cx - half, cy - half, bar, size))
            pygame.draw.rect(self.window, FG, (cx + half - bar, cy - half, bar, size))
            

    def _draw_skip_icon(self, cx: int, cy: int, size: int, forward: bool) -> None:
        """
        Draw a skip button.

        Displays triangle pointing left/right with avertical bar left/right of it.

        Args:
            cx, cy: Centre coordinates of the icon.
            size: Overall icon dimensions.
            forward: Determines whether to point right (True) or left (False).
        """

        # Determine Icon Sizes
        half = size // 2
        bar = max(2, size // 6)

        # Draw Icon
        if forward:
            # Draw Triangle Pointing Right
            pygame.draw.polygon(self.window, FG, [
                (cx - half, cy - half),
                (cx - half, cy + half),
                (cx + half - bar, cy),
            ])

            # Draw Bar Right Of Triangle
            pygame.draw.rect(self.window, FG, (cx + half - bar, cy - half, bar, size))

        else:
            # Draw Bar Left Of Triangle
            pygame.draw.rect(self.window, FG, (cx - half, cy - half, bar, size))

            # Draw Triangle Pointing Left
            pygame.draw.polygon(self.window, FG, [
                (cx + half, cy - half),
                (cx + half, cy + half),
                (cx - half + bar, cy),
            ])

    def _draw_loop_icon(self, cx: int, cy: int, size: int, active: bool) -> None:
        """
        Draw a repeat icon: a rounded rectangular loop with a left-pointing arrowhead.

        The icon is drawn at 4x size and scaled down for smooth edges. It is
        cached because it would otherwise be rebuilt on every frame.

        Args:
            cx, cy: Centre coordinates of the icon.
            size: Icon height [px] (the width is 1.25x the height).
            active: Accent colour when True, secondary text colour when False.
        """

        # Select Colour (Same Colour As The Artist Name When Inactive)
        color = ACCENT if active else DIM
        key = (size, color)

        if key not in self._loop_icons:
            # Draw At Higher Resolution, Then Scale Down To Smooth The Edges
            ss = 4
            h = size * ss
            w = int(h * 1.25)

            top = int(h * 0.157)                        # Top Edge Of The Loop (The Arrowhead Rises Above It)
            t = int(h * 0.14)                           # Stroke Thickness

            # Transparent Surface (Cut-Outs Keep The Icon Colour So Scaling Leaves No Dark Fringe)
            surf = pygame.Surface((w, h), pygame.SRCALPHA)
            surf.fill((*color, 0))
            clear = (*color, 0)

            # Rounded Rectangle Outline
            body = pygame.Rect(0, top, w, h - top)
            pygame.draw.rect(surf, color, body, border_radius=int(h * 0.20))
            pygame.draw.rect(surf, clear, body.inflate(-2 * t, -2 * t), border_radius=int(h * 0.06))

            # Break In The Top Edge, Between The Left Stub And The Arrowhead
            tip_x, base_x, stub_x = int(w * 0.33), int(w * 0.57), int(w * 0.19)
            pygame.draw.rect(surf, clear, (stub_x, top - 1, base_x - stub_x, t + 2))

            # Arrowhead Pointing Left, Centred On The Top Edge (Reaches The Top Of The Icon)
            mid_y = top + t // 2
            pygame.draw.polygon(surf, color, [
                (tip_x, mid_y),
                (base_x, 0),
                (base_x, 2 * mid_y),
            ])

            self._loop_icons[key] = pygame.transform.smoothscale(surf, (w // ss, h // ss))

        # Draw The Cached Icon Centred On (cx, cy)
        icon = self._loop_icons[key]
        self.window.blit(icon, (cx - icon.get_width() // 2, cy - icon.get_height() // 2))
