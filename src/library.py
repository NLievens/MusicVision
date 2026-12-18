"""
Scan a music folder, extract audio metadata, and store it in a JSON library.

Existing metadata is reused when files have not changed, while new or
modified files are scanned and the library is updated accordingly.
"""

# External Imports
import re
import json
import shutil
import subprocess
import imageio_ffmpeg
from pathlib import Path
from mutagen import File as MutagenFile

# Define Supported Audio Formats
EXTENSIONS = {".mp3", ".flac", ".ogg", ".wav", ".opus"}

# Define Audio Formats pygame Cannot Play -> Convert To mp3 First
CONVERT_EXTENSIONS = {".m4a"}

# Delete the original file after a successful conversion?
DELETE_ORIGINAL = True


# ---------------------------------------------------------------------------
# Define Music Conversion Functions
# ---------------------------------------------------------------------------

def find_ffmpeg() -> str | None:
    """Return the path to an ffmpeg executable, or None if unavailable."""

    # Prefer A System-Wide ffmpeg
    system = shutil.which("ffmpeg")
    if system:
        return system

    # Fall Back To The Binary Bundled With imageio-ffmpeg
    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None

def convert_to_mp3(FOLDER: Path) -> None:
    """Convert files pygame cannot play (m4a) into mp3 files.

    Each converted file is saved next to the original with the same name and
    an .mp3 extension. Files that already have an mp3 counterpart are skipped,
    so this is safe to run on every scan.

    Args:
        FOLDER (Path): Root directory of the music collection.

    Returns:
        None
    """

    # ffmpeg Is Required For Conversion
    ffmpeg = find_ffmpeg()
    if ffmpeg is None:
        print(f"[warn] ffmpeg not found, cannot convert {len(todo)} file(s)")
        return
    
    # Collect Files That Still Need Converting
    todo = [
        path for path in sorted(FOLDER.rglob("*"))
        if path.suffix.lower() in CONVERT_EXTENSIONS
        and not path.with_suffix(".mp3").exists()
    ]

    if not todo:
        return

    # ffmpeg Is Required For Conversion
    if shutil.which("ffmpeg") is None:
        print(f"[warn] ffmpeg not found, cannot convert {len(todo)} file(s)")
        return

    for path in todo:
        target = path.with_suffix(".mp3")
        temp = path.with_name(path.stem + ".part")   # Avoid leaving half-written mp3s

        result = subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error",
                "-i", str(path),
                "-vn",                          # Drop embedded cover art stream
                "-map_metadata", "0",           # Keep title, artist, etc.
                "-codec:a", "libmp3lame", "-q:a", "2",
                "-f", "mp3", str(temp),
            ],
            capture_output=True, text=True,
        )

        if result.returncode == 0:
            temp.replace(target)
            print(f"Converted: {path.name}")

            if DELETE_ORIGINAL:
                path.unlink()
        else:
            temp.unlink(missing_ok=True)
            print(f"Conversion failed for {path.name}: {result.stderr.strip()}")


# ---------------------------------------------------------------------------
# Define Music Reading And Storage Functions
# ---------------------------------------------------------------------------

def read_year(audio) -> int | None:
    """Extract the release year from a file's metadata.

    Checks the 'date' tag first, then 'originaldate' (which is the original
    release year for re-releases and compilations).

    Args:
        audio: Mutagen file object opened with easy=True, or None.

    Returns:
        int | None: Four-digit year, or None if the file has no usable date.
    """

    if audio is None:
        return None

    for key in ("date", "originaldate"):
        value = (audio.get(key) or [None])[0]
        match = re.match(r"\d{4}", str(value or ""))

        if match:
            return int(match.group())

    return None

def read_genre(audio) -> str | None:
    """Extract the genre from a file's metadata.

    Files can hold several genres, so only the first one is kept.

    Args:
        audio: Mutagen file object opened with easy=True, or None.

    Returns:
        str | None: Genre name, or None if the file has no genre tag.
    """

    if audio is None:
        return None

    value = (audio.get("genre") or [None])[0]
    value = str(value).strip() if value else ""

    return value or None

