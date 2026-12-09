"""Transcribe a YouTube guitar performance. Run via the adjacent transcribe launcher."""
import argparse
from decimal import Decimal
from collections import Counter
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pretty_midi
from yt_dlp import YoutubeDL
from yt_dlp.extractor.youtube import YoutubeIE

from transcribe import detect
from export_tab import write_outputs
from fingerings import limit_sustains, map_guitar
from review import MODEL, review_events, save_json


def get_video(url, cache):
    meta_path = cache/"source.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text())
        if (cache/meta["file"]).is_file():
            return meta
    opts = {"format":"bv*+ba/b", "outtmpl":str(cache/"source.%(ext)s"),
            "noplaylist": True, "merge_output_format":"mkv", "noprogress":True}
    with YoutubeDL(opts) as downloader:
        info = downloader.extract_info(url, download=True)
    video = Path(info.get("filepath") or downloader.prepare_filename(info))
    if not video.exists():
        video = next(p for p in cache.glob("source.*") if p.suffix in (".mkv",".mp4",".webm",".mov"))
    streams = subprocess.check_output(["ffprobe","-v","error","-show_entries","stream=codec_type",
                                       "-of","csv=p=0",str(video)],text=True).splitlines()
    if not {"video","audio"}.issubset(streams):
        raise ValueError("Downloaded source must contain both video and audio")
    meta = {"id":info["id"], "title":info["title"], "artist":info.get("uploader") or "",
            "url":info["webpage_url"], "duration":info.get("duration"), "file":video.name}
    save_json(meta_path,meta)
    return meta


def run(args):
    fixture = args.check
    url = "https://youtu.be/00000000000" if fixture else args.url or ""
    if not YoutubeIE.suitable(url) or "://" not in url:
        raise ValueError("Supply a YouTube video URL.")
    vid = YoutubeIE.extract_id(url)
    names = args.tuning.split(",")
    if len(names)!=6:
        raise ValueError("Supply six tuning notes, low to high.")
    tuning = [pretty_midi.note_name_to_number(s.strip()) + args.capo for s in reversed(names)]
    if not (0 <= args.capo < args.frets <= 30) or not (0 <= min(tuning) and max(tuning)+args.frets-args.capo<=127):
        raise ValueError("Check the capo, tuning and physical fret count.")
    if args.workers < 1:
        raise ValueError("The worker count must be positive.")
    if not fixture and not os.environ.get("OPENROUTER_API_KEY"):
        raise ValueError("Set OPENROUTER_API_KEY in the environment.")
    for command in ("ffmpeg","ffprobe"):
        if not shutil.which(command):
            raise ValueError(f"Install {command} and make it available on PATH.")
    dest = (args.output or Path("guitar-tabs")/vid).resolve()
    dest.mkdir(exist_ok=True,parents=True)
    lock = (dest/".transcribe.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ValueError(f"Another transcription is using {dest}")
    settings = {"id":vid, "tuning_low_to_high":names, "capo":args.capo, "physical_frets":args.frets}
    manifest = dest/"settings.json"
    if manifest.exists() and json.loads(manifest.read_text()) != settings:
        raise ValueError("This output belongs to a different recording or tuning. Choose a new --output directory.")
    if not manifest.exists() and set(p.name for p in dest.iterdir())-{".transcribe.lock"}:
        raise ValueError("Choose an empty output directory to avoid overwriting existing files.")
    save_json(manifest,settings)
    cache = dest/".cache"
    cache.mkdir(exist_ok=True)
    if fixture:
        source = {"file":"fixture.wav","title":"Offline test","artist":"","url":"synthetic fixture"}
        audio = cache/source["file"]
        if not audio.exists():
            subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i",
                            "aevalsrc=0.7*sin(2*PI*220*t)*exp(-4*mod(t\\,0.6)):d=3",str(audio)],check=True)
    else:
        source = get_video(url,cache)
    video = cache/source["file"]
    frets = args.frets-args.capo
    notes = detect(video,tuning,frets,cache)
    events,dropped = map_guitar(notes,tuning,frets)
    if not events:
        raise ValueError("No playable guitar notes detected. Check the audio, tuning and source mix.")
    limit_sustains(events)
    with tempfile.TemporaryDirectory(dir=dest) as staging:
        stage = Path(staging)
        write_outputs(stage,source["title"],source["artist"],source["url"],events,tuning,args.capo,args.frets)
        save_json(stage/"notes.json",{"source":source["url"],"settings":settings,"events":events,
                                    "omitted_unplayable_detections":dropped})
        for p in stage.iterdir():
            os.replace(p,dest/p.name)
    if fixture:
        print(f"Offline check wrote {len(events)} playable attacks to {dest}.")
        return
    print(f"Verified tab and MIDI written to {dest}. Reviewing {len(events)} video attacks.", flush=True)
    def checkpoint(results):
        known = [Decimal(str(r["cost_usd"])) for r in results if r["cost_usd"] is not None]
        subtotal = float(sum(known)) if known else None
        complete = len(results) == len(events)
        counts = Counter("unclear" if r["choice"] == "unclear" else "agrees" if r["choice"] == r["baseline"]
                         else "alternative" for r in results)
        cost = {"currency":"USD","reported_requests":len(known),"completed_requests":len(results),
                "known_subtotal_usd":subtotal,
                "total_usd":subtotal if complete and len(known)==len(events) else None,
                "scope":"Saved successful Gemini Decisions 1 responses for this transcription; excludes unreported or failed requests."}
        save_json(dest/"decisions.json",{"model":MODEL,"complete":complete,"attacks":len(events),
                                        "summary":dict(sorted(counts.items())),"cost":cost,"results":sorted(results,key=lambda r:r["time"])})
        print(f"Reviewed {len(results)}/{len(events)} attacks",flush=True)
        if complete:
            print(json.dumps({"output":str(dest),"notes":sum(len(e["notes"]) for e in events),
                              "review":dict(sorted(counts.items())),"cost":cost},indent=2))
    review_events(events, video, vid, cache/"decisions", tuning,args.capo,frets,args.workers,checkpoint)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url",nargs="?")
    parser.add_argument("--check",action="store_true",help="Run a generated offline audio fixture without a key or model calls.")
    parser.add_argument("--output",type=Path)
    parser.add_argument("--tuning",default="E2,A2,D3,G3,B3,E4",help="Open strings low to high, before capo")
    parser.add_argument("--capo",type=int,default=0)
    parser.add_argument("--frets",type=int,default=22,help="Last physical fret on the instrument")
    parser.add_argument("--workers",type=int,default=4,help="Concurrent Gemini Decisions 1 requests")
    try:
        run(parser.parse_args())
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
