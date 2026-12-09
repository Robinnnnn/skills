---
name: youtube-guitar-tab
description: Transcribe a YouTube solo guitar performance to timestamped tablature, Guitar Pro and MIDI, with local note detection and per-attack video fingering checks through OpenRouter.
---

# YouTube guitar tab

Use the supplied video URL. Work in an output directory separate from the skill. On macOS, Linux or WSL, use uv, FFmpeg (with ffprobe) and Deno on PATH. The launcher provisions Python 3.11 and pinned analysis packages in the user's cache. Resolve the launcher from this skill’s installation directory.

```sh
/path/to/youtube-guitar-tab/scripts/transcribe --check --output local-check
/path/to/youtube-guitar-tab/scripts/transcribe 'https://youtu.be/VIDEO_ID'
```

The free check generates audio and writes tab, MIDI and GP5 without a key. For the video run, use OPENROUTER_API_KEY from the user's environment and confirm the task authorizes paid video review. Never print the key or ask for its value in chat. Basic Pitch ONNX detects notes locally and the mapper selects playable fingerings. For each attack, a short clip and up to three candidate shapes go to Gemini Decision 1 on OpenRouter. A separate metered agent may incur token charges in addition to the Gemini calls. A subscription-based agent uses its own plan limits.

Transcribe the full recording from the beginning, including when the supplied URL contains a timestamp. Defaults are six strings in standard tuning, no capo and 22 frets. For another setup, pass e.g. `--tuning D2,A2,D3,G3,B3,E4 --capo 2 --frets 22` and report it. Frets are relative to the capo. Use `--output DIRECTORY` for another destination or alternate tuning.

Deliver tab.txt, tab.gp5, performance.mid, notes.json and decisions.json from guitar-tabs/VIDEO_ID/. Include the title, source, tuning, representative uncertain timestamps, omitted unplayable detections and cost coverage. ASCII and MIDI retain source-clock timing. GP5 starts at the first attack and approximates rhythms on a 120 BPM grid. Inspect the actual video and surrounding sustains before proposing string changes. A visual vote ranks the suggested shapes. Obscured hands, full mixes and slides can reduce accuracy.

If YouTube declines delivery, report the source failure. If visual review fails, keep the tab, MIDI, media and cache. Run the same command to resume saved successful checks. Report known USD charges and incomplete receipts separately.
