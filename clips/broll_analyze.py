"""Analyserar B-roll-filmerna så att rätt sekunder kan väljas till rätt ord.

Användning:
    python clips/broll_analyze.py motion        # rörelse per sekund -> work/broll_motion.json
    python clips/broll_analyze.py sheets [K..]  # kontaktark (en bildruta / 2 s) -> work/broll_sheets/

Kontaktarken används för att skriva config/broll_scenes.json för hand: för
varje film de avsnitt där något händer, med taggar (sprint, hopp, knäböj ...).
Rörelsemåttet hjälper att hoppa över början/slutet där inget händer.
"""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import broll  # noqa: E402

ROOT = broll.ROOT
MOTION = ROOT / "work" / "broll_motion.json"
SHEETS = ROOT / "work" / "broll_sheets"
FONT = ROOT / "fonts" / "SairaCondensed-ExtraBold.ttf"


def duration(path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True).stdout
    return float(out.strip() or 0)


def motion(k: int):
    """Medelförändring mellan bildrutor (0–255) per sekund, samt ljusstyrka."""
    path = broll.path_for(k)
    w, h, fps = 64, 64, 6
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf",
                          f"fps={fps},scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)
    d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))
    per_s = [round(float(d[i:i + fps].mean()), 2) for i in range(0, len(d), fps)]
    light = [round(float(f[i:i + fps].mean()), 1) for i in range(0, len(f), fps)]
    return k, {"dur": round(duration(path), 2), "motion": per_s, "light": light}


def tiles_for(k: int, step: float = 2.0, size: int = 220):
    path = broll.path_for(k)
    dur = duration(path)
    out = []
    t = 0.5
    while t < dur:
        img = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v", "1",
                              "-vf", f"scale={size}:{size}:force_original_aspect_ratio=decrease",
                              "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True).stdout
        if img:
            from io import BytesIO
            out.append((k, t, Image.open(BytesIO(img)).convert("RGB")))
        t += step
    return out


def make_sheets(ks, cols=6, rows=4, size=220):
    SHEETS.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(6) as ex:
        tiles = [t for lst in ex.map(tiles_for, ks) for t in lst]
    font = ImageFont.truetype(str(FONT), 22)
    per = cols * rows
    names = []
    for n in range(0, len(tiles), per):
        sheet = Image.new("RGB", (cols * size, rows * (size + 4)), "white")
        dr = ImageDraw.Draw(sheet)
        for i, (k, t, im) in enumerate(tiles[n:n + per]):
            x, y = (i % cols) * size, (i // cols) * (size + 4)
            sheet.paste(im, (x + (size - im.width) // 2, y + (size - im.height) // 2))
            label = f"{k} @{t:.0f}s"
            dr.rectangle([x, y, x + 9 * len(label) + 8, y + 26], fill="black")
            dr.text((x + 4, y), label, fill="yellow", font=font)
        name = SHEETS / f"sheet_{n // per:03d}.jpg"
        sheet.save(name, quality=80)
        names.append(name)
    return names


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    ks = [int(a) for a in sys.argv[2:]] or sorted(broll.BY_K)
    if sys.argv[1] == "motion":
        with ThreadPoolExecutor(6) as ex:
            res = dict(ex.map(motion, ks))
        MOTION.write_text(json.dumps(res, indent=0))
        print(f"Rörelse för {len(res)} filmer -> {MOTION}")
    elif sys.argv[1] == "sheets":
        for n in make_sheets(ks):
            print(n)


if __name__ == "__main__":
    main()
