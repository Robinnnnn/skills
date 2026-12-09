"""Group polyphonic plucks, then search string/fret paths across the performance."""
from itertools import product
from statistics import median


def shapes(notes, tuning, frets):
    pools = [
        [(i, n["pitch"] - p) for i, p in enumerate(tuning, 1) if 0 <= n["pitch"] - p <= frets]
        for n in notes
    ]
    if len(pools) > 6:
        return []
    possible = []
    for grip in product(*pools):
        if len({s for s, _ in grip}) != len(grip):
            continue
        stopped = sorted({f for _, f in grip if f})
        if stopped and stopped[-1] - stopped[0] > (5 if stopped[0] >= 7 else 4):
            continue
        # A partial barre may cover contiguous strings fretted higher, but
        # an open string (or a lower fretted note) breaks the barre.
        fingers = 0
        by_string = dict(grip)
        for fret in stopped:
            last = None
            for string in sorted(s for s, f in grip if f == fret):
                if last is None or any(by_string.get(s, fret) < fret for s in range(last+1, string)):
                    fingers += 1
                last = string
        if fingers <= 4:
            possible.append(grip)
    return possible


def local_cost(grip):
    frets = [f for _, f in grip if f]
    if not frets:
        return 0.
    return max(0, max(frets)-min(frets)-2)**2 * .55 + .065*max(frets)


def placement(grip):
    frets = [f for _, f in grip if f]
    return median(frets) if frets else None


def map_guitar(notes, tuning, fret_count):
    groups = []
    for n in sorted(notes, key=lambda n: (n["start"], n["pitch"])):
        if (not groups or n["start"]-groups[-1][0]["start"] > .035
                or n["pitch"] in [p["pitch"] for p in groups[-1]]):
            groups.append([])
        groups[-1].append(n)
    dropped, events = [], []
    # Each state tracks still-ringing strings plus a predecessor for backtracking.
    states = [(0., {}, None, None)]
    history = []
    for group in groups:
        grip_options = shapes(group, tuning, fret_count)
        while group and not grip_options:
            loser = min(group, key=lambda n: n["strength"])
            group.remove(loser)
            dropped.append(loser)
            grip_options = shapes(group, tuning, fret_count) if group else []
        if not group:
            continue
        time = group[0]["start"]
        unique = {}
        for grip in grip_options:
            hand = placement(grip)
            cost = local_cost(grip)
            for i, (prev_cost, rings, prev_hand, _) in enumerate(states):
                active = {s: (f, end) for s, (f, end) in rings.items() if end > time}
                shift = 0 if hand is None or prev_hand is None else abs(hand-prev_hand)
                penalty = .48 * shift
                for n, (string, fret) in zip(group, grip):
                    if string in active:
                        penalty += min(3.5, 7*(active[string][1]-time))
                    active[string] = (fret, n["end"])
                held = [f for f, _ in active.values() if f]
                if held:
                    penalty += .55 * max(0, max(held)-min(held)-4)
                total = prev_cost + cost + penalty
                new_hand = hand if hand is not None else prev_hand
                key = (tuple(sorted(active.items())), new_hand)
                if key not in unique or total < unique[key][0]:
                    unique[key] = (total, active, new_hand, (i, grip))
        states = sorted(unique.values(), key=lambda s: s[0])[:32]
        history.append([s[3] for s in states])
        events.append({"time": time, "notes": group})
    index = 0
    for event, level in reversed(list(zip(events, history))):
        index, grip = level[index]
        for n, (s, f) in zip(event["notes"], grip):
            n.update(string=s, fret=f)
    return events, dropped


def limit_sustains(events):
    recent = {}
    for event in events:
        for n in event["notes"]:
            previous = recent.get(n["string"])
            if previous:
                previous["end"] = min(previous["end"], n["start"])
            recent[n["string"]] = n
