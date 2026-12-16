#!/usr/local/bin/python3
__author__ = 'Louis Volant'
__version__ = 1.4

TARGET_BITRATE = "160K"
# Output bitrate floor (kbps). Values above 10 are treated as kbps and clamped
# up to this minimum so a lossy source is not re-encoded at a lower rate.
MIN_TARGET_BITRATE_KBPS = 160
BASE_OUTPUT_FILENAME = "output.mp3"

import argparse
import concurrent.futures
import logging
import os
import re
import sys
import subprocess
import tempfile
from pathlib import Path

try:
    import yt_dlp
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "yt-dlp is required. Install with: pip install -U yt-dlp"
    ) from exc


# README
# execute with
# python3 -m venv myenv
# source myenv/bin/activate
# pip install -r requirements.txt
# NOTE : if getting HTTP 403 Forbidden from Youtube, execute : pip install -U yt-dlp
# OR if still not working : python3 -m pip install -U --pre "yt-dlp[default]"
# To fully reset the virtual environment (one-liner):
# deactivate; rm -rf myenv ; python3 -m venv myenv ; source myenv/bin/activate ; pip install -r requirements.txt
# python3 youtube2mp3.py -u 'YOUR_YOUTUBE_VIDEO_URL' -n
# Or with video ID:
# python3 youtube2mp3.py --video_id 'YOUR_YOUTUBE_VIDEO_ID' -n
# Multiple IDs or URLs in parallel (comma or semicolon separated):
# python3 youtube2mp3.py "id1,id2,id3;id4" -n
# Or with -v / -u:
# python3 youtube2mp3.py -v "id1,id2,id3;id4" -n
# Invert title and artist (e.g. "Title - Artist" -> "Artist - Title"):
# python3 youtube2mp3.py -v 'VIDEO_ID' -i
# Optional browser cookies (only if needed, e.g. for age-restricted videos):
# python3 youtube2mp3.py -v 'VIDEO_ID' -c
# Background (returns immediately):
# python3 youtube2mp3.py -v 'VIDEO_ID' -n -b
# Once finished, simply deactivate the virtual environment using "deactivate"


def extract_targets(raw_inputs):
    """Extract and split video IDs or URLs from strings or lists.

    Supports comma (,) and semicolon (;) separators:
        'id1,id2,id3;id4' -> ['id1', 'id2', 'id3', 'id4']
    Deduplicates identical entries while preserving order.
    """
    if isinstance(raw_inputs, str):
        raw_inputs = [raw_inputs]
    targets = []
    seen = set()
    for entry in raw_inputs:
        if not entry:
            continue
        parts = re.split(r"[,;]+", entry)
        for part in parts:
            clean = part.strip().strip("'\"")
            if clean and clean not in seen:
                seen.add(clean)
                targets.append(clean)
    return targets


def sanitize_filename(input_str):
    """Remove invalid characters from a filename stem."""
    if input_str is None:
        return ""
    result = input_str.replace("|", "-")
    result = re.sub(r'[<>:"/\\|?*]', "", result)
    result = re.sub(r"\s+", " ", result)
    result = re.sub(r"\s*-\s*-+\s*", " - ", result)
    return result.strip()


def normalize_audio_quality(audio_quality):
    """Convert CLI values like 160K to yt-dlp preferredquality (160).

    Values <= 10 are ffmpeg VBR quality presets (``-q:a``), not bitrates, and
    are passed through untouched. Any explicit bitrate below
    MIN_TARGET_BITRATE_KBPS is clamped up to it.
    """
    default = str(MIN_TARGET_BITRATE_KBPS)
    if audio_quality is None:
        return default
    value = str(audio_quality).strip().upper().rstrip("K")
    if not value:
        return default
    try:
        numeric = float(value)
    except ValueError:
        return default
    # <= 10 means a VBR quality preset, keep it as-is.
    if numeric > 10 and numeric < MIN_TARGET_BITRATE_KBPS:
        return default
    return value


def invert_title_parts(title):
    """Swap the two parts of a 'Title - Artist' string around its separator.

    Prefers splitting on a spaced dash (' - ', ' – ', ' — ') so hyphenated
    words are preserved, falling back to any dash if no spaced dash is present.
    """
    if not title:
        return ""
    parts = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return f"{parts[1].strip()} - {parts[0].strip()}"
    parts = re.split(r"[-–—]", title, maxsplit=1)
    if len(parts) == 2 and parts[0].strip() and parts[1].strip():
        return f"{parts[1].strip()} - {parts[0].strip()}"
    return title


