"""
Create and edit playlists that sit next to the music library.

Playlists are stored in 'playlists.json' inside the library folder. They are
kept separate from 'library.json' because that file is rebuilt on every scan,
while playlists are data the user made by hand. Tracks are stored as paths
relative to the library folder (with forward slashes), so the file keeps
working when the library is copied to another machine.

run_cli() handles the playlist options of the command line: list and show
playlists, add tracks by search term, by --artist/--genre/--year filter or
interactively with --pick, remove tracks by search term or interactively with
--unpick, and delete a playlist. playlist_tracks() turns a playlist into Track
objects ready for the play queue, and report_missing() warns about playlist
tracks that are no longer in the library.
"""

# External Imports
import os
import re
import sys
import json
from pathlib import Path


# Define Playlist File And Display Settings
PLAYLISTS_FILE = "playlists.json"
PICK_LIMIT = 1000             # Maximum Search Results Shown At Once In --pick
PREVIEW_LIMIT = 10          # Maximum Tracks Listed After An Add Or Remove


class PlaylistError(Exception):
    """A problem the user can fix (unknown playlist, bad year, damaged file)."""


# ---------------------------------------------------------------------------
# Define Helper Functions
# ---------------------------------------------------------------------------

def _relative(path: Path, folder: Path) -> str:
    """Return a path relative to the library folder, with forward slashes."""

    try:
        return Path(path).relative_to(folder).as_posix()
    except ValueError:
        # Library JSON Was Built Somewhere Else -> Keep The Path As It Is
        return Path(path).as_posix()

def _to_int(value) -> int | None:
    """Convert a year to an int, treating anything unusable as unknown."""

    try:
        return int(value)
    except (TypeError, ValueError):
        return None

def _label(track: dict) -> str:
    # Tracks Missing From The Library Have No Artist, So Only Their Name Is Shown
    return f"{track['artist']} - {track['title']}" if track["artist"] else track["title"]

def _print_tracks(sign: str, tracks: list[dict]) -> None:
    """Print up to PREVIEW_LIMIT tracks, each marked with a + or - sign."""

    for track in tracks[:PREVIEW_LIMIT]:
        print(f"  {sign} {_label(track)}")

    if len(tracks) > PREVIEW_LIMIT:
        print(f"    ... and {len(tracks) - PREVIEW_LIMIT} more")


# ---------------------------------------------------------------------------
# Define Reading And Storage Functions
# ---------------------------------------------------------------------------

def load_index(folder: Path) -> list[dict]:
    """Read library.json into a flat list of searchable track dicts.

    Tracks whose files no longer exist are left out, so nothing missing can
    be added to a playlist.

    Args:
        folder (Path): Library folder (the one holding library.json).

    Returns:
        list[dict]: Tracks with 'key' (path relative to the folder), 'title',
            'artist', 'year' and 'genre', sorted by artist and then title.
    """

    library_file = folder / "library.json"
    if not library_file.exists():
        raise PlaylistError(f"{library_file} not found. Run: python src/main.py --update")

    data = json.loads(library_file.read_text(encoding="utf-8"))

    index = []
    for path_str, info in data.items():
        path = folder / path_str            # Relative Keys Resolve Here, Old Absolute Ones Stay As They Are
        if not path.is_file():
            continue

        index.append({
            "key": _relative(path, folder),
            "title": info.get("title") or path.stem,
            "artist": info.get("artist") or "Unknown",
            "year": _to_int(info.get("year")),
            "genre": info.get("genre") or "",
        })

    index.sort(key=lambda t: (t["artist"].lower(), t["title"].lower()))
    return index

def load_playlists(folder: Path) -> dict:
    """Load playlists.json, or return an empty structure if it doesn't exist.

    A damaged file raises an error instead of being replaced, so a typo in a
    hand-edited file can never wipe out the playlists.
    """

    file = folder / PLAYLISTS_FILE
    if not file.exists():
        return {"version": 1, "playlists": {}}

    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        if not isinstance(data["playlists"], dict):
            raise TypeError("'playlists' must be an object")

    except (json.JSONDecodeError, KeyError, TypeError) as e:
        raise PlaylistError(f"{file} is not valid ({e}). Fix or delete it, then try again.") from e

    return data

def save_playlists(folder: Path, data: dict) -> None:
    """Save playlists.json atomically, so a power cut can't leave half a file."""

    file = folder / PLAYLISTS_FILE
    temp = file.with_name(file.name + ".part")

    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temp, file)

