#!/usr/bin/env python3
"""Render Meghla, a Bengali ghost-story music video, from the branch assets."""

import json
import pathlib
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent
AUDIO = ROOT / "নূপুরের শব্দ.mp3"

# All ten supplied story images are used in narrative order:
# return to abandoned house, footprints, mirror apparition, shadow,
# spirit by the water, storm flashback, Meghla's grief, reconciliation,
# lamps at the river, and the anklets at dawn.
IMAGES = [
    "spoken-word-intro-female-whisper-verse-1-pre-choru.webp",
    "spoken-word-intro-female-whisper-verse-1-pre-choru (1).webp",
    "spoken-word-intro-female-whisper-verse-1-pre-choru (2).webp",
    "spoken-word-intro-female-whisper-verse-1-pre-choru (3).webp",
    "spoken-word-intro-female-whisper-verse-1-pre-choru (4).webp",
    "spoken-word-intro-female-whisper-verse-1-pre-choru (5).webp",
    "spoken-word-intro-female-whisper-verse-1-pre-choru (6).webp",
    "spoken-word-intro-female-whisper-verse-1-pre-choru (7).webp",
    "spoken-word-intro-female-whisper-verse-1-pre-choru (8).webp",
    "spoken-word-intro-female-whisper-verse-1-pre-choru (9).webp",
]

WIDTH, HEIGHT, FPS = 1920, 1080, 30
TRANSITION = 1.25


def probe_duration(path: pathlib.Path) -> float:
    result = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ],
        check=True, capture_output=True, text=True,
    )
    return float(result.stdout.strip())


def main() -> None:
    if not AUDIO.is_file():
        raise SystemExit(f"Missing soundtrack: {AUDIO.name}")

    images = [ROOT / name for name in IMAGES]
    missing = [path.name for path in images if not path.is_file()]
    if missing:
        raise SystemExit("Missing story images: " + ", ".join(missing))

    duration = probe_duration(AUDIO)
    if duration < 60:
        raise SystemExit(f"Soundtrack unexpectedly short: {duration:.2f}s")

    segment = (duration + TRANSITION * (len(images) - 1)) / len(images)
    command = ["ffmpeg", "-hide_banner", "-y"]

    for path in images:
        command += [
            "-loop", "1", "-framerate", str(FPS),
            "-t", f"{segment:.6f}", "-i", str(path),
        ]
    command += ["-i", str(AUDIO)]

    filters = []
    for index in range(len(images)):
        filters.append(
            f"[{index}:v]"
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT},"
            f"zoompan=z='min(zoom+0.00022,1.065)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={WIDTH}x{HEIGHT}:fps={FPS},"
            f"setsar=1,format=yuv420p[v{index}]"
        )

    current = "v0"
    timeline = []
    for index, name in enumerate(IMAGES):
        start = index * (segment - TRANSITION)
        timeline.append({
            "image": name,
            "start_seconds": round(start, 3),
            "end_seconds": round(min(duration, start + segment), 3),
            "transition_seconds": TRANSITION if index else 0,
        })
        if index:
            next_label = f"xf{index}"
            offset = index * (segment - TRANSITION)
            filters.append(
                f"[{current}][v{index}]"
                f"xfade=transition=fade:duration={TRANSITION:.3f}:"
                f"offset={offset:.6f}[{next_label}]"
            )
            current = next_label

    fade_out_start = max(0.0, duration - 1.5)
    filters.append(
        f"[{current}]"
        f"fade=t=in:st=0:d=1.2,"
        f"fade=t=out:st={fade_out_start:.3f}:d=1.5[base]"
    )

    audio_index = len(images)
    filters.append(f"[{audio_index}:a]asplit=2[waveaudio][mixaudio]")
    filters.append(
        "[waveaudio]"
        "showwaves=s=1800x140:mode=p2p:rate=30:colors=white:scale=sqrt,"
        "format=rgb24,colorkey=black:0.08:0.0,format=rgba[wave]"
    )
    filters.append(
        f"[mixaudio]aresample=48000,"
        f"afade=t=in:st=0:d=1.2,"
        f"afade=t=out:st={fade_out_start:.3f}:d=1.5[aout]"
    )
    filters.append(
        "[base][wave]"
        "overlay=x=(W-w)/2:y=H-h-48:shortest=1:format=auto[vout]"
    )

    output_dir = ROOT / "dist"
    output_dir.mkdir(exist_ok=True)
    output = output_dir / "meghla-music-video.mp4"

    command += [
        "-filter_complex", ";".join(filters),
        "-map", "[vout]", "-map", "[aout]",
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "22",
        "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", str(output),
    ]
    subprocess.run(command, check=True)

    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration,size:stream=codec_name,width,height,sample_rate,channels",
            "-of", "json", str(output),
        ],
        check=True, capture_output=True, text=True,
    )
    report = {
        "title": "Meghla | মেঘলা",
        "source_audio": AUDIO.name,
        "source_images": IMAGES,
        "image_timeline": timeline,
        "duration_seconds": round(duration, 3),
        "output": str(output.relative_to(ROOT)),
        "visualizer": "FFmpeg showwaves waveform driven by the soundtrack",
        "on_screen_text": "none added by the editor",
        "probe": json.loads(probe.stdout),
    }
    (output_dir / "meghla-video-info.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
