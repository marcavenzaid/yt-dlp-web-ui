"""Remux the MKV and WebM videos in a folder into MP4 when MP4 can hold their codecs.

Videos downloaded before the PreferMP4 plugin (yt-dlp\\plugins\\prefermp4) was
switched on were merged into MKV whenever the audio was Opus or the video came
from a WebM stream, e.g. H.264 + Opus. This applies the plugin's rule to those
files: if every video and audio stream uses a codec the plugin accepts, the file
is rewritten as MP4 with the streams copied, never re-encoded. The embedded cover
is kept (a WebP or other non-JPG/PNG cover is converted to JPG, as yt-dlp does),
and the new file keeps the old one's modified date. The MKV/WebM is deleted only
after the MP4 has been written and checked; pass --keep to leave it.

Files are left alone when a codec doesn't fit in MP4 (e.g. VP8 or Vorbis), when
they have subtitles or other attachments (MP4 can't hold them as they are), or
when an MP4 of the same name already exists.

Usage: double-click remux_to_mp4.bat (next to this file), pick a folder, check the
list of videos it would remux, and confirm. Or, from the yt-dlp-web-ui folder,
give the folder on the command line (this remuxes without asking):
    venv\\Scripts\\python.exe extra\\remux_to_mp4.py "E:\\path\\to\\folder"
Options:
    --dry-run     only list what would be remuxed
    --recursive   also go into subfolders
    --keep        keep the original MKV/WebM next to the new MP4
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from convert_thumbnails_to_jpg import (FFMPEG, ROOT, cover_format, extract_jpg, find_cover,
                                       pick_folder, probe_streams, run)

# The codec lists come from the plugin itself, so this script and new downloads
# follow the same rule. ffprobe's codec names (h264, hevc, av1, vp9, aac, opus...)
# are all in the plugin's sets.
sys.path.insert(0, str(ROOT / "yt-dlp" / "plugins" / "prefermp4"))
from yt_dlp_plugins.postprocessor.prefermp4 import MP4_AUDIO_CODECS, MP4_VIDEO_CODECS  # noqa: E402

SOURCE_EXTS = {".mkv", ".webm"}
COVER_CODECS = {"mjpeg", "png"}  # cover formats MP4 holds as they are


def check(path: Path, streams: list[dict]) -> tuple[dict | None, str | None]:
    """The cover stream (or None), and why the file can't become MP4 (None if it can)."""
    cover = find_cover(streams)
    others = [s for s in streams if s is not cover]
    video = [s.get("codec_name", "unknown") for s in others if s.get("codec_type") == "video"]
    audio = [s.get("codec_name", "unknown") for s in others if s.get("codec_type") == "audio"]
    extra = sorted({s.get("codec_type", "unknown") for s in others} - {"video", "audio"})
    if extra:
        return cover, f"has {' and '.join(t + ' streams' for t in extra)}"
    if not video:
        return cover, "has no video"
    if not all(c in MP4_VIDEO_CODECS for c in video) or not all(c in MP4_AUDIO_CODECS for c in audio):
        return cover, f"{'+'.join(video + audio)} does not fit in MP4"
    if path.with_suffix(".mp4").exists():
        return cover, f"{path.with_suffix('.mp4').name} already exists"
    return cover, None


def remux(path: Path, streams: list[dict], cover: dict | None, out: Path, workdir: Path):
    """Copy the video and audio streams into out, with the cover as MP4's attached picture."""
    args = [FFMPEG, "-v", "error", "-y", "-i", str(path)]
    maps = [a for s in streams if s is not cover for a in ("-map", f"0:{s['index']}")]
    n_video = sum(1 for s in streams if s is not cover and s.get("codec_type") == "video")
    if cover is not None:
        if cover["codec_type"] == "video" and cover.get("codec_name") in COVER_CODECS:
            maps += ["-map", f"0:{cover['index']}"]
        else:  # e.g. a WebP attachment: convert it to JPG first
            args += ["-i", str(extract_jpg(path, cover, workdir))]
            maps += ["-map", "1:0"]
        maps += [f"-disposition:v:{n_video}", "attached_pic"]
    result = run([*args, *maps, "-map_metadata", "0", "-map_chapters", "0", "-c", "copy", str(out)])
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "ffmpeg failed")