def _find_name(data: dict, name: str) -> str | None:
    """Find an existing playlist by name, ignoring upper/lower case."""

    for existing in data["playlists"]:
        if existing.lower() == name.lower():
            return existing

    return None

def _unknown(data: dict, name: str) -> str:
    """Build the error message for a playlist that doesn't exist."""

    names = ", ".join(sorted(data["playlists"], key=str.lower)) or "none yet"
    return f"No playlist called '{name}'. Existing playlists: {names}"

def _keys_of(folder: Path, name: str) -> set[str]:
    """Return the track keys already in a playlist (empty if it doesn't exist)."""

    data = load_playlists(folder)
    found = _find_name(data, name)
    return set(data["playlists"][found]["tracks"]) if found else set()

def _members(entry: dict, folder: Path) -> list[dict]:
    """Return a playlist's tracks as dicts, in playlist order.

    Tracks whose files are no longer in the library get a stand-in (no
    artist, the path as title) so they can still be listed and removed.
    """

    by_key = {t["key"]: t for t in load_index(folder)}

    return [
        by_key.get(key) or {"key": key, "title": key, "artist": "", "year": None, "genre": ""}
        for key in entry["tracks"]
    ]


# ---------------------------------------------------------------------------
# Define Track Selection Functions
# ---------------------------------------------------------------------------

def parse_year_range(text: str) -> tuple[int, int]:
    """Turn '1999', '1990-1999', '1990-' or '-1999' into (first, last)."""

    match = re.fullmatch(r"\s*(\d{4})?\s*(-)?\s*(\d{4})?\s*", text)
    if not match or not (match.group(1) or match.group(3)):
        raise PlaylistError(f"Invalid year '{text}' (use 1999, 1990-1999, 1990- or -1999)")

    start, dash, end = match.groups()

    if not dash:
        if end:
            raise PlaylistError(f"Invalid year '{text}' (use 1999, 1990-1999, 1990- or -1999)")
        return int(start), int(start)

    return (int(start) if start else 0), (int(end) if end else 9999)

def apply_filters(tracks: list[dict], artist=None, genre=None, year=None) -> list[dict]:
    """Keep only the tracks that match every filter that was given.

    Artist and genre match on part of the name, ignoring upper/lower case.
    Tracks without a year are left out when a year filter is used.
    """

    if artist:
        tracks = [t for t in tracks if artist.lower() in t["artist"].lower()]

    if genre:
        tracks = [t for t in tracks if genre.lower() in t["genre"].lower()]

    if year:
        low, high = parse_year_range(year)
        tracks = [t for t in tracks if t["year"] is not None and low <= t["year"] <= high]

    return tracks

def match_query(query: str, tracks: list[dict], folder: Path) -> list[dict]:
    """Find the tracks that match one search term.

    A term can be:
      - a file or folder path (for example dragged into the terminal),
      - part of 'Artist - Title', or
      - part of the path inside the library folder (so 'jazz/' adds a folder).

    Args:
        query (str): The search term.
        tracks (list[dict]): Tracks to search in.
        folder (Path): Library folder, used to resolve real paths.

    Returns:
        list[dict]: All matching tracks.
    """

    query = query.strip()
    if not query:
        return []

    # A Real Path Inside The Library Folder (Only Tried When It Looks Like A Path)
    if "/" in query or os.sep in query:
        path = Path(query).expanduser()

        if path.exists():
            try:
                relative = path.resolve().relative_to(folder.resolve()).as_posix()
            except ValueError:
                print(f"[warn] '{query}' is not inside {folder}")
                return []

            if path.is_dir():
                prefix = "" if relative == "." else relative.rstrip("/") + "/"
                return [t for t in tracks if t["key"].startswith(prefix)]

            return [t for t in tracks if t["key"] == relative]

    # Otherwise Search The Names And The Path Inside The Library
    needle = query.lower()
    return [
        t for t in tracks
        if needle in _label(t).lower() or needle in t["key"].lower()
    ]

def parse_selection(text: str, count: int) -> list[int] | None:
    """Turn '1,3,5-7' into zero-based positions, or None if it can't be read."""

    picks = []
    for part in text.replace(" ", "").split(","):
        if not part:
            continue

        match = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not match:
            return None

        low = int(match.group(1))
        high = int(match.group(2) or low)

        if low < 1 or low > high or high > count:
            return None

        picks.extend(range(low - 1, high))

    return picks

