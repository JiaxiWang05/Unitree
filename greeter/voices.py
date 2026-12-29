"""Compare voices by ear: the same lines in several OpenRouter voices, on one page, names hidden.

    python -m greeter.voices                 the default list, about $0.05
    python -m greeter.voices --only voxtral  only voices whose name contains this

Writes ``voices/index.html`` with a player for every line. Listen, choose a letter, then press "show names". Put the
winner in ~/.config/g1-greeter/greeter.env as GREETER_OPENROUTER_TTS and GREETER_OPENROUTER_VOICE, and make
the ready-made lines again with ``python -m greeter.clips --render-openrouter``.
"""

from __future__ import annotations

import argparse
import html
import os
import random
import string
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List, Tuple

from greeter.backends import openrouter as orb
from greeter.backends.spend import speech_cost
from greeter.voice import strip_cues

VOICES: List[Tuple[str, str]] = [
    ("mistralai/voxtral-mini-tts-3-1", "voice_590"),    # Harriet
    ("mistralai/voxtral-mini-tts-3-1", "voice_1787"),   # Mary
    ("mistralai/voxtral-mini-tts-3-1", "voice_1786"),   # Sky
    ("mistralai/voxtral-mini-tts-3-1", "voice_591"),    # Fred
    ("mistralai/voxtral-mini-tts-3-1", "voice_3149"),   # Hugo
    ("google/gemini-3.8-flash-tts", "Sulafat"),         # "warm"
    ("microsoft/mai-voice-2.1-flash", "en-GB-Emily:MAI-Voice-2.1-Flash"),
    ("hexgrad/kokoro-82m", "bf_emma"),                  # the voice used until December 2026
]
LINES = [
    "{excited} Hey, love the red scarf! {happy} Come over and say hi!",
    "{curious} Oh, you build drones? What was the hardest part?",
    "{amused} Forty-two times seven? {confident} Two hundred and ninety-four. {playful} Try me again.",
    "{apologetic} Hmm, I honestly don't know that one. The team on the stand will.",
    "{happy} Lovely meeting you both. Enjoy the rest of the day!",
]


def make(client, model: str, voice: str, out: Path, letter: str) -> dict:
    r = {"letter": letter, "model": model, "voice": voice, "files": [], "first": [], "error": ""}
    for i, line in enumerate(LINES):
        t0, first, pcm, rate = time.monotonic(), None, b"", 24000
        try:
            for piece, rate in client.speech_stream(model, line, voice):
                if first is None:
                    first = time.monotonic() - t0
                pcm += piece
        except Exception as exc:  # shown on the page: one bad voice must not stop the others
            r["error"] = str(exc)[:200]
            break
        path = out / ("%s%d.wav" % (letter, i + 1))
        path.write_bytes(orb.wav_bytes(pcm, rate))
        r["files"].append(path.name)
        r["first"].append(first or 0.0)
    return r


def page(results: List[dict]) -> str:
    head = "".join("<th>%s</th>" % html.escape(strip_cues(line)) for line in LINES)
    rows = ""
    for r in results:
        cells = "".join('<td><audio controls preload="none" src="%s"></audio></td>' % f for f in r["files"])
        cells += "<td>%s</td>" % html.escape(r["error"]) if r["error"] else ""
        speed = " · first sound %.1f s" % sorted(r["first"])[len(r["first"]) // 2] if r["first"] else ""
        rows += "<tr><th>%s<small hidden>%s<br>%s%s</small></th>%s</tr>" % (
            r["letter"], html.escape(r["model"]), html.escape(r["voice"]), speed, cells)
    return """<!doctype html><meta charset="utf-8"><title>Voices</title>
<style>body{font:16px/1.4 system-ui;margin:2rem;color:#1c2126;background:#f7f8f9}table{border-collapse:collapse}
th,td{padding:.6rem;text-align:left;vertical-align:top;border-bottom:1px solid #d5dade}thead th{font-weight:500;max-width:15rem}
tbody th{font-size:1.4rem}small{display:block;font:13px system-ui}small[hidden]{display:none}audio{width:15rem}button{font:inherit;padding:.4rem .9rem}</style>
<h1>Which one sounds like a person you would talk to?</h1>
<p>Listen before you look. <button onclick="document.querySelectorAll('small').forEach(e=>e.hidden=!e.hidden)">show names</button></p>
<table><thead><tr><th></th>%s</tr></thead><tbody>%s</tbody></table>""" % (head, rows)


def main(argv=None) -> None:
    from greeter.envfile import load_env_file

    load_env_file()
    p = argparse.ArgumentParser(prog="python -m greeter.voices", description="the same lines in several voices, names hidden")
    p.add_argument("--only", default="", help="only voices whose model or name contains this")
    p.add_argument("--out", type=Path, default=Path("voices"))
    args = p.parse_args(argv)
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is not set (scripts/set-api-key.sh unitree@<robot> OPENROUTER_API_KEY)")
    voices = [v for v in VOICES if args.only.lower() in " ".join(v).lower()]
    if not voices:
        raise SystemExit("no voice matches %r" % args.only)
    random.shuffle(voices)
    args.out.mkdir(parents=True, exist_ok=True)
    client = orb.OpenRouterClient(key, timeout=60.0)
    with ThreadPoolExecutor(len(voices)) as pool:
        results = list(pool.map(lambda x: make(client, x[1][0], x[1][1], args.out, x[0]), zip(string.ascii_uppercase, voices)))
    (args.out / "index.html").write_text(page(results), encoding="utf-8")
    cost = sum(speech_cost(r["model"], sum(map(len, LINES[: len(r["files"])]))) for r in results)
    print("%d of %d voices made, about $%.2f. Open %s" % (sum(not r["error"] for r in results), len(results), cost, args.out / "index.html"))


if __name__ == "__main__":
    main()
