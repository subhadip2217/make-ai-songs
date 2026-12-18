#!/usr/bin/env python3
"""Build a lyric-timed 1080p Bengali story video with an audio-reactive waveform."""
import json
import pathlib
import subprocess

ROOT = pathlib.Path(".")
DIST = ROOT / "dist"
DIST.mkdir(exist_ok=True)

audio = ROOT / "যে আলোটা জ্বলে থাকে.mp3"
if not audio.is_file():
    raise SystemExit(f"Missing story soundtrack: {audio}")

# These image placements follow the actual lyric moments in the first generated take.
# Times are scaled to the MP3's measured duration to absorb tiny encoder differences.
REFERENCE_DURATION = 239.96
scenes = [
    ("01.webp", "The old home and its light during the spoken story", 0.0, 39.0),
    ("02.webp", "The son leaves home; the farewell at the doorway", 39.0, 64.0),
    ("03.webp", "The train journey and the promise to return", 64.0, 75.0),
    ("05.webp", "The mother waiting at home during the first chorus", 75.0, 101.0),
    ("04.webp", "The crowded city and the call from home", 101.0, 132.0),
    ("09.webp", "The parents growing older while he stays away", 132.0, 150.0),
    ("10.webp", "He looks back toward home through the rain", 150.0, 170.0),
    ("06.webp", "He returns along the familiar road", 170.0, 180.0),
    ("07.webp", "The emotional reunion at the doorway", 180.0, 192.0),
    ("08.webp", "His mother serves him a meal; the story comes home", 192.0, 239.96),
]
images = [ROOT / scene[0] for scene in scenes]
missing = [str(p) for p in images if not p.is_file()]
if missing:
    raise SystemExit("Missing story images: " + ", ".join(missing))

def probe_json(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration,size:stream=codec_name,width,height,sample_rate,channels",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True
    )
    return json.loads(result.stdout)

audio_probe = probe_json(audio)
duration = float(audio_probe["format"]["duration"])
if duration <= 30:
    raise SystemExit(f"Audio duration is unexpectedly short: {duration:.2f}s")

scale_time = duration / REFERENCE_DURATION
visible_durations = [
    max(0.25, (end - start) * scale_time)
    for _, _, start, end in scenes
]
# Reconcile floating-point / source-duration rounding on the final scene.
visible_durations[-1] += duration - sum(visible_durations)

WIDTH, HEIGHT, FPS = 1920, 1080, 30
TRANSITION = 1.25
inputs = []
for i, image in enumerate(images):
    input_duration = visible_durations[i] + (TRANSITION if i < len(images) - 1 else 0)
    inputs += [
        "-loop", "1", "-framerate", str(FPS),
        "-t", f"{input_duration:.6f}", "-i", str(image)
    ]
audio_index = len(images)
inputs += ["-i", str(audio)]

filters = []
for i in range(len(images)):
    # Subtle alternating zooms; no random cuts or text overlays.
    zoom = "min(1+on*0.00018,1.065)" if i % 2 == 0 else "max(1.0,1.065-on*0.00018)"
    filters.append(
        f"[{i}:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={WIDTH}:{HEIGHT},"
        f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={WIDTH}x{HEIGHT}:fps={FPS},"
        f"setsar=1,format=yuv420p[v{i}]"
    )

current = "v0"
elapsed = visible_durations[0]
for i in range(1, len(images)):
    next_label = f"xf{i}"
    filters.append(
        f"[{current}][v{i}]xfade=transition=fade:"
        f"duration={TRANSITION:.3f}:offset={elapsed:.6f}[{next_label}]"
    )
    current = next_label
    if i < len(images) - 1:
        elapsed += visible_durations[i]

fade_out_start = max(0.0, duration - 1.8)
filters.append(
    f"[{current}]fade=t=in:st=0:d=1.4,"
    f"fade=t=out:st={fade_out_start:.3f}:d=1.8[base]"
)

# Split the exact soundtrack: one copy is heard, the other drives the waveform.
filters.append(f"[{audio_index}:a]asplit=2[audible][visual_audio]")
filters.append(
    "[visual_audio]showwaves=s=1500x150:mode=p2p:rate=30:colors=0xBDEEFF,"
    "format=rgba,colorkey=0x000000:0.12:0.0[wave]"
)
filters.append(
    "[base][wave]overlay=(W-w)/2:H-h-52:shortest=1:format=auto,"
    "format=yuv420p[vout]"
)
filters.append(
    f"[audible]aresample=48000,loudnorm=I=-14:LRA=11:TP=-1.0,"
    f"afade=t=in:st=0:d=1.4,"
    f"afade=t=out:st={fade_out_start:.3f}:d=1.8[aout]"
)

output = DIST / "je-alota-jole-thake-music-video.mp4"
command = [
    "ffmpeg", "-y", "-filter_complex_threads", "1", *inputs,
    "-filter_complex", ";".join(filters),
    "-map", "[vout]", "-map", "[aout]", "-t", f"{duration:.3f}",
    "-c:v", "libx264", "-preset", "slow", "-crf", "25",
    "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
    "-r", str(FPS), "-c:a", "aac", "-b:a", "160k",
    "-movflags", "+faststart", str(output)
]
print("Audio source:", audio)
print("Audio duration:", round(duration, 3))
print("Lyric-timed story order:", [p.name for p in images])
subprocess.run(command, check=True)

report = probe_json(output)
output_bytes = int(report["format"]["size"])
if output_bytes >= 95_000_000:
    raise SystemExit(f"Rendered MP4 is too large for the repository handoff: {output_bytes} bytes; increase CRF and rebuild.")
timeline = []
cursor = 0.0
for (name, scene, _start, _end), visible in zip(scenes, visible_durations):
    timeline.append({
        "image": name,
        "scene": scene,
        "start_seconds": round(cursor, 3),
        "end_seconds": round(cursor + visible, 3)
    })
    cursor += visible

(DIST / "video-info.json").write_text(json.dumps({
    "source_audio": audio.name,
    "source_images": [p.name for p in images],
    "lyric_reference_duration": REFERENCE_DURATION,
    "image_timeline": timeline,
    "visualizer": "FFmpeg showwaves, driven by the soundtrack",
    "on_screen_text": "none",
    "duration_seconds": duration,
    "output": str(output),
    "probe": report
}, ensure_ascii=False, indent=2))
print(json.dumps(report, indent=2))
