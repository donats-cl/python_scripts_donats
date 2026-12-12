"""Insert an interpolated frame between every pair of video frames.

The inserted frame is built by alternating horizontal pixel rows (scanlines)
from the previous and the next frame:

    row 0 -> previous frame
    row 1 -> next frame
    row 2 -> previous frame
    ...

Output frame rate is doubled so playback speed stays the same.

Usage:
    python video_frame_interleave.py input.mp4 output.mp4
    python video_frame_interleave.py in.mp4 out.mp4 --start next --keep-audio
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

import cv2
import numpy as np


def interleave_rows(prev: np.ndarray, nxt: np.ndarray, start: str = "prev") -> np.ndarray:
    """Return a frame whose rows alternate between `prev` and `nxt`."""
    if prev.shape != nxt.shape:
        nxt = cv2.resize(nxt, (prev.shape[1], prev.shape[0]), interpolation=cv2.INTER_LINEAR)

    out = prev.copy()
    first_from_next = 1 if start == "prev" else 0
    out[first_from_next::2] = nxt[first_from_next::2]
    return out


def process_video(
    src: str, dst: str, start: str = "prev", crf: int = 18, pix_fmt: str = "yuv420p"
) -> tuple[int, int]:
    cap = cv2.VideoCapture(src)
    if not cap.isOpened():
        raise SystemExit(f"Cannot open input video: {src}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0

    # Intermediate file: frames are written losslessly-ish, then encoded once.
    tmp_dir = tempfile.mkdtemp(prefix="frame_interleave_")
    silent_path = os.path.join(tmp_dir, "silent.mp4")

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(silent_path, fourcc, fps * 2.0, (width, height))
    if not writer.isOpened():
        cap.release()
        raise SystemExit("Cannot create output video writer (mp4v).")

    ok, prev = cap.read()
    if not ok:
        cap.release()
        writer.release()
        raise SystemExit("Input video has no frames.")

    written = 1
    writer.write(prev)

    while True:
        ok, cur = cap.read()
        if not ok:
            break

        writer.write(interleave_rows(prev, cur, start))
        writer.write(cur)
        written += 2
        prev = cur

        if total and written % 200 == 0:
            print(f"\r{written}/{total * 2 - 1} frames", end="", file=sys.stderr)

    cap.release()
    writer.release()
    if total:
        print(f"\r{written}/{total * 2 - 1} frames", file=sys.stderr)

    mux_audio_and_encode(silent_path, src, dst, crf, pix_fmt)
    shutil.rmtree(tmp_dir, ignore_errors=True)
    return written, int(round(fps * 2))


def mux_audio_and_encode(
    silent_path: str, original: str, dst: str, crf: int, pix_fmt: str = "yuv420p"
) -> None:
    """Re-encode with ffmpeg (better quality) and copy audio from the source if possible."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        shutil.move(silent_path, dst)
        print(
            "ffmpeg not found: wrote video without audio (mp4v, 4:2:0 chroma).",
            file=sys.stderr,
        )
        return

    cmd = [
        ffmpeg, "-y", "-loglevel", "error",
        "-i", silent_path,
        "-i", original,
        "-map", "0:v:0", "-map", "1:a:0?",
        "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", pix_fmt,
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        dst,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"ffmpeg failed, falling back to silent video.\n{res.stderr.strip()}", file=sys.stderr)
        shutil.move(silent_path, dst)


def main() -> None:
    p = argparse.ArgumentParser(description="Insert row-interleaved frames between video frames.")
    p.add_argument("input", help="input video path")
    p.add_argument("output", help="output video path")
    p.add_argument(
        "--start",
        choices=("prev", "next"),
        default="prev",
        help="which frame supplies the first (top) row of the inserted frame (default: prev)",
    )
    p.add_argument("--crf", type=int, default=18, help="x264 quality, lower is better (default: 18)")
    p.add_argument(
        "--pix-fmt",
        choices=("yuv420p", "yuv444p"),
        default="yuv420p",
        help="yuv420p (default, widely playable) halves chroma vertically, "
        "which averages the alternating rows' colors; yuv444p keeps them exact",
    )
    args = p.parse_args()

    frames, fps = process_video(args.input, args.output, args.start, args.crf, args.pix_fmt)
    print(f"Done: {frames} frames @ {fps} fps -> {args.output}")


if __name__ == "__main__":
    main()