def pick_tracks(candidates: list[dict], folder: Path, taken: set[str]) -> list[dict]:
    """Let the user search and tick off tracks in the terminal.

    Args:
        candidates (list[dict]): Tracks that may be chosen.
        folder (Path): Library folder.
        taken (set[str]): Keys already in the playlist (shown with a *).

    Returns:
        list[dict]: The tracks chosen during this session.
    """

    taken = set(taken)
    chosen = {}

    print("Type part of a title, artist or folder to search.")
    print("Use * to list everything, or press Enter on an empty line to finish.")

    try:
        while True:
            query = input("\nSearch: ").strip()
            if not query:
                break

            matches = candidates if query == "*" else match_query(query, candidates, folder)
            if not matches:
                print("  No matches.")
                continue

            # Show Numbered Results, Marking Tracks That Are Already Selected
            shown = matches[:PICK_LIMIT]
            for number, track in enumerate(shown, 1):
                mark = "*" if track["key"] in taken else " "
                print(f"  {number:>3}. {mark} {_label(track)}")

            if len(matches) > len(shown):
                print(f"  ... and {len(matches) - len(shown)} more, refine your search to see them")

            answer = input(f"Add which? (e.g. 1,3,5-7 | a = all ({len(matches)} tracks) | Enter = none): ").strip().lower()

            if not answer:
                continue

            if answer in {"a", "all"}:
                picked = matches
            else:
                positions = parse_selection(answer, len(shown))
                if positions is None:
                    print("  Not understood, nothing added.")
                    continue
                picked = [shown[i] for i in positions]

            for track in picked:
                chosen[track["key"]] = track
                taken.add(track["key"])

            print(f"  Selected {len(picked)} (total this session: {len(chosen)})")

    except (EOFError, KeyboardInterrupt):
        print()

    return list(chosen.values())

def pick_removals(members: list[dict], name: str, folder: Path) -> list[dict]:
    """Let the user choose which tracks to remove from a playlist.

    The playlist is listed with its own position numbers (the same ones
    --show prints), so a number always means the same track, even after
    searching. Nothing is removed until the user confirms at the end, and
    Ctrl+C or a closed input cancels everything.

    Args:
        members (list[dict]): The playlist's tracks, in playlist order.
        name (str): Playlist name, used in the prompts.
        folder (Path): Library folder.

    Returns:
        list[dict]: The tracks to remove (empty if nothing was chosen or the
            user cancelled).
    """

    numbered = list(enumerate(members, 1))      # [(position, track), ...]
    view = numbered                             # What Is Currently Listed
    marked = {}                                 # Position -> Track Chosen For Removal

    print(f"Playlist '{name}' ({len(members)} tracks). The numbers are the playlist positions.")

    try:
        while True:
            # List The Current View, Marking Tracks Chosen For Removal With An x
            shown = view[:PICK_LIMIT]
            for position, track in shown:
                mark = "x" if position in marked else " "
                note = "" if track["artist"] else "  (missing from library)"
                print(f"  {position:>3}. {mark} {_label(track)}{note}")

            if len(view) > len(shown):
                print(f"  ... and {len(view) - len(shown)} more, use s to search for them")

            answer = input(f"Remove which? (e.g. 3,7,10-12 | a = all {len(view)} listed | s = search | Enter = done): ").strip().lower()

            if not answer:
                break

            # Narrow The List Down With A Search (Numbers Keep Their Playlist Positions)
            if answer == "s":
                query = input("Search (Enter = whole playlist): ").strip()

                if not query:
                    view = numbered
                    continue

                keys = {t["key"] for t in match_query(query, members, folder)}
                found = [(position, track) for position, track in numbered if track["key"] in keys]

                if found:
                    view = found
                else:
                    print("  No matches.")
                continue

            # Mark Everything That Is Currently Listed
            if answer in {"a", "all"}:
                for position, track in view:
                    marked[position] = track
                continue

            # Mark By Number, But Only Tracks That Are Listed Right Now
            indexes = parse_selection(answer, len(members))
            visible = {position for position, _ in shown}

            if indexes is None or any(i + 1 not in visible for i in indexes):
                print("  Not understood, nothing marked (use the numbers that are listed).")
                continue

            for i in indexes:
                marked[i + 1] = members[i]

        if not marked:
            return []

        # Show What Will Go And Ask Once More Before Anything Is Removed
        chosen = [marked[position] for position in sorted(marked)]
        print(f"\nTo remove from '{name}':")
        _print_tracks("-", chosen)

        if input(f"Remove {len(chosen)} track(s)? [y/N] ").strip().lower() not in {"y", "yes"}:
            return []

        return chosen

    except (EOFError, KeyboardInterrupt):
        print()
        return []


