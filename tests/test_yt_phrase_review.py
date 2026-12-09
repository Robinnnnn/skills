import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ENTRY = Path(__file__).resolve().parents[1] / "skills/yt-guitar-tabs/scripts/transcribe"


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class PhrasePacketTest(unittest.TestCase):
    def test_blind_vfr_frames_and_open_strings(self):
        with tempfile.TemporaryDirectory() as temp:
            run = Path(temp)
            cache = run / ".cache"
            cache.mkdir()
            # After normalizing the seven-second source offset, frame times are
            # 0, .2, .6 and .8. A nearest-frame or constant-fps rule gets .55 wrong.
            frames = [("red", (255, 0, 0), .2), ("green", (0, 255, 0), .4),
                      ("blue", (0, 0, 255), .2), ("gray", (64, 64, 64), .2)]
            listing = []
            for name, rgb, duration in frames:
                (cache / f"{name}.ppm").write_bytes(b"P6\n32 24\n255\n" + bytes(rgb) * 32 * 24)
                listing.extend([f"file '{name}.ppm'", f"duration {duration}"])
            (cache / "frames.txt").write_text("\n".join(listing))
            video = cache / "source.mkv"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "concat", "-i", str(cache / "frames.txt"),
                            "-fps_mode", "vfr", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-output_ts_offset", "7", str(video)], check=True)
            (cache / "source.json").write_text(json.dumps({"file": video.name}))
            def event(time, pitch):
                return {"time": time, "notes": [{"pitch": pitch, "start": time, "end": time + .2,
                                                  "string": 999, "fret": 999}]}
            data = {"settings": {"tuning_low_to_high": ["E2","A2","D3","G3","B3","E4"],
                                 "capo": 2, "physical_frets": 22},
                    "events": [event(.25, 60), event(.55, 66), event(.70, 67)]}
            notes = run / "notes.json"
            notes.write_text(json.dumps(data))
            decisions = run / "decisions.json"
            decisions.write_text("Unparseable old votes must never be read.")
            originals = {p: digest(p) for p in (video, notes, decisions)}
            dest = run / "packet"
            cmd = [str(ENTRY), "--review-phrase", str(run), "--start", "0:00.5", "--end", ".70",
                   "--output", str(dest)]
            env = os.environ.copy()
            env.pop("OPENROUTER_API_KEY", None)
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            subprocess.run(cmd, check=True, env=env, capture_output=True)
            packet = json.loads((dest / "phrase.json").read_text())
            self.assertEqual(len(packet["attacks"]), 1)
            row = packet["attacks"][0]
            self.assertEqual((row["attack"], row["time"]), (2, .55))
            self.assertEqual(row["notes"], [{"pitch": 66, "start": .55, "end": .75}])
            self.assertIn([[1, 0]], row["candidates"])
            self.assertIn([[2, 5]], row["candidates"])
            self.assertEqual(packet["sourceOrigin"], 7.)
            self.assertEqual([f["sourceTime"] for f in row["frames"].values()], [.2, .2, .6])
            def pixel(frame):
                return subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(dest / frame["file"]),
                                                "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
            self.assertGreater(pixel(row["frames"]["at"])[1], 220)
            self.assertGreater(pixel(row["frames"]["after"])[2], 220)
            self.assertEqual([n["time"] for n in packet["contextAttacks"]], [.25, .7])
            self.assertTrue((dest / "index.html").is_file())
            self.assertTrue((dest / "context.mp4").stat().st_size > 0)
            self.assertIn(b"already exists", subprocess.run(cmd, env=env, capture_output=True).stderr)
            self.assertEqual(originals, {p: digest(p) for p in originals})
