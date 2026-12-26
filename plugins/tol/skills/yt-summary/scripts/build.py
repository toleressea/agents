"""Turn a one-page summary source into the finished page, then check that it fits.

python -I build.py <source.html> <transcript.txt> <slug> [--out DIR]

Replaces [[m:ss]] and [[h:mm:ss]] with links into the video, writes <slug>.html,
measures it at several screen sizes in headless Chrome and saves two screenshots
per page of the deck.
Exits 1 when the source is incomplete or a size has a layout problem.
"""

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SIZES = [
    (1264, 625),
    (1280, 720),
    (1280, 800),
    (1440, 900),
    (1904, 985),
    (1920, 1080),
    (2560, 1440),
    (390, 844),
]
SHOTS = [(1280, 720), (1920, 1080)]
FIT_JS = Path(__file__).resolve().parent.parent / "assets" / "fit.js"


def video(transcript):
    """Return (video id, duration in seconds) from a yt-transcript file header."""
    head = transcript.splitlines()[1]
    vid = re.search(r"[?&]v=([\w-]{11})", head)
    length = re.search(r"\| (\d+)m(\d\d)s \|", head)
    if not vid or not length:
        raise ValueError("the transcript has no yt-transcript header on line 2")
    return vid[1], int(length[1]) * 60 + int(length[2])


def link_times(source, vid, duration):
    """Replace every [[h:mm:ss]] or [[m:ss]] with a link to that second."""

    def link(m):
        s = int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3])
        if s > duration:
            raise ValueError(f"{m[0]} is after the end of the video ({duration}s)")
        url = f"https://www.youtube.com/watch?v={vid}&amp;t={s}s"
        return f'<a class="t" href="{url}">{m[0][2:-2]}</a>'

    page = re.sub(r"\[\[(?:(\d+):)?(\d+):([0-5]\d)\]\]", link, source)
    left = re.findall(r"\[\[.{0,20}|__[A-Z][A-Z_]*__", page)
    if left:
        raise ValueError(f"not filled in: {', '.join(sorted(set(left)))}")
    remote = re.findall(
        r"""(?:\bsrc=|<link[^>]+href=|url\(|@import\s)\s*["']?(?:https?:)?//[^"')\s]+""",
        page,
    )
    if remote:
        raise ValueError(f"loads from the network: {remote[0]}")
    return page


def find_chrome():
    """Return a Chrome or Chromium path, or None."""
    fixed = [
        os.path.join(os.environ.get(v, ""), "Google/Chrome/Application/chrome.exe")
        for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
    ] + ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    names = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")
    found = [p for p in fixed if os.path.isfile(p)]
    return next(iter(found + [p for p in map(shutil.which, names) if p]), None)


def run_chrome(chrome, tmp, name, *args):
    """Run one headless Chrome with its own profile and return its stdout."""
    return subprocess.run(
        [
            chrome,
            "--headless=new",
            "--hide-scrollbars",
            "--no-first-run",
            "--allow-file-access-from-files",
            f"--user-data-dir={Path(tmp) / name}",
            *args,
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    ).stdout


def measure(chrome, page, tmp, sizes=SIZES):
    """Load the page in one iframe per size and return {size: result}."""
    # iframes give exact sizes: a headless window is smaller than --window-size says
    probe = Path(tmp) / "probe.html"
    probe.write_text(
        page + f"<script>{FIT_JS.read_text(encoding='utf-8')}</script>",
        encoding="utf-8",
    )
    frames = "".join(
        f'<iframe src="probe.html" style="border:0;width:{w}px;height:{h}px"></iframe>'
        for w, h in sizes
    )
    harness = Path(tmp) / "harness.html"
    harness.write_text(
        '<!DOCTYPE html><meta charset="utf-8"><pre id="out"></pre><script>const all=[];'
        "addEventListener('message',e=>{if(e.data.fit){all.push(e.data);"
        "document.getElementById('out').textContent=JSON.stringify(all)}})</script>"
        + frames,
        encoding="utf-8",
    )
    dom = run_chrome(
        chrome,
        tmp,
        "measure",
        "--virtual-time-budget=10000",
        "--dump-dom",
        harness.as_uri(),
    )
    out = re.search(r'<pre id="out">(.*?)</pre>', dom, re.DOTALL)
    results = json.loads(html.unescape(out[1])) if out and out[1] else []
    return {r["fit"]: r for r in results}


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("transcript", type=Path)
    ap.add_argument("slug")
    ap.add_argument("--out", type=Path, default=Path.home() / ".agents" / "reports")
    a = ap.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", a.slug):
        sys.exit("the slug may hold only a-z, 0-9 and -")

    try:
        vid, duration = video(a.transcript.read_text(encoding="utf-8"))
        page = link_times(a.source.read_text(encoding="utf-8"), vid, duration)
    except ValueError as e:
        sys.exit(f"FAIL {e}")
    target = a.out / f"{a.slug}.html"
    if target.exists() and vid not in target.read_text(encoding="utf-8"):
        sys.exit(f"FAIL {target} is a page about something else, choose another slug")
    a.out.mkdir(parents=True, exist_ok=True)
    target.write_text(page, encoding="utf-8")
    print(target.resolve().as_uri())

    chrome = find_chrome()
    if not chrome:
        sys.exit("FAIL Chrome not found: the page is written but not checked")
    decks = len(re.findall(r'<\w+[^>]*\bclass="(?:[^"]* )?page[ "]', page))
    hashes = [f"p{n + 1}" for n in range(decks)] if decks > 1 else [""]
    shots = {
        a.source.resolve().with_name(f"{a.slug}{'-' + p if p else ''}-{w}x{h}.png"): (
            w,
            h,
            target.resolve().as_uri() + ("#" + p if p else ""),
        )
        for p in hashes
        for w, h in SHOTS
    }
    for shot in shots:
        shot.unlink(missing_ok=True)
    with (
        tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp,
        ThreadPoolExecutor(max_workers=4) as pool,
    ):
        for shot, (w, h, url) in shots.items():
            pool.submit(
                run_chrome,
                chrome,
                tmp,
                shot.stem,
                f"--window-size={w},{h}",
                f"--screenshot={shot}",
                url,
            )
        results = measure(chrome, page, tmp)

    failed = False
    for w, h in SIZES:
        r = results.get(f"{w}x{h}")
        if r is None:
            print(f"FAIL {w}x{h}: no result from Chrome")
        else:
            print(
                f"{'FAIL' if r['problems'] else 'ok  '} {w}x{h}, empty band {r['band']}%"
            )
            for p in r["problems"][:8]:
                print(f"     {p}")
            if len(r["problems"]) > 8:
                print(f"     and {len(r['problems']) - 8} more")
        failed |= r is None or bool(r["problems"])
    for shot in shots:
        print(shot if shot.exists() else f"FAIL no screenshot {shot.name}")
        failed |= not shot.exists()
    sys.exit(int(failed))


if __name__ == "__main__":
    main()