# ---------------------------------------------------------------------------
# Define Playlist Editing Functions
# ---------------------------------------------------------------------------

def add_tracks(folder: Path, name: str, tracks: list[dict]) -> tuple[str, bool, list[dict], int]:
    """Add tracks to a playlist, creating the playlist if needed.

    Tracks that are already in the playlist are skipped, so adding the same
    thing twice is harmless.

    Returns:
        tuple: (playlist name, whether it was newly created, tracks added,
            number of tracks skipped because they were already in it)
    """

    data = load_playlists(folder)
    found = _find_name(data, name)
    created = found is None
    name = found or name

    entry = data["playlists"].setdefault(name, {"tracks": []})
    present = set(entry["tracks"])

    added = [t for t in tracks if t["key"] not in present]
    entry["tracks"].extend(t["key"] for t in added)

    save_playlists(folder, data)
    return name, created, added, len(tracks) - len(added)

def remove_tracks(folder: Path, name: str, queries: list[str]) -> tuple[str, list[dict]]:
    """Remove every track matching any of the search terms from a playlist.

    Tracks whose files have gone missing can still be removed by matching
    their path.
    """

    data = load_playlists(folder)
    found = _find_name(data, name)
    if found is None:
        raise PlaylistError(_unknown(data, name))

    entry = data["playlists"][found]

    # Only Search Inside The Playlist Itself
    members = _members(entry, folder)

    removed = {}
    for query in queries:
        matches = match_query(query, members, folder)
        if not matches:
            print(f"[warn] Nothing in '{found}' matches '{query}'")
        for track in matches:
            removed[track["key"]] = track

    entry["tracks"] = [key for key in entry["tracks"] if key not in removed]
    save_playlists(folder, data)
    return found, list(removed.values())

def remove_keys(folder: Path, name: str, keys: set[str]) -> str:
    """Remove the tracks with these keys from a playlist and return its name."""

    data = load_playlists(folder)
    found = _find_name(data, name)
    if found is None:
        raise PlaylistError(_unknown(data, name))

    entry = data["playlists"][found]
    entry["tracks"] = [key for key in entry["tracks"] if key not in keys]

    save_playlists(folder, data)
    return found

def delete_playlist(folder: Path, name: str) -> None:
    """Delete a whole playlist after asking for confirmation."""

    data = load_playlists(folder)
    found = _find_name(data, name)
    if found is None:
        raise PlaylistError(_unknown(data, name))

    count = len(data["playlists"][found]["tracks"])

    try:
        answer = input(f"Delete playlist '{found}' ({count} tracks)? [y/N] ")
    except (EOFError, KeyboardInterrupt):
        answer = ""

    if answer.strip().lower() not in {"y", "yes"}:
        print("Cancelled.")
        return

    del data["playlists"][found]
    save_playlists(folder, data)
    print(f"Deleted playlist '{found}'")

def list_playlists(folder: Path) -> None:
    """Print every playlist with its number of tracks."""

    data = load_playlists(folder)

    if not data["playlists"]:
        print("No playlists yet. Create one with: --playlist NAME --add <songs>")
        return

    for name in sorted(data["playlists"], key=str.lower):
        print(f"  {name} ({len(data['playlists'][name]['tracks'])} tracks)")

def show_playlist(folder: Path, name: str) -> None:
    """Print the tracks of one playlist in order."""

    data = load_playlists(folder)
    found = _find_name(data, name)
    if found is None:
        raise PlaylistError(_unknown(data, name))

    by_key = {t["key"]: t for t in load_index(folder)}
    keys = data["playlists"][found]["tracks"]

    print(f"\n{found} ({len(keys)} tracks)")
    for number, key in enumerate(keys, 1):
        track = by_key.get(key)
        text = _label(track) if track else f"{key}  (missing from library)"
        print(f"  {number:>3}. {text}")
    print()


# ---------------------------------------------------------------------------
# Define Playback And Maintenance Functions
# ---------------------------------------------------------------------------

