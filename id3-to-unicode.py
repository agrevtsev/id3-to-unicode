#!/usr/bin/env python3
#
# id3_to_unicode.py -- change encoding of MP3 ID3 tags to Unicode
# Python 3 port of the original Python 2 script.

import argparse
import os
import sys
import warnings
from pathlib import Path

print("= id3_to_unicode.py = change encoding of mp3 ID3 tags to unicode, '-h' for help")

try:
    import chardet
    import eyed3
    import eyed3.id3
    import eyed3.mp3
except ImportError as e:
    missing = getattr(e, "name", None) or str(e).split()[-1]
    print(f"please, install {missing}", file=sys.stderr)
    print("example: python3 -m pip install eyeD3 chardet", file=sys.stderr)
    sys.exit(1)

warnings.filterwarnings("ignore", category=UnicodeWarning)

HELP_TEXT = """
id3_to_unicode.py -- searches directories for .mp3 files,
extracts ID3 tags and converts them to Unicode where possible.

-r    search recursively (by default -- current directory only)
-u    update mp3 files (by default -- perform 'dry run')
-o    overwrite tags from Artist/Album/Title directory structure
-h    print help

The encoding statistics are calculated in every directory and easy
cases are processed automatically. However, if statistics show
there are several potential candidates for the proper encoding,
the selection options/probabilities are given to the user.

Wrong encoding choice usually results in encoding errors, therefore,
please use 'dry run' mode until you figure out the proper encoding,
and only then use '-u' option to actually modify your files.

Separate directories may have different ID3 tag encodings, but
all files within the same directory are supposed to share the same
encoding.

Missing ID3 tags are recreated from the file and/or directory names.
For that purpose your music collection is supposed to be sorted by
Artist/Album in separate directories, for example:

    /home/user/Music/Artist/Album 2003/01 Song Title.mp3

Please back up your .mp3 files before processing.
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert MP3 ID3 tag text to Unicode.",
        add_help=False,
    )
    parser.add_argument("path", nargs="?", default=".")
    parser.add_argument("-r", action="store_true", dest="recursive", help="search recursively")
    parser.add_argument("-u", action="store_true", dest="update_files", help="update MP3 files")
    parser.add_argument("-o", action="store_true", dest="overwrite_tags", help="overwrite tags from path")
    parser.add_argument("-h", action="store_true", dest="help", help="print help")
    args = parser.parse_args()
    if args.help:
        print(HELP_TEXT)
        sys.exit(0)
    return args


def text_to_raw_bytes(value) -> bytes:
    """
    Reconstruct the original 8-bit byte string from text returned by eyeD3.

    The old Python 2 script used chr(ord(char)) over a unicode string.
    In Python 3 the equivalent is usually latin-1 encoding, because it maps
    code points 0..255 directly to byte values 0x00..0xff.
    """
    if value is None:
        return b""
    if isinstance(value, bytes):
        return value

    value = str(value)
    try:
        return value.encode("latin-1")
    except UnicodeEncodeError:
        # Already real Unicode text; keep it usable for chardet/comparison.
        return value.encode("utf-8", errors="replace")


def decode_raw_text(value, encoding: str) -> str:
    if value is None:
        return ""

    raw = text_to_raw_bytes(value)
    if not raw:
        return ""

    try:
        return raw.decode(encoding)
    except Exception:
        # Bad encoding guess; preserve the original tag text.
        return str(value)


def is_mp3_file(file_name: str) -> bool:
    try:
        return bool(eyed3.mp3.isMp3File(file_name))
    except AttributeError:
        return eyed3.load(file_name) is not None


def load_or_create_tag(file_name: str):
    audio = eyed3.load(file_name)
    if audio is None:
        return None
    if audio.tag is None:
        audio.initTag(version=eyed3.id3.ID3_V2_4)
    return audio.tag


def title_from_filename(file_name: str) -> str:
    title = Path(file_name).stem
    if len(title) >= 3 and title[:2].isdigit() and title[2] == " ":
        title = title[3:]
    return title


def convert(file_name: str, encoding: str, update_files: bool, overwrite_tags: bool) -> None:
    print(file_name, end=" ")

    if not is_mp3_file(file_name):
        print(": not an MP3 file")
        return

    tag = load_or_create_tag(file_name)
    if tag is None:
        print(": could not read MP3 metadata")
        return

    artist_raw = text_to_raw_bytes(tag.artist)
    album_raw = text_to_raw_bytes(tag.album)
    title_raw = text_to_raw_bytes(tag.title)
    original = artist_raw + album_raw + title_raw

    artist = decode_raw_text(tag.artist, encoding)
    album = decode_raw_text(tag.album, encoding)
    title = decode_raw_text(tag.title, encoding)

    abs_path = Path(file_name).resolve()

    if overwrite_tags or not title:
        title = title_from_filename(file_name)

    if overwrite_tags or not album:
        album = abs_path.parent.name

    if overwrite_tags or not artist:
        artist = abs_path.parent.parent.name

    converted = (artist + album + title).encode("utf-8", errors="replace")

    if original != converted:
        if update_files:
            tag.artist = artist
            tag.album = album
            tag.title = title
            tag.save(version=eyed3.id3.ID3_V2_4, encoding="utf-8")
        print("->", end=" ")
    else:
        print("==", end=" ")

    print(f"{artist} : {album} : {title}")


def collect_stats(file_name: str, stats: dict[str, float], overwrite_tags: bool) -> None:
    if not is_mp3_file(file_name):
        print(file_name, ": not an MP3 file")
        return

    tag = load_or_create_tag(file_name)
    if tag is None:
        return

    for value in (tag.artist, tag.album, tag.title):
        raw = text_to_raw_bytes(value)
        if not raw:
            continue

        detected = chardet.detect(raw)
        encoding = detected.get("encoding") or "None"
        confidence = float(detected.get("confidence") or 0.0)

        if encoding == "ascii" and not overwrite_tags:
            continue

        stats[encoding] = stats.get(encoding, 0.0) + confidence


def select_encoding(stats: list[tuple[float, str]], root: str) -> str:
    if len(stats) == 1:
        return stats[0][1]

    if stats[0][0] - stats[1][0] > 40:
        return stats[0][1]

    stats = [item for item in stats if item[1] != "None"]
    if not stats:
        return "utf-8"

    print(f"{root}: several encodings are possible:")
    for idx, (probability, encoding) in enumerate(stats, start=1):
        print(f"{idx}. {encoding} ({probability:5.2f}%)")

    while True:
        try:
            selected = int(input(f"select encoding (1..{len(stats)}): ")) - 1
            encoding = stats[selected][1]
            print(encoding, "selected")
            return encoding
        except (ValueError, IndexError):
            pass


def main() -> int:
    args = parse_args()

    try:
        for root, _dirs, files in os.walk(args.path):
            if not files:
                continue

            stats: dict[str, float] = {}
            for name in files:
                if name.lower().endswith(".mp3"):
                    collect_stats(os.path.join(root, name), stats, args.overwrite_tags)

            if stats:
                ranked = sorted(((score, enc) for enc, score in stats.items()), reverse=True)
                total = sum(score for score, _enc in ranked) + 0.0001
                ranked = [(score * 100 / total, enc) for score, enc in ranked]

                encoding = select_encoding(ranked, root)
                for name in files:
                    if name.lower().endswith(".mp3"):
                        convert(os.path.join(root, name), encoding, args.update_files, args.overwrite_tags)
            else:
                print(root, ": nothing to convert or already in unicode/ascii", end=" ")

            print()
            if not args.recursive:
                break

    except KeyboardInterrupt:
        print("Ctrl/C was pressed, aborting...")
        return 130

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
