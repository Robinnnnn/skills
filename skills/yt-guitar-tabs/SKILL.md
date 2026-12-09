---
name: yt-guitar-tabs
description: Transcribe a YouTube solo guitar performance to timestamped tablature, Guitar Pro and MIDI, with local note detection and per-attack video fingering checks through OpenRouter. Review a saved phrase independently using local source frames.
---

# YouTube guitar tab

Use the supplied video URL. Work in an output directory separate from the skill. On macOS, Linux or WSL, use uv, FFmpeg (with ffprobe) and Deno on PATH. The launcher provisions Python 3.11 and pinned analysis packages in the user's cache. Resolve the launcher from this skill’s installation directory.

```sh
/path/to/yt-guitar-tabs/scripts/transcribe --check --output local-check
/path/to/yt-guitar-tabs/scripts/transcribe 'https://youtu.be/VIDEO_ID'
```

The free check generates audio and writes tab, MIDI and GP5 without a key. For the video run, use OPENROUTER_API_KEY from the user's environment and confirm the task authorizes paid video review. Never print the key or ask for its value in chat. Basic Pitch ONNX detects notes locally and the mapper selects playable fingerings. For each attack, a short clip and up to three candidate shapes go to Gemini Decisions 1 on OpenRouter. A separate metered agent may incur token charges in addition to the video checks. A subscription-based agent uses its own plan limits.

Transcribe the full recording from the beginning, including when the supplied URL contains a timestamp. Defaults are six strings in standard tuning, no capo and 22 frets. For another setup, pass e.g. `--tuning D2,A2,D3,G3,B3,E4 --capo 2 --frets 22` and report it. Frets are relative to the capo. Use `--output DIRECTORY` for another destination or alternate tuning.

Deliver tab.txt, tab.gp5, performance.mid, notes.json and decisions.json from guitar-tabs/VIDEO_ID/. Include the title, source, tuning, representative uncertain timestamps, omitted unplayable detections and cost coverage. ASCII and MIDI retain source-clock timing. GP5 starts at the first attack and approximates rhythms on a 120 BPM grid. Inspect the actual video and surrounding sustains before proposing string changes. A visual vote ranks the suggested shapes. Obscured hands, full mixes and slides can reduce accuracy.

If YouTube declines delivery, report the source failure. If visual review fails, keep the tab, MIDI, media and cache. Run the same command to resume saved successful checks. Report known USD charges and incomplete receipts separately.

## Review a phrase

To double-check a passage, use its saved run and source-clock times. This command runs offline with Python 3, FFmpeg and ffprobe. It creates a new folder and preserves the original exports.

```sh
/path/to/yt-guitar-tabs/scripts/transcribe --review-phrase guitar-tabs/VIDEO_ID --start 0:08 --end 0:14
```

It uses the cached video. Pass `--video original.mp4` when the original is elsewhere or the cache contains a transformed view. The end time is exclusive. Open the resulting `index.html`, play the phrase with its lead-in and tail, and inspect the before/on/after frames for each numbered attack. The stills use actual frame presentation timestamps. The context video starts at the source time printed below it. The unranked choices use only detected pitches, tuning, capo and playable fret spans. `phrase.json` also includes neighboring pitches and sustains.

For each disputed attack, follow the plucking and fretting hands. Re-establish string orientation and fret landmarks after a camera cut. Distinguish a finger touching a string from one hovering above it. An open string can ring alongside a high fretted note. Identify the plucked string and check that it can sound free of the fretting hand or capo. A hidden fingertip alone cannot establish an open string. Use neighboring attacks and sustaining strings to rule out impossible moves.

Report the exact source time, proposed string/fret or **unclear**, and the frame or audible cue supporting it. Note cuts, blur and blocked contacts where relevant. Compare your independent observations with the existing tab only after recording them. The review packet leaves score changes to a separate editing step.
