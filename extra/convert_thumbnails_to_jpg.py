"""Convert the embedded thumbnail of each video in a folder to JPG.

Videos downloaded before yt-dlp.conf had --convert-thumbnails jpg may carry their
cover as WebP (MKV: cover.webp, which players and Explorer shell extensions ignore)
or PNG. This rewrites each such file with the same cover converted to JPG, the way
yt-dlp does it now (ffmpeg's default JPEG quality). Video, audio, subtitles,
chapters and metadata are copied without re-encoding; the file keeps its modified
date. Files that already have a JPG cover, or no cover at all, are left alone.

Usage: double-click convert_thumbnails_to_jpg.bat (next to this file), pick a folder,
check the list of videos it would convert, and confirm. Or, from the yt-dlp-web-ui
folder, give the folder on the command line (this converts without asking):
    venv\\Scripts\\python.exe extra\\convert_thumbnails_to_jpg.py "E:\\path\\to\\folder"
Options:
    --dry-run     only list what would be converted
    --recursive   also go into subfolders
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEO_EXTS = {".mkv", ".mp4", ".m4v", ".mov"}
MATROSKA_EXTS = {".mkv"}
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def find_tool(name: str) -> str:
    """The ffmpeg build next to yt-dlp.conf, else one on PATH."""
    for exe in sorted((ROOT / "yt-dlp").glob(f"ffmpeg-*/bin/{name}.exe")):
        return str(exe)
    if found := shutil.which(name):
        return found
    sys.exit(f"Could not find {name}: expected it in yt-dlp\\ffmpeg-*\\bin or on PATH.")


FFMPEG, FFPROBE = find_tool("ffmpeg"), find_tool("ffprobe")


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", creationflags=NO_WINDOW)


def probe_streams(path: Path) -> list[dict]:
    result = run([FFPROBE, "-v", "error", "-show_streams", "-of", "json", str(path)])
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffprobe failed")
    return json.loads(result.stdout).get("streams", [])


def find_cover(streams: list[dict]) -> dict | None:
    """The cover image: a video stream marked attached_pic (JPG/PNG covers), or an
    image attachment (Matroska attachments ffmpeg can't show as a picture: WebP)."""
    for s in streams:
        if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic"):
            return s
    for s in streams:
        if s.get("codec_type") == "attachment" and \
                s.get("tags", {}).get("mimetype", "").lower().startswith("image/"):
            return s
    return None


def cover_format(cover: dict) -> str:
    if cover["codec_type"] == "attachment":
        mime = cover.get("tags", {}).get("mimetype", "").lower()
        return "jpg" if mime in ("image/jpeg", "image/jpg") else mime.removeprefix("image/")
    return "jpg" if cover.get("codec_name") == "mjpeg" else cover.get("codec_name", "?")


def extract_jpg(path: Path, cover: dict, workdir: Path) -> Path:
    """Write the cover out as a JPG, with the options yt-dlp's converter uses."""
    jpg = workdir / "cover.jpg"
    source = ["-i", str(path), "-map", f"0:{cover['index']}", "-frames:v", "1"]
    if cover["codec_type"] == "attachment":
        # Attachments aren't decodable streams: dump the file, then convert it.
        raw = workdir / "cover.raw"
        run([FFMPEG, "-v", "error", "-y", f"-dump_attachment:{cover['index']}", str(raw),
             "-i", str(path)])  # exits non-zero ("no output file") even when it worked
        if not raw.is_file():
            raise RuntimeError("could not extract the attached cover")
        source = ["-i", str(raw)]
    result = run([FFMPEG, "-v", "error", "-y", *source, "-update", "1",
                  "-bsf:v", "mjpeg2jpeg", str(jpg)])
    if result.returncode != 0 or not jpg.is_file():
        raise RuntimeError(result.stderr.strip() or "could not convert the cover to JPG")
    return jpg


def rewrite(path: Path, streams: list[dict], cover: dict, jpg: Path, out: Path):
    """Copy every stream except the old cover, then add the JPG cover."""
    args = [FFMPEG, "-v", "error", "-y", "-i", str(path)]
    keep = ["-map", "0", "-map", f"-0:{cover['index']}", "-dn", "-ignore_unknown", "-c", "copy"]
    if path.suffix.lower() in MATROSKA_EXTS:
        # A Matroska cover is an attachment named cover.jpg.
        n_attach = sum(1 for s in streams if s.get("codec_type") == "attachment"
                       and s["index"] != cover["index"])
        args += [*keep, "-attach", str(jpg),
                 f"-metadata:s:t:{n_attach}", "mimetype=image/jpeg",
                 f"-metadata:s:t:{n_attach}", "filename=cover.jpg"]
    else:
        # An MP4/MOV cover is a one-frame video stream marked attached_pic.
        n_video = sum(1 for s in streams if s.get("codec_type") == "video"
                      and s["index"] != cover["index"])
        args = [*args, "-i", str(jpg), *keep, "-map", "1",
                f"-disposition:v:{n_video}", "attached_pic"]
    result = run([*args, str(out)])
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffmpeg failed")


def convert(path: Path, dry_run: bool) -> str:
    streams = probe_streams(path)
    cover = find_cover(streams)
    if cover is None:
        return "no thumbnail"
    fmt = cover_format(cover)
    if fmt == "jpg":
        return "already JPG"
    if dry_run:
        return f"would convert {fmt} -> jpg"

    stat = path.stat()
    out = path.with_name(f"{path.stem}.temp{path.suffix}")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            jpg = extract_jpg(path, cover, Path(tmp))
            rewrite(path, streams, cover, jpg, out)
        new_cover = find_cover(probe_streams(out))
        if new_cover is None or cover_format(new_cover) != "jpg":
            raise RuntimeError("the rewritten file has no JPG cover; original kept")
        os.replace(out, path)
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    finally:
        out.unlink(missing_ok=True)
    return f"converted {fmt} -> jpg"


def pick_folder() -> Path | None:
    """Ask for the folder in a dialog, starting at the web UI's download folder."""
    import tkinter
    from tkinter import filedialog

    start = None
    try:
        start = json.loads((ROOT / "settings.json").read_text(encoding="utf-8")).get("download_dir")
    except (OSError, ValueError):
        pass
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)  # don't open behind the console window
    folder = filedialog.askdirectory(title="Choose the folder of videos to convert",
                                     initialdir=start if start and os.path.isdir(start) else None,
                                     parent=root)
    root.destroy()
    return Path(folder) if folder else None