def read_track(path: Path) -> dict:
    """Extract track metadata from an audio file.

    Reads the title, artist, and duration from the file's metadata, falling
    back to the filename when metadata is missing.

    Args:
        path (Path): Path to the audio file.

    Returns:
        dict: Track metadata containing the title, artist, duration in
            seconds and formatted as MM:SS, and file modification time.
    """

    # Retrieve Audiofile From Path
    audio = MutagenFile(path, easy=True)

    # Initialise Variables
    title = artist = None
    length = 0.0

    # Retrieve Info From Metadata
    if audio is not None:
        length = audio.info.length
        title = (audio.get("title") or [None])[0]
        artist = (audio.get("artist") or [None])[0]

    # Fallback for files without metadata
    if not title or not artist:
        stem = path.stem.replace("_-_", " - ").replace("_", " ")

        if " - " in stem:
            guess_title, guess_artist = stem.split(" - ", 1)
            title = title or guess_title.strip()
            artist = artist or guess_artist.strip()

    return {
        "title": title or path.stem,
        "artist": artist or "Unknown",
        "year": read_year(audio),
        "genre": read_genre(audio),
        "length_seconds": round(length, 1),
        "length": f"{int(length // 60)}:{int(length % 60):02d}",
        "mtime": path.stat().st_mtime,
    }

def relative_key(path: Path, folder: Path) -> str:
    """Return a path relative to the library folder, using forward slashes.

    Relative keys keep library.json valid when the library is copied to
    another machine or the project folder moves. Forward slashes make the
    keys identical on Windows, Linux and the Raspberry Pi.

    Args:
        path (Path): Path to an audio file (absolute, or already relative).
        folder (Path): Root directory of the music collection.

    Returns:
        str: Path relative to the folder, or the path unchanged if it lies
            outside the folder (for example an index built on another machine).
    """

    # Define Path
    path = Path(path)

    try:
        return path.relative_to(folder).as_posix()
    
    except ValueError:
        return path.as_posix()

def update_library(FOLDER):
    """Scan a music folder and update its JSON library.

    Recursively scans for supported audio files, reuses cached metadata
    for unchanged files, and extracts metadata for new or modified files.
    Files that no longer exist are removed from the updated library.

    Args:
        FOLDER (Path): Root directory of the music collection.

    Returns:
        None: Saves the updated library to 'library.json' in the
            specified folder.
    """

    # Convert Unsupported Formats To mp3 Before Scanning
    convert_to_mp3(FOLDER)
    
    # Define File Path From Folder Name
    LIBRARY_FILE = FOLDER / "library.json"

    # Load existing library, or create an empty one
    if LIBRARY_FILE.exists():
        library = json.loads(LIBRARY_FILE.read_text(encoding="utf-8"))
        
    else:
        library = {}

    # Keep track of files that still exist in the music folder
    updated_library = {}

    # Scan all supported music files
    for path in sorted(FOLDER.rglob("*")):

        # Skip Unsupported Files
        if path.suffix.lower() not in EXTENSIONS:
            continue

        key = relative_key(path, FOLDER)
        mtime = path.stat().st_mtime

        # Reuse existing metadata if the file has not changed and has the newer fields
        entry = library.get(key)
        if (
            entry
            and entry["mtime"] == mtime
            and entry.get("year") is not None
            and "genre" in entry
        ):
            updated_library[key] = entry

        # Otherwise, read the metadata again
        else:
            try:
                track = read_track(path)

                # Keep Values You Filled In By Hand If The Tags Have None
                old = library.get(key, {})
                for field in ("year", "genre"):
                    if track[field] is None:
                        track[field] = old.get(field)

                updated_library[key] = track
                print(f"Read: {path.name}")

            except Exception as e:
                print(f"Skipped {path.name}: {e}")
    
    # Save the updated library
    LIBRARY_FILE.write_text(json.dumps(updated_library, indent=2, ensure_ascii=False), encoding="utf-8")

    # Print Completion Statement
    print(f"\n{len(updated_library)} Tracks Stored In {LIBRARY_FILE} ({len(updated_library) - len(library)} Updates)\n")