def build_output_path(
    info,
    add_account_name=False,
    artist=None,
    invert=False,
    video_ref=None,
):
    """Build the final .mp3 path from extracted metadata (no extra network calls)."""
    title = sanitize_filename(info.get("title") or "")
    if invert and title:
        title = invert_title_parts(title)

    filename_parts = []

    if add_account_name:
        channel = sanitize_filename(
            info.get("channel") or info.get("uploader") or info.get("creator") or ""
        )
        if channel:
            filename_parts.append(channel)

    if artist:
        sanitized_artist = sanitize_filename(artist)
        if sanitized_artist:
            filename_parts.append(sanitized_artist)

    if title:
        filename_parts.append(title)
        stem = " - ".join(filename_parts)
        return f"{stem}.mp3"

    logging.error(
        "Could not retrieve a valid title for %s. Using a default filename.",
        video_ref or "video",
    )
    fallback = sanitize_filename(video_ref) or "output"
    return f"output_{fallback}.mp3"


def get_shared_cookiejar(browser="chrome"):
    """Extract browser cookies once to be reused across concurrent downloads."""
    if not browser:
        return None
    try:
        with yt_dlp.YoutubeDL({
            "cookiesfrombrowser": (browser,),
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
        }) as ydl:
            cj = ydl.cookiejar
            logging.info("Extracted %d cookies from %s", len(cj), browser)
            return cj
    except Exception as exc:
        logging.warning("Could not pre-load cookies from %s: %s", browser, exc)
        return None


def _export_shared_cookiefile(browser="chrome"):
    """Extract browser cookies once into a temporary Netscape cookie file."""
    cj = get_shared_cookiejar(browser)
    if cj is None:
        return None
    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt", prefix="yt2mp3_cookies_", delete=False
    )
    tmp_path = tmp.name
    tmp.close()
    try:
        cj.save(tmp_path, ignore_discard=True, ignore_expires=True)
        return tmp_path
    except Exception as exc:
        logging.warning("Could not save shared cookies to temp file: %s", exc)
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        return None


def _is_auth_required_error(exc):
    """Return True if yt-dlp failed because YouTube requires authentication/age check."""
    msg = str(exc).lower()
    return any(
        needle in msg
        for needle in (
            "sign in to confirm your age",
            "age-restricted",
            "use --cookies-from-browser",
            "sign in to confirm you",
        )
    )


def download_youtube_audio(
    url,
    audio_quality=TARGET_BITRATE,
    add_account_name=False,
    artist=None,
    invert=False,
    cookiefile=None,
    cookies_from_browser=None,
):
    """
    Single-pass download:
    1) extract_info(download=False) — one YouTube metadata fetch
    2) process_ie_result(info, download=True) — reuses the same info dict
       (no second webpage/player/API round-trip for metadata)
    """
    quality = normalize_audio_quality(audio_quality)

    # Progress stays visible for the download phase.
    base_opts = {
        "format": "bestaudio/best",
        "noplaylist": True,
        "noprogress": False,
        "quiet": False,
        "no_warnings": False,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": quality,
            }
        ],
        # Keep original audio container only until MP3 extraction finishes.
        "keepvideo": False,
        # YouTube now requires a JS challenge solver (EJS) backed by Deno/Node.
        # This allows yt-dlp to download the solver script from GitHub on first run.
        # See: https://github.com/yt-dlp/yt-dlp/wiki/EJS
        "remote_components": ["ejs:github"],
    }

    if cookiefile:
        base_opts["cookiefile"] = cookiefile
    elif cookies_from_browser:
        base_opts["cookiesfrombrowser"] = (cookies_from_browser,)

    try:
        with yt_dlp.YoutubeDL(base_opts) as ydl:
            # --- pass 1: metadata only (single network extraction) ---
            info = ydl.extract_info(url, download=False)
            if not info:
                raise RuntimeError(f"No metadata returned for {url}")

            # Playlists should not happen with noplaylist, but be defensive.
            if info.get("_type") == "playlist" and info.get("entries"):
                info = next((e for e in info["entries"] if e), None)
                if not info:
                    raise RuntimeError(f"Empty playlist result for {url}")

            output_path = build_output_path(
                info,
                add_account_name=add_account_name,
                artist=artist,
                invert=invert,
                video_ref=url,
            )
            # Stem only; %(ext)s is filled by yt-dlp then replaced by ExtractAudio (mp3)
            stem = str(Path(output_path).with_suffix(""))
            ydl.params["outtmpl"] = {"default": f"{stem}.%(ext)s"}

            logging.info("Processing: %s and storing to %s", url, output_path)

            # --- pass 2: download using already-extracted info (no re-fetch) ---
            ydl.process_ie_result(info, download=True)
    except yt_dlp.utils.DownloadError as exc:
        if not cookiefile and not cookies_from_browser and _is_auth_required_error(exc):
            logging.info(
                "Authentication required for %s; retrying with Chrome browser cookies...",
                url,
            )
            return download_youtube_audio(
                url,
                audio_quality=audio_quality,
                add_account_name=add_account_name,
                artist=artist,
                invert=invert,
                cookies_from_browser="chrome",
            )
        raise

    print(f"Audio has been downloaded and converted to {output_path}")
    return output_path


