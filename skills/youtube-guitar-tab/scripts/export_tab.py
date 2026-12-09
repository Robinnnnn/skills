"""Timestamped ASCII, performance MIDI, and editable GP5, preserving each attack."""
from pathlib import Path
import guitarpro
from guitarpro import models as gp
import pretty_midi


def write_outputs(folder, title, artist, url, events, tuning, capo, frets):
    labels = [pretty_midi.note_number_to_name(p-capo) for p in tuning]
    lines = [title, artist, url, "Tuning, low to high: " + " ".join(reversed(labels)),
             f"Capo: {capo}; fret numbers are relative to the capo.",
             "Times are seconds from the start of the source. Stacked numbers sound together.", ""]
    for start in range(0, len(events), 12):
        block = events[start:start+12]
        times = [f"{e['time']:.2f}" for e in block]
        lines.append("sec  " + " ".join(times))
        for string, label in enumerate(labels, 1):
            values = [next((str(n["fret"]) for n in e["notes"] if n["string"] == string), "-") for e in block]
            lines.append(f"{label:3} |" + "".join(v.ljust(len(t)+1, "-") for t,v in zip(times,values)) + "|")
        lines.append("")
    (folder/"tab.txt").write_text("\n".join(lines) + "\n")
    midi = pretty_midi.PrettyMIDI(resolution=960)
    strings = [pretty_midi.Instrument(25, name=f"Guitar string {i}") for i in range(1,7)]
    for e in events:
        for n in e["notes"]:
            strings[n["string"]-1].notes.append(pretty_midi.Note(n["velocity"], n["pitch"], n["start"], n["end"]))
    midi.instruments.extend(g for g in strings if g.notes)
    midi.write(str(folder/"performance.mid"))
    reloaded = pretty_midi.PrettyMIDI(str(folder/"performance.mid"))
    actual = sorted((g.name,n.pitch,n.start,n.end) for g in reloaded.instruments for n in g.notes)
    expected = sorted((g.name,n.pitch,n.start,n.end) for g in strings for n in g.notes)
    if len(actual) != len(expected) or any(a[:2]!=b[:2] or abs(a[2]-b[2])>.001 or abs(a[3]-b[3])>.001
                                           for a,b in zip(actual,expected)):
        raise ValueError("MIDI pitch or timing verification failed")
    write_gp5(folder/"tab.gp5", title, artist, url, events, tuning, capo, frets)


def write_gp5(path, title, artist, url, events, tuning, capo, frets):
    # 32 slots per second: a 64th-note grid at the editorial tempo of 120.
    # Anchor the GP at first attack; keep exact source time in MIDI and ASCII.
    first = events[0]["time"]
    # GP5 stores metadata in a legacy single-byte code page. Other files retain Unicode.
    legacy = lambda name: name[:100].encode("cp1252", "replace").decode("cp1252")
    song = gp.Song(title=legacy(title), artist=legacy(artist), tempo=120)
    song.notice = [url, f"First attack at {first:.3f}s. Barlines and rhythms use an approximate 120 BPM grid."]
    track = song.tracks[0]
    track.name = "Guitar"
    track.strings = [gp.GuitarString(i, p-capo) for i,p in enumerate(tuning,1)]
    track.offset = capo
    track.fretCount = frets
    track.channel.instrument = 25
    track.measures.clear()
    song.measureHeaders.clear()
    starts, ends = {}, {}
    last = -1
    for event in events:
        slot = max(last+1, round((event["time"]-first)*32))
        starts[slot] = {n["string"]: n for n in event["notes"]}
        for string, n in starts[slot].items():
            ends[slot,string] = max(slot+1, round((n["end"]-first)*32))
        last = slot
    stop = 64*((max(ends.values())+63)//64)
    boundaries = sorted(set(starts) | set(ends.values()) | set(range(0,stop+1,64)))
    ringing = {}
    for a,b in zip(boundaries,boundaries[1:]):
        if a%64 == 0:
            header = gp.MeasureHeader(number=1+a//64, start=960+60*a)
            song.measureHeaders.append(header)
            measure = gp.Measure(track, header)
            track.measures.append(measure)
            voice = measure.voices[0]
        ringing = {s: v for s,v in ringing.items() if v[1]>a}
        new = starts.get(a,{})
        ringing.update({s:(n,ends[a,s]) for s,n in new.items()})
        slot = a
        while slot < b:
            units = 1 << ((b-slot).bit_length()-1)
            beat = gp.Beat(voice, start=960+60*slot, duration=gp.Duration(64//units),
                           status=gp.BeatStatus.normal if ringing else gp.BeatStatus.rest)
            for s, (n, _) in sorted(ringing.items()):
                kind = gp.NoteType.normal if slot == a and s in new else gp.NoteType.tie
                beat.notes.append(gp.Note(beat, string=s, value=n["fret"], velocity=n["velocity"], type=kind))
            voice.beats.append(beat)
            slot += units
    guitarpro.write(song, str(path), version=(5,1,0), encoding="cp1252")
    recovered = guitarpro.parse(str(path)).tracks[0]
    actual = []
    for measure in recovered.measures:
        beats = measure.voices[0].beats
        if sum(b.duration.time for b in beats) != measure.header.length:
            raise ValueError("GP5 measure length verification failed")
        for beat in beats:
            actual.extend(sorted((n.string, n.value) for n in beat.notes if n.type == gp.NoteType.normal))
    expected = [pair for e in events for pair in sorted((n["string"],n["fret"]) for n in e["notes"])]
    if actual != expected or recovered.offset != capo or [s.value+capo for s in recovered.strings] != tuning:
        raise ValueError("GP5 tuning or string/fret verification failed")
