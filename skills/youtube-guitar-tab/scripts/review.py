"""Compare each attack to pitch-equivalent playable shapes using video Decisions."""
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import math
import os
from pathlib import Path
import random
import subprocess
import tempfile
import time

import requests
from fingerings import local_cost, placement, shapes

MODEL = "google/gemini-decision-1"
ENDPOINT = "https://openrouter.ai/api/alpha/decisions"
PROMPT = ("This clip shows a guitar performance. The highlighted held frame marks the target attack. "
          "From the motion and visible fretboard, choose the proposed fingering for the newly attacked "
          "notes. String 1 is the thinnest string. Choose unclear when you cannot distinguish the "
          "alternatives, the fretboard is hidden, or none is consistent with the picture.")


def save_json(path, obj):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
        json.dump(obj, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write("\n")
    os.replace(handle.name, path)


def candidates(event, tuning, frets):
    tab = tuple((n["string"], n["fret"]) for n in event["notes"])
    choices = sorted(shapes(event["notes"], tuning, frets), key=lambda s: (local_cost(s), s))
    chosen = [tab]
    for s in choices:
        if len(chosen) < 3 and all(abs((placement(s) or 0) - (placement(g) or 0)) >= 2 for g in chosen):
            chosen.append(s)
    for s in choices:
        if len(chosen) < 3 and s not in chosen:
            chosen.append(s)
    random.Random(event["time"]).shuffle(chosen)
    options = dict(zip("ABC", chosen))
    return options, next(k for k,v in options.items() if v == tab)


def clip_bytes(video, onset, destination):
    first = max(0, onset-.22)
    target = round((onset-first)*24)
    # Normalize VFR input to a fixed time base before marking the attack. The
    # complete frame supports left-handed, portrait and off-center guitarists.
    vf = (f"fps=24,tpad=stop_mode=clone:stop_duration=0.4,trim=end_frame={target+8},"
          "scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,"
          f"drawbox=x=0:y=0:w=iw:h=ih:color=lime:t=5:enable='eq(n,{target})',"
          f"setpts='(N*2+if(gt(N,{target}),26,0))/(24*TB)',fps=12,format=yuv420p")
    subprocess.run(["ffmpeg","-v","error","-nostdin","-y","-ss",str(first),"-i",str(video),
                    "-an","-vf",vf,"-filter_threads","1","-c:v","libx264","-threads","1",
                    "-preset","veryfast","-crf","18",str(destination)], check=True)
    return "data:video/mp4;base64," + base64.b64encode(destination.read_bytes()).decode()


def review_events(events, video, track_id, cache, tuning, capo, frets, workers, checkpoint):
    cache.mkdir(exist_ok=True)
    # Hash actual media bytes and implementation; changed inputs invalidate cached votes.
    digest = hashlib.sha256(Path(__file__).read_bytes())
    with video.open("rb") as f:
        for chunk in iter(lambda: f.read(1024*1024), b""):
            digest.update(chunk)
    version = digest.hexdigest()
    def one(event):
        choices, tab = candidates(event,tuning,frets)
        descriptions = {k: " + ".join(f"string {s} fret {f}" for s,f in shape) for k,shape in choices.items()}
        descriptions["unclear"] = "Unclear from the video"
        fingerprint = [version, MODEL, track_id, event, descriptions, tuning, capo]
        name = hashlib.sha256(json.dumps(fingerprint,sort_keys=True).encode()).hexdigest()
        path = cache/(name+".json")
        if path.exists():
            return json.loads(path.read_text())
        with tempfile.TemporaryDirectory(dir=cache) as folder:
            clip = clip_bytes(video, event["time"], Path(folder)/"attack.mp4")
        question = "Which fingering matches the highlighted attack? " + " | ".join(f"{k} = {v}" for k,v in descriptions.items())
        payload = {"model": MODEL, "state": [PROMPT + f" Capo fret {capo}; candidate frets are relative to the capo.",
                   {"type":"video_url", "video_url":{"url":clip}}],
                   "questions":{"position":{"type":"choice","instructions":question,"criteria":dict.fromkeys(descriptions)}}}
        for retry in range(4):
            response = requests.post(ENDPOINT, headers={"Authorization":"Bearer "+os.environ["OPENROUTER_API_KEY"]},
                                     json=payload, timeout=(20,180))
            if response.status_code != 429 or retry == 3:
                response.raise_for_status()
                break
            wait = response.headers.get("Retry-After","")
            time.sleep(float(wait) if wait.isdigit() else 2**(retry+1))
        reply = response.json()
        answer = reply["answers"]["position"]
        probs = answer["probabilities"]
        if (set(probs) != set(descriptions) or answer["choice"] not in probs
                or not all(0 <= p <= 1 for p in probs.values()) or not math.isclose(sum(probs.values()),1,abs_tol=.002)):
            raise ValueError("Invalid probability distribution from Decisions")
        usage = reply.get("usage") or {}
        cost = usage.get("cost")
        result = {"time":event["time"], "candidates":descriptions, "baseline":tab, "choice":answer["choice"],
                  "probabilities":probs, "confidence":answer["confidence"], "request_id":reply["id"],
                  "model":reply["model"], "cost_usd":cost, "cost_source":"provider usage.cost" if cost is not None else None}
        save_json(path,result)
        return result
    results = []
    checkpoint(results)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(one,e) for e in events]
        try:
            for future in as_completed(futures):
                results.append(future.result())
                if len(results)%25 == 0 and len(results)<len(events):
                    checkpoint(results)
        except BaseException:
            for future in futures:
                future.cancel()
            checkpoint(results)
            raise
    if len({r["request_id"] for r in results}) != len(events):
        raise ValueError("Expected a distinct Decisions response per attack")
    checkpoint(results)