def playlist_tracks(folder: Path, name: str, tracks: list) -> list:
    """Turn a playlist into Track objects, in playlist order.

    Args:
        folder (Path): Library folder.
        name (str): Playlist name (upper/lower case is ignored).
        tracks (list[Track]): Everything returned by player.load_library().

    Returns:
        list[Track]: The playlist's tracks that still exist, ready to be
            passed to PlayQueue.
    """

    data = load_playlists(folder)
    found = _find_name(data, name)
    if found is None:
        raise PlaylistError(_unknown(data, name))

    by_key = {_relative(t.path, folder): t for t in tracks}

    result = []
    for key in data["playlists"][found]["tracks"]:
        track = by_key.get(key)

        if track is None:
            print(f"[warn] playlist '{found}': skipping missing track {key}")
        else:
            result.append(track)

    return result

def report_missing(folder: Path) -> None:
    """Warn about playlist entries that are no longer in the library.

    Run after a scan, which drops deleted files from library.json. The
    entries stay in the playlists (in case a drive was simply unplugged) and
    can be removed with --remove.
    """

    if not (folder / PLAYLISTS_FILE).exists():
        return

    try:
        data = load_playlists(folder)
        keys = {t["key"] for t in load_index(folder)}

    except PlaylistError as e:
        print(f"[warn] {e}")
        return

    for name, entry in data["playlists"].items():
        gone = [key for key in entry["tracks"] if key not in keys]

        if gone:
            print(f"[warn] playlist '{name}' has {len(gone)} track(s) that are no longer in the library:")
            for key in gone[:PREVIEW_LIMIT]:
                print(f"         {key}")


# ---------------------------------------------------------------------------
# Define Command-Line Handler
# ---------------------------------------------------------------------------

def _dispatch(args, folder: Path) -> None:
    if args.list_playlists:
        list_playlists(folder)
        return

    name = (args.playlist or "").strip()
    if not name:
        raise PlaylistError("The playlist name cannot be empty")

    if args.delete:
        delete_playlist(folder, name)
        return

    acted = False
    filtering = bool(args.artist or args.genre or args.year)

    # Add Tracks: By Search Term, By Filter, Or Interactively
    if args.add is not None or args.pick:
        acted = True

        candidates = apply_filters(load_index(folder), args.artist, args.genre, args.year)
        chosen = {}

        if args.add:
            for term in args.add:
                matches = match_query(term, candidates, folder)

                if not matches:
                    print(f"[warn] Nothing matches '{term}'")
                for track in matches:
                    chosen[track["key"]] = track

        elif args.add is not None and filtering:
            chosen.update({t["key"]: t for t in candidates})

        elif args.add is not None and not args.pick:
            raise PlaylistError("--add needs something to add: search terms, file paths, or --artist/--genre/--year")

        if args.pick:
            for track in pick_tracks(candidates, folder, _keys_of(folder, name) | set(chosen)):
                chosen[track["key"]] = track

        if chosen:
            name, created, added, already = add_tracks(folder, name, list(chosen.values()))

            if created:
                print(f"Created playlist '{name}'")
            if added:
                print(f"Added {len(added)} track(s) to '{name}':")
                _print_tracks("+", added)
            if already:
                print(f"{already} track(s) were already in '{name}'")
        else:
            print("Nothing added.")

    # Remove Tracks
    if args.remove:
        acted = True

        name, removed = remove_tracks(folder, name, args.remove)

        if removed:
            print(f"Removed {len(removed)} track(s) from '{name}':")
            _print_tracks("-", removed)

    # Remove Tracks By Choosing Them From A Numbered List
    if args.unpick:
        acted = True

        data = load_playlists(folder)
        found = _find_name(data, name)
        if found is None:
            raise PlaylistError(_unknown(data, name))

        members = _members(data["playlists"][found], folder)

        if not members:
            print(f"'{found}' has no tracks to remove.")
        else:
            chosen = pick_removals(members, found, folder)

            if chosen:
                name = remove_keys(folder, found, {t["key"] for t in chosen})
                print(f"Removed {len(chosen)} track(s) from '{name}'")
            else:
                print("Nothing removed.")
    
    # Show The Playlist When Nothing Else Was Requested
    if not acted:
        show_playlist(folder, name)

def run_cli(args, folder: Path) -> None:
    """Carry out the playlist options given on the command line.

    Prints a short message and exits if something the user can fix goes wrong,
    for example an unknown playlist name or an invalid --year.

    Args:
        args: Parsed arguments from main.py.
        folder (Path): Library folder (holding library.json and playlists.json).
    """

    try:
        _dispatch(args, folder)

    except PlaylistError as e:
        sys.exit(f"[error] {e}")
