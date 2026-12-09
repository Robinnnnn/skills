"""Prepare a blind phrase review from a saved transcription and its original local video."""
import argparse
from bisect import bisect_right
from fractions import Fraction
from html import escape
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from fingerings import shapes


def seconds(value):
    """Accept seconds or minutes:seconds, on the saved source clock."""
    try:
        parts = value.split(":")
        if len(parts) == 2 and parts[0].isdigit() and 0 <= float(parts[1]) < 60:
            number = 60 * int(parts[0]) + float(parts[1])
        elif len(parts) == 1:
            number = float(value)
        else:
            raise ValueError
        if math.isfinite(number) and number >= 0:
            return number
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("Use nonnegative seconds or minutes:seconds.")


def midi(note):
    name = note.strip().replace("♯", "#").replace("♭", "b")
    match = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d+)", name)
    if not match:
        raise ValueError(f"Unsupported tuning note {note!r}")
    letter, accidental, octave = match.groups()
    pitch = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[letter.upper()]
    return 12 * (int(octave) + 1) + pitch + {"#": 1, "b": -1, "": 0}[accidental]


def probe(video, *options):
    raw = subprocess.check_output(["ffprobe", "-v", "error", *options, "-of", "json", str(video)])
    return json.loads(raw)


def ffmpeg(*options):
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *map(str, options)], check=True)


def frames_in(video, start, end, origin):
    # Seeking by interval can land on an earlier keyframe. Keep its timestamp so
    # the image actually displayed at an onset can be identified on VFR media.
    first = max(0, start - 2)
    end_pts = end + origin + 1
    frames = probe(video, "-select_streams", "v:0", "-read_intervals",
                   f"{first + origin:.9f}%{end_pts:.9f}", "-show_frames",
                   "-show_entries", "frame=best_effort_timestamp,best_effort_timestamp_time,duration_time,pkt_duration_time")["frames"]
    result = []
    for f in frames:
        if "best_effort_timestamp_time" in f and "best_effort_timestamp" in f:
            t = float(f["best_effort_timestamp_time"]) - origin
            duration = float(f.get("duration_time", f.get("pkt_duration_time", 0)))
            result.append((t, int(f["best_effort_timestamp"]), duration))
    return sorted(result)


def write_frames(video, frames, folder, time_base):
    # Match integer presentation timestamps from ffprobe, preserving the source
    # clock during extraction. Re-encoding a guessed seek time can choose a later frame.
    start = max(0, frames[0][0] - 1)
    pts = [p for _, p, _ in frames]
    terms = "+".join(f"eq(pts,{p})" for p in pts)
    # A filter file also supports long, dense phrases without shell argument limits.
    filt = folder / "select.filter"
    filt.write_text(f"settb={time_base},select='{terms}'")
    ffmpeg("-copyts", "-ss", f"{start:.9f}", "-i", video, "-map", "0:v:0", "-an",
           "-filter_script:v", filt, "-fps_mode", "passthrough", "-frames:v", len(pts),
           "-q:v", 2, "-threads", 1, folder / "frame-%06d.jpg")
    filt.unlink()
    paths = sorted(folder.glob("frame-*.jpg"))
    if len(paths) != len(frames):
        raise ValueError("The saved source could not reproduce every requested frame.")
    return {p: {"file": "frames/" + path.name, "sourceTime": round(t, 9), "pts": p}
            for (t, p, _), path in zip(frames, paths)}


def describe_event(event):
    return {"time": event["time"], "notes": [
        {key: n[key] for key in ("pitch", "start", "end")} for n in event["notes"]
    ]}


