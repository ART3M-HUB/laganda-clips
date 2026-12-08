"""Hämtar utvalda B-roll-klipp från Drive (länkdelad mapp) som lätta kopior.

Användning:
    python clips/broll.py <id-eller-k> [<id-eller-k> ...]

k = löpnumret i config/broll_tags.json. Varje klipp hämtas direkt från Google
med ffmpeg i full längd, får kortsidan 1080 px, 30 fps och inget ljud, och sparas
som work/broll_cache/v2/<k>.mp4. Redan hämtade hoppas över.

HDR-filmer (iPhone, HLG) tonemappas till vanlig SDR – annars blir de bleka och
för ljusa. Scenerna (vilka sekunder som visar vad) finns i config/broll_scenes.json.
"""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "work" / "broll_cache" / "v2"
TAGS = json.loads((ROOT / "config" / "broll_tags.json").read_text())
BY_K = {e["k"]: e for cat in TAGS["categories"].values() for e in cat}


def path_for(k: int) -> Path:
    return CACHE / f"{k:03d}.mp4"


SCALE = "scale='if(lt(iw,ih),1080,-2)':'if(lt(iw,ih),-2,1080)'"
TONEMAP = (
    "zscale=tin=arib-std-b67:min=bt2020nc:pin=bt2020:rin=tv:t=linear:npl=203,"
    "format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0:peak=4,"
    "zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)


def url_for(k: int) -> str:
    return f"https://drive.usercontent.google.com/download?id={BY_K[k]['id']}&export=download&confirm=t"


def http_opts() -> list:
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    return (["-http_proxy", proxy] if proxy else []) + ["-user_agent", "Mozilla/5.0"]


def transfer(src) -> str:
    """Färgkurvan, t.ex. bt709 (vanlig) eller arib-std-b67 (HLG/HDR)."""
    cmd = ["ffprobe", "-v", "error"] + (http_opts() if str(src).startswith("http") else [])
    cmd += ["-select_streams", "v:0", "-show_entries", "stream=color_transfer", "-of", "default=nw=1:nk=1", str(src)]
    return subprocess.run(cmd, capture_output=True, text=True).stdout.strip()


def video_filter(src) -> str:
    hdr = transfer(src) in ("arib-std-b67", "smpte2084")
    return ",".join(([TONEMAP] if hdr else []) + [SCALE, "fps=30", "format=yuv420p"])


def fetch(k: int) -> Path:
    dest = path_for(k)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    e = BY_K[k]
    url = url_for(k)
    cmd = ["ffmpeg", "-y", "-v", "error"] + http_opts() + [
        "-i", url, "-an", "-vf", video_filter(url),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(dest) + ".part.mp4",
    ]
    CACHE.mkdir(parents=True, exist_ok=True)
    subprocess.run(cmd, check=True)
    Path(str(dest) + ".part.mp4").rename(dest)
    print(f"  B-roll {k}: {e['name']}", flush=True)
    return dest


def fetch_many(ks, workers: int = 6):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fetch, ks))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    fetch_many([int(a) for a in sys.argv[1:]])
