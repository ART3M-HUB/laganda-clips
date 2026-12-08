"""Väljer B-roll per mening: rätt bild till rätt ord, inga upprepningar.

1. Klippet delas vid naturliga ställen i talet (meningsslut, kommatecken,
   pauser) i bitar på ca 2–5 s.
2. Orden som sägs i varje bit översätts till taggar via "keywords" i
   config/broll_scenes.json (t.ex. "sprint", "vertical" -> sprint, hopp).
3. Varje bit får den scen som bäst matchar taggarna (sedan klippets "topics"
   i planen, sist rörelse). En scen används aldrig två gånger i samma avsnitt
   så länge det finns andra som passar, och aldrig två gånger i samma klipp.

Scenerna (film k, sekund s–e, taggar) står i config/broll_scenes.json och är
skrivna efter att varje film gåtts igenom bildruta för bildruta.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCENES_FILE = ROOT / "config" / "broll_scenes.json"

MIN_SEG, MAX_SEG = 2.0, 4.8


def load():
    data = json.loads(SCENES_FILE.read_text())
    kw = {tag: [re.compile(rf"^{p}$", re.I) for p in pats] for tag, pats in data["keywords"].items()}
    return data["scenes"], kw


def tags_in(text_words, kw):
    found = {}
    for w in text_words:
        clean = re.sub(r"[^\wåäöÅÄÖ-]", "", w).lower()
        for tag, pats in kw.items():
            if any(p.match(clean) for p in pats):
                found[tag] = found.get(tag, 0) + 1
    return found


def cut_points(words, dur):
    """Bitar [(start, slut)] i klippets tid, delade vid naturliga ställen."""
    # kandidater: efter ord som avslutar mening/sats, eller före en paus
    cands = []
    for i, w in enumerate(words[:-1]):
        gap = words[i + 1]["s"] - w["e"]
        strength = 0
        if re.search(r"[.!?]$", w["w"]):
            strength = 3
        elif re.search(r"[,;:]$", w["w"]):
            strength = 2
        if gap > 0.35:
            strength += 2
        if strength:
            # byt mitt i pausen, eller strax innan nästa ord börjar
            t = w["e"] + min(gap, 0.6) / 2 if gap > 0 else words[i + 1]["s"]
            cands.append((t, strength))
    cuts, last = [0.0], 0.0
    while dur - last > MAX_SEG:
        window = [(t, s) for t, s in cands if MIN_SEG <= t - last <= MAX_SEG]
        if window:
            # starkast ställe; vid lika, det som ger längst bit
            t = max(window, key=lambda c: (c[1], c[0]))[0]
        else:
            t = last + min(3.5, (dur - last) / 2)
        if dur - t < MIN_SEG:  # lämna inte en för kort sista bit
            t = last + (dur - last) / 2
        cuts.append(t)
        last = t
    cuts.append(dur)
    return list(zip(cuts[:-1], cuts[1:]))


def choose(words, dur, topics, used_episode, scenes=None, kw=None):
    """Returnerar [(start, slut, scen)] för ett klipp."""
    if scenes is None:
        scenes, kw = load()
    segs = cut_points(words, dur)
    used_clip, prev_k, out = set(), None, []
    for a, b in segs:
        # orden i biten (och de första orden i nästa, så bilden kommer i takt med ordet)
        said = [w["w"] for w in words if a - 0.2 <= w["s"] < b + 0.4]
        hits = tags_in(said, kw)
        need = b - a

        def score(sc):
            ln = sc["e"] - sc["s"]
            st = set(sc["tags"])
            sc_ = sum(10 * n for t, n in hits.items() if t in st)
            sc_ += sum(3 for t in topics if t in st)
            sc_ += min(sc.get("motion", 0), 20) * 0.1
            if sc["id"] in used_episode:
                sc_ -= 25
            if sc["k"] == prev_k:
                sc_ -= 8
            if ln < need:
                sc_ -= 50
            return sc_

        cands = [sc for sc in scenes if sc["id"] not in used_clip]
        best = max(cands, key=score)
        out.append((a, b, best, sorted(hits)))
        used_clip.add(best["id"])
        used_episode.add(best["id"])
        prev_k = best["k"]
    return out
