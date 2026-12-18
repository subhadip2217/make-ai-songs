#!/usr/bin/env python3
"""Build a chronological 16:9 story music video with an audio-reactive waveform."""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(".")
DIST = ROOT / "dist"
DIST.mkdir(exist_ok=True)

# Prefer the song whose name matches this story branch. Keep a fallback for old uploads.
candidates = [
    ROOT / "একটা গল্প ছিল.mp3",
    ROOT / "ss (1).mp3",
]
audio = next((p for p in candidates if p.is_file()), None)
if audio is None:
    mp3s = sorted(ROOT.glob("*.mp3"))
    if not mp3s:
        raise SystemExit("No MP3 audio file found in the branch.")
    audio = mp3s[0]

images = [ROOT / f"{i:02d}.webp" for i in range(1, 11)]
missing = [str(p) for p in images if not p.is_file()]
if missing:
    raise SystemExit("Missing numbered story images: " + ", ".join(missing))

def probe_duration(path):
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        check=True, capture_output=True, text=True
    )
    return float(result.stdout.strip())

duration = probe_duration(audio)
if duration <= 30:
    raise SystemExit(f"Audio duration is unexpectedly short: {duration:.2f}s")

WIDTH, HEIGHT, FPS = 1920, 1080, 30
TRANSITION = 1.25

# The numbered pictures are kept in their authored story order. The timing weights
# give the opening story/narration and the later emotional sections room to breathe.
story_weights = [13, 10, 10, 9, 12, 10, 9, 11, 8, 8]
weight_sum = sum(story_weights)
visible_durations = [duration * w / weight_sum for w in story_weights]

inputs = []
for i, image in enumerate(images):
    input_duration = visible_durations[i] + (TRANSITION if i < len(images) - 1 else 0)
    inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{input_duration:.6f}", "-i", str(image)]
audio_index = len(images)
inputs += ["-i", str(audio)]

filters = []
for i in range(len(images)):
    # Gentle alternate push-in / pull-out motion; the source order stays chronological.
    if i % 2 == 0:
        zoom = "min(zoom+0.00018,1.065)"
    else:
        zoom = "if(lte(zoom,1.0),1.065,max(1.0,zoom-0.00018))"
    filters.append(
        f"[{i}:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={WIDTH}:{HEIGHT},"
        f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d=1:s={WIDTH}x{HEIGHT}:fps={FPS},"
        f"setsar=1,settb=AVTB,setpts=PTS-STARTPTS,format=yuv420p[v{i}]"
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

# Split the real soundtrack: one branch is heard; the other drives the live waveform.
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
    f"afade=t=in:st=0:d=1.4,afade=t=out:st={fade_out_start:.3f}:d=1.8[aout]"
)

output = DIST / "ekta-golpo-chilo-music-video.mp4"
command = [
    "ffmpeg", "-y", *inputs,
    "-filter_complex", ";".join(filters),
    "-map", "[vout]", "-map", "[aout]", "-t", f"{duration:.3f}",
    "-c:v", "libx264", "-preset", "medium", "-crf", "20",
    "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
    "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
    "-movflags", "+faststart", str(output)
]
print("Audio source:", audio)
print("Audio duration:", round(duration, 3))
print("Image order:", [p.name for p in images])
subprocess.run(command, check=True)

probe = subprocess.run(
    ["ffprobe", "-v", "error", "-show_entries",
     "format=duration,size:stream=codec_name,width,height,sample_rate,channels",
     "-of", "json", str(output)],
    check=True, capture_output=True, text=True
)
report = json.loads(probe.stdout)
timeline = []
cursor = 0.0
for image, visible in zip(images, visible_durations):
    timeline.append({"image": image.name, "start": round(cursor, 3),
                     "end": round(cursor + visible, 3)})
    cursor += visible
(DIST / "video-info.json").write_text(json.dumps({
    "source_audio": audio.name,
    "source_images": [p.name for p in images],
    "image_timeline": timeline,
    "visualizer": "FFmpeg showwaves, driven by the soundtrack",
    "on_screen_text": "none",
    "duration_seconds": duration,
    "output": str(output),
    "probe": report
}, ensure_ascii=False, indent=2))
print(json.dumps(report, indent=2))