def download_multiple_youtube_audio(
    urls,
    audio_quality=TARGET_BITRATE,
    add_account_name=False,
    artist=None,
    invert=False,
    cookies_from_browser=None,
    max_workers=5,
):
    """Download multiple YouTube audio tracks in parallel using ThreadPoolExecutor."""
    if not urls:
        return []

    if len(urls) == 1:
        res = download_youtube_audio(
            urls[0],
            audio_quality=audio_quality,
            add_account_name=add_account_name,
            artist=artist,
            invert=invert,
            cookies_from_browser=cookies_from_browser,
        )
        return [res]

    workers = min(len(urls), max_workers)
    print(f"Starting parallel download for {len(urls)} items (max {workers} concurrent)...")

    shared_cookiefile = (
        _export_shared_cookiefile(cookies_from_browser) if cookies_from_browser else None
    )
    successful = []
    failed = []

    def _worker(target):
        try:
            out = download_youtube_audio(
                target,
                audio_quality=audio_quality,
                add_account_name=add_account_name,
                artist=artist,
                invert=invert,
                cookiefile=shared_cookiefile,
                cookies_from_browser=None if shared_cookiefile else cookies_from_browser,
            )
            return (target, out, None)
        except Exception as exc:
            return (target, None, exc)

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(_worker, u): u for u in urls}
            for future in concurrent.futures.as_completed(futures):
                target, out, err = future.result()
                if err is None:
                    successful.append(out)
                    print(f"[✓] Completed: {target} -> {out}")
                else:
                    failed.append((target, err))
                    print(f"[✗] Failed: {target} -> {err}")
    finally:
        if shared_cookiefile and os.path.exists(shared_cookiefile):
            os.unlink(shared_cookiefile)

    print(f"\nBatch download finished: {len(successful)}/{len(urls)} succeeded.")
    if failed:
        print("Failed downloads:")
        for target, err in failed:
            print(f"  - {target}: {err}")

    return successful


def _background_log_path(video_id_or_url):
    safe = sanitize_filename(str(video_id_or_url)) or "download"
    safe = re.sub(r"\s+", "_", safe)[:80]
    return f"youtube2mp3_{safe}.log"


def run_in_background(argv_without_background):
    """
    Re-launch this script without -b/--background, detached from the terminal.
    Returns immediately so the shell is free for other commands.
    """
    script = str(Path(__file__).resolve())
    cmd = [sys.executable, script, *argv_without_background]

    # Derive a stable-ish log name from -v/-u or positional arguments if present.
    video_ref = "download"
    for flag in ("-v", "--video_id", "-u", "--url"):
        if flag in argv_without_background:
            i = argv_without_background.index(flag)
            if i + 1 < len(argv_without_background):
                video_ref = argv_without_background[i + 1]
                break
    else:
        for arg in argv_without_background:
            if not arg.startswith("-"):
                video_ref = arg
                break

    log_path = _background_log_path(video_ref)
    log_file = open(log_path, "w", encoding="utf-8")  # noqa: SIM115 — kept open for child

    # start_new_session=True detaches from the controlling terminal (POSIX).
    proc = subprocess.Popen(
        cmd,
        stdout=log_file,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
        close_fds=True,
    )
    log_file.close()

    print(f"Download started in background (pid {proc.pid}).")
    print(f"Log: {os.path.abspath(log_path)}")
    print(f"Follow with: tail -f {log_path}")
    return proc.pid


def _strip_background_flags(argv):
    """Return argv without -b/--background for the detached child process."""
    out = []
    for arg in argv:
        if arg in ("-b", "--background"):
            continue
        out.append(arg)
    return out


