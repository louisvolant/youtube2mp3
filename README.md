# Youtube2Mp3

Python3 tool to download audio from a YouTube video and convert it to MP3.

**You should only retrieve copyright-free MP3 sounds.**

## Requirements

- Python 3
- [ffmpeg](https://ffmpeg.org/) (required for MP3 conversion)
- Python packages from `requirements.txt` (mainly `yt-dlp`)
- [Deno](https://deno.com/) (recommended JS challenge solver runtime for yt-dlp)
- Optional: a web browser (e.g. Google Chrome or Firefox) if passing `-c` / `--cookies-from-browser` for age-restricted videos

```bash
python3 -m venv myenv
source myenv/bin/activate
pip install -r requirements.txt
```

If you get HTTP 403 from YouTube:

```bash
pip install -U yt-dlp
# or
python3 -m pip install -U --pre "yt-dlp[default]"
```

## How it works (v1.4)

The script uses the **yt-dlp Python API** in a single pass:

1. One metadata extraction (`title`, `channel`, formats, …)
2. Local filename build (no extra network calls)
3. Download + MP3 conversion, **reusing** the same metadata
4. Parallel batch downloads when passing multiple comma- or semicolon-separated IDs/URLs

Downloads run in anonymous guest mode with Deno JS challenge solving (EJS) by default,
avoiding YouTube's account-bound PO Token HTTP 403 Forbidden errors. If YouTube reports
that a video is age-restricted or requires sign-in, the script automatically retries with
Chrome browser cookies (or you can pass `-c` / `--cookies-from-browser` explicitly).

## How to execute

From the folder that contains the script:

```bash
python3 youtube2mp3.py -u "https://www.youtube.com/watch?v=YOUTUBE_ID"
```

or with a bare video ID:

```bash
python3 youtube2mp3.py -v YOUTUBE_ID
# or directly as a positional argument:
python3 youtube2mp3.py YOUTUBE_ID
```

Video IDs that start with a dash are supported as well:

```bash
python3 youtube2mp3.py -v "-c9NX1NCp1s" -n
```

### Multiple IDs or URLs (Parallel Batch Download)

You can pass multiple IDs or URLs separated by commas (`,`) or semicolons (`;`) in quotes.
They will be fetched concurrently in parallel, and any flags (like `-n`) apply to all items:

```bash
python3 youtube2mp3.py "id1,id2,id3;id4" -n
```

Or using `-v` / `-u`:

```bash
python3 youtube2mp3.py -v "id1,id2,id3;id4" -n
```

### Common options

| Flag | Meaning |
|------|---------|
| `-u` / `--url` | Full YouTube URL |
| `-v` / `--video_id` | Video ID only |
| `-a` / `--artist` | Prepend a manual artist name to the filename |
| `-n` / `--add_account_name` | Prepend the YouTube channel name |
| `-i` / `--invert` | Invert the two parts of the video title (e.g. `Title - Artist` $\rightarrow$ `Artist - Title`) |
| `-c` / `--cookies-from-browser` | Optional: extract cookies from browser (default: `chrome`) for age-restricted videos |
| `-q` / `--audio_quality` | MP3 bitrate (default/minimum: `160K`) |
| `-b` / `--background` | Start download in background and return immediately |

### Examples

Without artist:

```bash
python3 youtube2mp3.py -u "https://www.youtube.com/watch?v=..."
```

With artist:

```bash
python3 youtube2mp3.py -u "https://www.youtube.com/watch?v=..." -a "Artist Name"
```

With video ID, channel name in filename, and custom quality:

```bash
python3 youtube2mp3.py -v "VIDEO_ID" -n -q 192K
```

Invert title and artist parts (e.g. `ODNOGO ULTRAFUNK - VaporVice, SVBE` $\rightarrow$ `VaporVice, SVBE - ODNOGO ULTRAFUNK.mp3`):

```bash
python3 youtube2mp3.py -v "VIDEO_ID" -i
```

With browser cookies (only needed for age-restricted or private videos):

```bash
python3 youtube2mp3.py -v "VIDEO_ID" -c
# or specifying another browser:
python3 youtube2mp3.py -v "VIDEO_ID" -c firefox
```

### Background mode

Returns the shell immediately; progress goes to a log file:

```bash
python3 youtube2mp3.py -v "VIDEO_ID" -n -b
```

Example output:

```text
Download started in background (pid 12345).
Log: /path/to/youtube2mp3_VIDEO_ID.log
Follow with: tail -f youtube2mp3_VIDEO_ID.log
```

```bash
tail -f youtube2mp3_VIDEO_ID.log
```

Equivalent shell approach without `-b`:

```bash
nohup python3 youtube2mp3.py -v "VIDEO_ID" -n > dl.log 2>&1 &
```

## Output filename

Pattern (parts omitted when empty):

```text
[channel - ][artist - ]title.mp3
```

Invalid filename characters are stripped/sanitized automatically.

## Notes

- Default audio quality is `160K` MP3 (re-encoded from the best available audio).
- The output bitrate is clamped to a `160K` minimum: an explicit `-q` value
  below `160` kbps is raised to `160K`. Values above `10` are treated as kbps,
  while values `<= 10` are passed to ffmpeg as VBR quality presets (`-q:a`).
- Playlists are disabled (`noplaylist`).
- Option values that start with `-` (e.g. a video ID like `-c9NX1NCp1s`) are
  detected and passed through, so `-v "-c9NX1NCp1s"` works without quoting tricks.
- When finished, leave the venv with `deactivate`.

## Tests

```bash
python3 -m unittest test_youtube2mp3
```
