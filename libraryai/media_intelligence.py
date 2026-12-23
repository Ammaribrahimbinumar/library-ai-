from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


MEDIA_EXTENSIONS = {
    ".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma",
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".mpeg", ".mpg",
}


def media_tool_status() -> dict:
    executable = shutil.which("ffprobe")
    return {"available": bool(executable), "executable": executable}


def inspect_media(path: Path) -> dict:
    """Read media container/stream metadata with ffprobe; never modify the media file."""
    if path.suffix.lower() not in MEDIA_EXTENSIONS:
        raise ValueError("Unsupported audio or video file type")
    if not path.is_file():
        raise ValueError("Media file is unavailable")
    executable = shutil.which("ffprobe")
    if not executable:
        raise RuntimeError(
            "FFprobe is not installed or not on PATH. Install the free FFmpeg package "
            "and ensure its bin folder is on PATH, then restart LibraryAI."
        )

    command = [
        executable, "-v", "error", "-show_entries",
        "format=format_name,duration,size,bit_rate,tags:"
        "stream=index,codec_type,codec_name,profile,width,height,avg_frame_rate,"
        "sample_rate,channels,channel_layout,bit_rate,duration:"
        "stream_tags=language,title",
        "-of", "json", str(path)
    ]
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=90,
            check=False, shell=False
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Media inspection timed out after 90 seconds.") from exc
    except OSError as exc:
        raise RuntimeError(f"Could not start FFprobe: {exc}") from exc

    if completed.returncode != 0:
        detail = (completed.stderr or "Unknown FFprobe error").strip()[:500]
        raise ValueError(f"FFprobe could not read this media file: {detail}")
    try:
        data = json.loads(completed.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError("FFprobe returned invalid metadata.") from exc

    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    tags = fmt.get("tags") or {}
    clean_tags = {str(k): str(v)[:1000] for k, v in tags.items()}
    clean_streams = []
    for stream in streams:
        clean_streams.append({
            key: stream.get(key) for key in (
                "index", "codec_type", "codec_name", "profile", "width", "height",
                "avg_frame_rate", "sample_rate", "channels", "channel_layout",
                "bit_rate", "duration"
            ) if stream.get(key) is not None
        } | {"tags": {str(k): str(v)[:500] for k, v in (stream.get("tags") or {}).items()}})
    try:
        duration = float(fmt.get("duration")) if fmt.get("duration") is not None else None
    except (TypeError, ValueError):
        duration = None
    return {
        "format_name": str(fmt.get("format_name") or ""),
        "duration_seconds": duration,
        "size_bytes": int(fmt.get("size") or path.stat().st_size),
        "bit_rate": fmt.get("bit_rate"),
        "tags": clean_tags,
        "streams": clean_streams,
        "stream_count": len(clean_streams),
    }