def process(files: list[Path], dry_run: bool) -> list[Path]:
    """Convert (or, with dry_run, check) each file, printing all but the ones
    already done. Returns the files that would be or were converted."""
    counts: dict[str, int] = {}
    changed = []
    for i, path in enumerate(files, 1):
        try:
            status = convert(path, dry_run)
        except Exception as e:  # report and carry on with the next file
            status = f"FAILED: {e}"
        key = status.split(":")[0] if status.startswith("FAILED") else status
        counts[key] = counts.get(key, 0) + 1
        if status.startswith(("would convert", "converted")):
            changed.append(path)
        if status != "already JPG":
            print(f"[{i}/{len(files)}] {status}: {path.name}")

    print(f"\n{len(files)} video(s) checked" + "".join(f"\n  {n:5}  {k}" for k, n in sorted(counts.items())))
    return changed


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Convert embedded video thumbnails to JPG.")
    parser.add_argument("folder", type=Path, nargs="?",
                        help="the folder of videos (omit to choose it in a dialog)")
    parser.add_argument("--dry-run", action="store_true", help="only list what would change")
    parser.add_argument("--recursive", action="store_true", help="include subfolders")
    opts = parser.parse_args()

    picked = opts.folder is None
    if picked:
        opts.folder = pick_folder()
        if opts.folder is None:
            print("No folder chosen.")
            return
        print(f"Folder: {opts.folder}\n")
    if not opts.folder.is_dir():
        sys.exit(f"Not a folder: {opts.folder}")
    files = sorted(p for p in (opts.folder.rglob("*") if opts.recursive else opts.folder.iterdir())
                   if p.is_file() and p.suffix.lower() in VIDEO_EXTS
                   and not p.stem.endswith(".temp"))

    if not picked or opts.dry_run:
        process(files, opts.dry_run)
        return

    # Chosen in the dialog: show what would change, then ask before touching anything.
    to_convert = process(files, dry_run=True)
    if not to_convert:
        print("\nNothing to convert.")
        return
    answer = input(f"\nConvert the thumbnails of these {len(to_convert)} video(s) to JPG? [y/N] ")
    if answer.strip().lower() not in ("y", "yes"):
        print("Nothing changed.")
        return
    print()
    process(to_convert, dry_run=False)


if __name__ == "__main__":
    main()