def review_html(packet):
    sections = []
    for row in packet["attacks"]:
        pictures = []
        for phase, frame in row["frames"].items():
            if frame:
                pictures.append(f'<figure><a href="{frame["file"]}"><img src="{frame["file"]}" '
                                f'alt="{phase} at {frame["sourceTime"]:.6f} seconds"></a>'
                                f'<figcaption>{phase} · {frame["sourceTime"]:.6f} s</figcaption></figure>')
            else:
                pictures.append(f"<figure><figcaption>{phase} · no source frame</figcaption></figure>")
        options = [" + ".join(f'string {string}, {"open" if fret == 0 else f"fret {fret}"}'
                              for string, fret in shape) for shape in row["candidates"]]
        notes = ", ".join(f'{n["pitch"]} @ {n["start"]:.5f} s' for n in row["notes"])
        sections.append(f'<article><h2>Attack {row["attack"]} · {row["time"]:.5f} s</h2><p>MIDI {notes}</p>'
                        f'<div class="frames">{"".join(pictures)}</div><details><summary>'
                        f'{len(options)} pitch-equivalent fingerings</summary><ol>'
                        + "".join(f"<li>{option}</li>" for option in options) + "</ol></details></article>")
    setup = packet["setup"]
    return ("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Phrase review</title><style>body{font:16px/1.4 system-ui;margin:2rem auto;padding:0 1rem;max-width:72rem}
video{max-height:48vh;max-width:100%}.frames{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.5rem}
figure{margin:0}img{width:100%;height:auto}figcaption,p{font-size:.9rem;color:#444}article{margin:2rem 0}summary{cursor:pointer}</style>
<h1>Phrase review</h1>""" +
        f'<p>{escape(", ".join(setup["tuningLowToHigh"]))} · capo {setup["capo"]}. '
        'String 1 is the thinnest. Fret 0 rings open relative to the capo.</p>'
        f'<video controls preload="metadata" src="context.mp4"></video><p>Clip starts at source time '
        f'{packet["clipStart"]:.5f} s. Frame times below use the source clock.</p>'
        '<p>Watch the hands across each attack. Record any change of shot, blocked contact or pluck '
        'you cannot see. Choose unclear if several shapes fit. A hand high on the neck can leave '
        'another string ringing open.</p>' + "".join(sections) + "</html>")


def run(args):
    run_dir = args.run.resolve()
    data = json.loads((run_dir / "notes.json").read_text())
    setup = data.get("settings") or json.loads((run_dir / "settings.json").read_text())
    video = args.video
    if not video:
        media = json.loads((run_dir / ".cache/source.json").read_text())
        video = run_dir / ".cache" / media["file"]
    video = video.resolve()
    if not video.is_file():
        raise ValueError("Supply the original local source video with --video.")
    info = probe(video, "-select_streams", "v:0", "-show_entries",
                 "format=start_time,duration:stream=time_base")
    if not info.get("streams"):
        raise ValueError("The saved source needs a video track.")
    origin = float(info["format"].get("start_time", 0))
    duration = float(info["format"]["duration"])
    time_base = Fraction(info["streams"][0]["time_base"])
    if not (0 <= args.start < args.end <= duration + 1e-5):
        raise ValueError(f"Select a nonempty interval within the {duration:g}-second recording.")
    events = data["events"]
    chosen = [(i, event) for i, event in enumerate(events) if args.start <= event["time"] < args.end]
    if not chosen:
        raise ValueError("There are no detected attacks in that interval.")
    clip_start, clip_end = max(0, args.start - .75), min(duration, args.end + .75)
    frames = frames_in(video, clip_start, clip_end, origin)
    if not frames:
        raise ValueError("No video frames were found near this phrase.")
    frame_times = [t for t, _, _ in frames]
    last_time, _, last_duration = frames[-1]
    frame_end = min(duration, last_time + last_duration) if last_duration else last_time
    tuning = [midi(t) + setup["capo"] for t in reversed(setup["tuning_low_to_high"])]
    frets = setup["physical_frets"] - setup["capo"]
    if len(tuning) != 6 or frets <= 0:
        raise ValueError("Expected a six-string transcription with playable frets.")
    all_frames, attacks = set(), []
    for i, event in chosen:
        onset = event["time"]
        frame_selection = {}
        for state, when in (("before", onset-.125), ("at", onset), ("after", onset+.125)):
            pos = bisect_right(frame_times, when) - 1
            has_image = pos >= 0 and 0 <= when < duration and (when <= last_time or when < frame_end)
            frame = frames[pos] if has_image else None
            frame_selection[state] = frame
            if frame is not None:
                all_frames.add(frame)
        # Lexical ordering is neutral. No positions from an earlier tab or vote
        # are consulted when enumerating the fingering for these pitches.
        attacks.append({**describe_event(event), "attack": i + 1, "frames": frame_selection,
                        "candidates": sorted(shapes(event["notes"], tuning, frets))})
    dest = (args.output or run_dir / f"phrase-{args.start:g}-{args.end:g}").resolve()
    if dest.exists():
        raise ValueError(f"Output already exists: {dest}. Use a new --output directory.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".phrase-", dir=dest.parent) as tmp:
        stage = Path(tmp) / "packet"
        frame_dir = stage / "frames"
        frame_dir.mkdir(parents=True)
        images = write_frames(video, sorted(all_frames), frame_dir, time_base) if all_frames else {}
        for row in attacks:
            row["frames"] = {key: images.get(frame[1]) if frame else None for key, frame in row["frames"].items()}
        ffmpeg("-ss", clip_start, "-i", video, "-t", clip_end - clip_start, "-map", "0:v:0", "-map", "0:a:0?",
               "-vf", "scale=w='min(1280,trunc(iw/2)*2)':h=-2,format=yuv420p",
               "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", "-movflags", "+faststart", stage / "context.mp4")
        neighbors = [describe_event(e) for e in events
                     if e["time"] < clip_end and any(n["end"] > clip_start for n in e["notes"])
                     and not args.start <= e["time"] < args.end]
        packet = {
            "start": args.start, "end": args.end, "clipStart": clip_start, "clipEnd": clip_end,
            "sourceTimeBase": str(time_base), "sourceOrigin": origin,
            "setup": {
                "tuningLowToHigh": setup["tuning_low_to_high"], "capo": setup["capo"],
                "physicalFrets": setup["physical_frets"],
            },
            "contextAttacks": neighbors, "attacks": attacks,
        }
        (stage / "phrase.json").write_text(json.dumps(packet, allow_nan=False, indent=2) + "\n")
        (stage / "index.html").write_text(review_html(packet), encoding="utf-8")
        stage.rename(dest)
    print(f"{len(attacks)} attacks, {len(images)} source frames. Open {dest / 'index.html'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Existing output directory containing notes.json")
    parser.add_argument("--start", type=seconds, required=True, help="First included source time")
    parser.add_argument("--end", type=seconds, required=True, help="Exclusive end time")
    parser.add_argument("--video", type=Path, help="Original local video if the cached source is elsewhere")
    parser.add_argument("--output", type=Path, help="New folder for the review packet")
    try:
        run(parser.parse_args())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