# Options that take a value, and every flag we know about.
_VALUE_OPTIONS = {"-u", "--url", "-v", "--video_id", "-q", "--audio_quality", "-a", "--artist"}
_KNOWN_FLAGS = _VALUE_OPTIONS | {
    "-n",
    "--add_account_name",
    "-i",
    "--invert",
    "-c",
    "--cookies_from_browser",
    "--cookies-from-browser",
    "-b",
    "--background",
    "-h",
    "--help",
}
_KNOWN_PREFIXES = tuple(f + "=" for f in _VALUE_OPTIONS)


def _normalize_dashed_values(argv):
    """Allow option values and positional arguments that start with a dash.

    argparse refuses to consume a token that looks like an option as another
    option's value, which breaks IDs beginning with ``-``. We rewrite
    ``-v -c9NX1NCp1s`` into ``-v=-c9NX1NCp1s`` (a form argparse accepts).
    If a bare positional target begins with ``-`` without ``-v``, we rewrite
    it into ``-v=<target>``.
    """
    normalized = []
    i = 0
    has_target = any(
        a in {"-u", "--url", "-v", "--video_id"}
        or a.startswith(("-u=", "--url=", "-v=", "--video_id="))
        for a in argv
    )
    while i < len(argv):
        arg = argv[i]
        if arg in _VALUE_OPTIONS and i + 1 < len(argv):
            nxt = argv[i + 1]
            if nxt.startswith("-") and nxt not in _KNOWN_FLAGS:
                normalized.append(f"{arg}={nxt}")
                i += 2
                continue
        elif (
            arg.startswith("-")
            and arg not in _KNOWN_FLAGS
            and not arg.startswith(_KNOWN_PREFIXES)
            and not has_target
        ):
            normalized.append(f"-v={arg}")
            has_target = True
            i += 1
            continue
        normalized.append(arg)
        i += 1
    return normalized


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)

    parser = argparse.ArgumentParser(
        description="Download YouTube video audio and convert to MP3 (supports parallel batch downloads)."
    )
    group = parser.add_mutually_exclusive_group(required=False)
    group.add_argument(
        "-u",
        "--url",
        type=str,
        help="The URL(s) of the YouTube video(s) (comma/semicolon-separated for multiple)",
    )
    group.add_argument(
        "-v",
        "--video_id",
        type=str,
        help="The ID(s) of the YouTube video(s) (comma/semicolon-separated for multiple)",
    )
    parser.add_argument(
        "positional_targets",
        nargs="*",
        help="YouTube video ID(s) or URL(s) (can also be comma/semicolon-separated)",
    )
    parser.add_argument(
        "-q",
        "--audio_quality",
        default=TARGET_BITRATE,
        help="The audio quality in kbps (default: 160K, minimum: 160K)",
    )
    parser.add_argument(
        "-a",
        "--artist",
        type=str,
        help="Artist name to prepend to the filename (manual override)",
    )
    parser.add_argument(
        "-n",
        "--add_account_name",
        action="store_true",
        help="Prepend the YouTube account/channel name to the filename",
    )
    parser.add_argument(
        "-i",
        "--invert",
        action="store_true",
        help="Invert the two parts of the video title (e.g. 'Title - Artist' -> 'Artist - Title')",
    )
    parser.add_argument(
        "-c",
        "--cookies_from_browser",
        "--cookies-from-browser",
        metavar="BROWSER",
        nargs="?",
        const="chrome",
        default=None,
        dest="cookies_from_browser",
        help="Extract cookies from browser (e.g. 'chrome', 'firefox'). Optional; only use when needed for age-restricted or private videos.",
    )
    parser.add_argument(
        "-b",
        "--background",
        action="store_true",
        help="Start download in background and return immediately",
    )

    # Allow values starting with '-' (e.g. video ID "-c9NX1NCp1s").
    args = parser.parse_args(_normalize_dashed_values(argv))

    if args.background:
        child_argv = _strip_background_flags(argv)
        run_in_background(child_argv)
        return

    raw_inputs = []
    if args.url:
        raw_inputs.append(args.url)
    if args.video_id:
        raw_inputs.append(args.video_id)
    if args.positional_targets:
        raw_inputs.extend(args.positional_targets)

    targets = extract_targets(raw_inputs)
    if not targets:
        parser.error("No YouTube video ID or URL provided (use -v, -u, or positional argument).")

    download_multiple_youtube_audio(
        targets,
        audio_quality=args.audio_quality,
        add_account_name=args.add_account_name,
        artist=args.artist,
        invert=args.invert,
        cookies_from_browser=args.cookies_from_browser,
    )


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(funcName)s - %(levelname)s - %(message)s",
    )
    main()

