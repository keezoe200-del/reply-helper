"""Plain video tools (trim, join, resize, add text) done with ffmpeg. No AI."""
import re
import shutil
import subprocess
import threading
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SHAPES = {"tall": (720, 1280), "square": (720, 720), "wide": (1280, 720)}
MAX_SECONDS = 180
busy = threading.Lock()  # the server is small: one video at a time


def ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def looks_like_video(path: Path) -> bool:
    """Only MP4/MOV and WebM, so a playlist can't make ffmpeg open other files."""
    with open(path, "rb") as handle:
        head = handle.read(12)
    return head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide") or head[:4] == b"\x1a\x45\xdf\xa3"


def _run(args: list[str]) -> None:
    try:
        subprocess.run([ffmpeg(), "-y", "-loglevel", "error", "-nostdin", *args],
                       check=True, timeout=600, capture_output=True)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise ValueError("Couldn't process that video. Try a shorter clip.")


def _info(path: Path) -> tuple[int, int, bool]:
    """Width and height as displayed, and whether there is sound."""
    frame = path.with_suffix(".png")
    _run(["-protocol_whitelist", "file", "-i", str(path), "-frames:v", "1", str(frame)])
    with Image.open(frame) as picture:
        width, height = picture.size
    text = subprocess.run([ffmpeg(), "-hide_banner", "-protocol_whitelist", "file", "-i", str(path)],
                          capture_output=True, text=True, errors="replace", timeout=60).stderr
    return width, height, bool(re.search(r"Stream #.*Audio:", text))


def _caption(text: str, width: int, height: int, position: str, path: Path) -> None:
    picture = Image.new("RGBA", (width, height))
    draw = ImageDraw.Draw(picture)
    size = max(24, width // 16)
    font = ImageFont.load_default(size=size)
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=font) > width * 0.9:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    block = "\n".join(lines)
    box = draw.multiline_textbbox((0, 0), block, font=font, align="center", stroke_width=3)
    y = {"top": height * 0.08, "middle": (height - box[3]) / 2}.get(position, height * 0.86 - box[3])
    draw.multiline_text(((width - box[2]) / 2, y), block, font=font, fill="white",
                        align="center", stroke_width=3, stroke_fill="black")
    picture.save(path)


def edit(clips: list[Path], folder: Path, shape: str = "same", start: float = 0,
         end: float = 0, text: str = "", position: str = "bottom") -> Path:
    if len(clips) > 1 and (start or end):
        raise ValueError("Trim works on one clip at a time. Trim first, then join.")
    if end and end <= start:
        raise ValueError("The end time must be after the start time.")
    if shape in SHAPES:
        width, height = SHAPES[shape]
    else:
        width, height, _ = _info(clips[0])
        scale = min(1, 1280 / max(width, height))
        width, height = int(width * scale) // 2 * 2, int(height * scale) // 2 * 2
    overlay = folder / "caption.png"
    if text.strip():
        _caption(text.strip(), width, height, position, overlay)

    length = min(MAX_SECONDS, end - start) if end else MAX_SECONDS
    parts = []
    for number, clip in enumerate(clips):
        sound = _info(clip)[2]
        # The whole picture is kept, with black bars if the shape differs.
        chain = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                 f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30")
        args = ["-ss", str(start), "-t", str(length), "-protocol_whitelist", "file", "-i", str(clip)]
        inputs = 1
        if overlay.exists():
            args += ["-i", str(overlay)]
            inputs += 1
        if not sound:
            args += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo"]
        graph = f"[0:v]{chain}[v0]" + (";[v0][1:v]overlay=0:0[v]" if overlay.exists() else ";[v0]null[v]")
        part = folder / f"part{number}.mp4"
        _run([*args, "-filter_complex", graph, "-map", "[v]",
              "-map", "0:a:0" if sound else f"{inputs}:a",
              "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
              "-c:a", "aac", "-ar", "44100", "-ac", "2", "-threads", "1", "-shortest",
              "-t", str(length), str(part)])
        parts.append(part)

    result = folder / "video.mp4"
    listing = folder / "parts.txt"
    listing.write_text("".join(f"file '{part.name}'\n" for part in parts))
    _run(["-f", "concat", "-i", str(listing), "-t", str(MAX_SECONDS), "-c", "copy",
          "-movflags", "+faststart", str(result)])
    return result
