#!/usr/bin/env python3
"""Build a chronological 1080p Bengali story video with an audio-reactive waveform."""
import json
import pathlib
import subprocess

ROOT = pathlib.Path(".")
DIST = ROOT / "dist"
DIST.mkdir(exist_ok=True)

# Always use the audio file explicitly named for this story.
audio = ROOT / "যে আলোটা জ্বলে থাকে.mp3"
if not audio.is_file():
    raise SystemExit(f"Missing story soundtrack: {audio}")

# Story order follows the lyrics:
# waiting home -> farewell -> train -> city -> mother waiting -> parents aging
# -> son sees the home again -> return -> reunion -> meal together.
image_names = [
    "01.webp", "02.webp", "03.webp", "04.webp", "05.webp",
    "09.webp", "10.webp", "06.webp", "07.webp", "08.webp"
]
images = [ROOT / name for name in image_names]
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

WIDTH, HEIGHT, FPS = 1920, 1080, 30
TRANSITION = 1.25

# Time shares are mapped to the song's story arc, not shuffled.
# Opening/ departure / train / city / waiting / family aging / return / reunion / home.
weights = [9, 10, 9, 10, 13, 10, 9, 9, 10, 11]
weight_total = sum(weights)
visible_durations = [duration * w / weight_total for w in weights]

# Give all but the last still one extra transition-length; xfade consumes it.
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
    # A slow, alternating Ken Burns move keeps each still cinematic and readable.
    zoom = (
        "min(1+on*0.00018,1.065)"
        if i % 2 == 0
        else "max(1.0,1.065-on*0.00018)"
    )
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

# Split soundtrack: one copy is heard, the other drives the visible waveform.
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
    "-c:v", "libx264", "-preset", "medium", "-crf", "20",
    "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p",
    "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
    "-movflags", "+faststart", str(output)
]

print("Audio source:", audio)
print("Audio duration:", round(duration, 3))
print("Story image order:", image_names)
subprocess.run(command, check=True)

report = probe_json(output)
timeline = []
cursor = 0.0
scene_names = [
    "The home and its waiting light",
    "The son leaves home",
    "The train journey",
    "The crowded city and phone call",
    "Mother waiting at home",
    "The parents growing older",
    "The son sees the home through the rain",
    "The return to the old house",
    "The reunion at the doorway",
    "The meal and return to family"
]
for image, scene, visible in zip(images, scene_names, visible_durations):
    timeline.append({
        "image": image.name,
        "scene": scene,
        "start_seconds": round(cursor, 3),
        "end_seconds": round(cursor + visible, 3)
    })
    cursor += visible

(DIST / "video-info.json").write_text(json.dumps({
    "source_audio": audio.name,
    "source_images": image_names,
    "image_timeline": timeline,
    "visualizer": "FFmpeg showwaves, driven by the soundtrack",
    "on_screen_text": "none",
    "duration_seconds": duration,
    "output": str(output),
    "probe": report
}, ensure_ascii=False, indent=2))
print(json.dumps(report, indent=2))