def verify(original: list[dict], cover: dict | None, out: Path):
    """The MP4 must have the same video and audio codecs, and a cover if there was one."""
    def summary(streams, cov):
        return sorted((s.get("codec_type"), s.get("codec_name")) for s in streams
                      if s is not cov and s.get("codec_type") in ("video", "audio"))
    new = probe_streams(out)
    new_cover = find_cover(new)
    if summary(new, new_cover) != summary(original, cover):
        raise RuntimeError("the MP4's streams don't match the original; original kept")
    if cover is not None and (new_cover is None or cover_format(new_cover) not in ("jpg", "png")):
        raise RuntimeError("the MP4 lost the cover; original kept")


def convert(path: Path, dry_run: bool, keep: bool) -> str:
    streams = probe_streams(path)
    cover, reason = check(path, streams)
    if reason:
        return f"kept as {path.suffix[1:]}: {reason}"
    if dry_run:
        return "would remux to mp4"

    stat = path.stat()
    target = path.with_suffix(".mp4")
    out = path.with_name(f"{path.stem}.temp.mp4")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            remux(path, streams, cover, out, Path(tmp))
        verify(streams, cover, out)
        os.utime(out, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        os.replace(out, target)
    finally:
        out.unlink(missing_ok=True)
    if not keep:
        path.unlink()
    return "remuxed to mp4"


def process(files: list[Path], dry_run: bool, keep: bool) -> list[Path]:
    """Remux (or, with dry_run, check) each file and print what happened to it.
    Returns the files that would be or were remuxed."""
    counts: dict[str, int] = {}
    changed = []
    for i, path in enumerate(files, 1):
        try:
            status = convert(path, dry_run, keep)
        except Exception as e:  # report and carry on with the next file
            status = f"FAILED: {e}"
        key = status.split(":")[0]
        counts[key] = counts.get(key, 0) + 1
        if status in ("would remux to mp4", "remuxed to mp4"):
            changed.append(path)
        print(f"[{i}/{len(files)}] {status}: {path.name}")

    print(f"\n{len(files)} video(s) checked" + "".join(f"\n  {n:5}  {k}" for k, n in sorted(counts.items())))
    return changed


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Remux MKV/WebM videos into MP4 when the codecs fit.")
    parser.add_argument("folder", type=Path, nargs="?",
                        help="the folder of videos (omit to choose it in a dialog)")
    parser.add_argument("--dry-run", action="store_true", help="only list what would change")
    parser.add_argument("--recursive", action="store_true", help="include subfolders")
    parser.add_argument("--keep", action="store_true", help="keep the original MKV/WebM files")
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
                   if p.is_file() and p.suffix.lower() in SOURCE_EXTS
                   and not p.stem.endswith(".temp"))
    if not files:
        print("No MKV or WebM videos in this folder.")
        return

    if not picked or opts.dry_run:
        process(files, opts.dry_run, opts.keep)
        return

    # Chosen in the dialog: show what would change, then ask before touching anything.
    to_remux = process(files, dry_run=True, keep=opts.keep)
    if not to_remux:
        print("\nNothing to remux.")
        return
    action = "and keep the originals" if opts.keep else "and delete the originals"
    answer = input(f"\nRemux these {len(to_remux)} video(s) to MP4 {action}? [y/N] ")
    if answer.strip().lower() not in ("y", "yes"):
        print("Nothing changed.")
        return
    print()
    process(to_remux, dry_run=False, keep=opts.keep)


if __name__ == "__main__":
    main()
