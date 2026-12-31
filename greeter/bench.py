"""Compare OpenRouter models on the robot's own recordings: how fast is the first sound, and how good is the answer?

    python -m greeter.bench recordings/2026-12-09 --turns 5
    python -m greeter.bench question.wav --models qwen/qwen3.8-omni-flash,google/gemini-3.5-flash-lite

    python -m greeter.bench recordings/2026-12-09 --turns 0 --group --models qwen/qwen3.8-omni-flash

The last one asks as if several people were there: which turns would the robot leave alone ("not for me")?

Cuts visitors' turns out of mic.wav, sends each to every model (this costs a little credit) and prints the time from the
end of the turn to the first sound. The answers are printed so that a person can judge them.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import statistics
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from greeter.backends import openrouter as orb
from greeter.backends.scripted import _EnergyEars

MODELS = "qwen/qwen3.8-omni-flash,google/gemini-3.5-flash-lite,google/gemini-3.8-flash"
CHUNK = 3200  # 0.1 s


def turns_of(pcm: bytes, speech_dbfs: float = -38.0) -> List[bytes]:
    """The stretches of speech in a recording, with 0.5 s before each."""
    ears, turns, start = _EnergyEars(speech_dbfs=speech_dbfs), [], None
    for i in range(0, len(pcm) - CHUNK + 1, CHUNK):
        heard = ears.feed(pcm[i : i + CHUNK])
        if start is None and ears.speech_s > 0:
            start = max(0, i - 5 * CHUNK)
        if heard == "end":
            turns.append(pcm[start : i + CHUNK])
        if ears.speech_s == 0:
            start = None
    return turns


def collect(path: Path, limit: int, speech_dbfs: float) -> List[Tuple[str, bytes, Optional[bytes]]]:
    files = [path] if path.is_file() else sorted(path.glob("*/mic.wav"))
    out = []
    for f in files:
        try:
            pcm, rate = orb.read_wav(f.read_bytes())
        except (ValueError, EOFError):
            continue
        frames = sorted(f.parent.glob("frame-*.jpg")) if path.is_dir() else []
        jpeg = frames[0].read_bytes() if frames else None
        for n, turn in enumerate(turns_of(orb.to_16k(pcm, rate), speech_dbfs)):
            out.append(("%s #%d" % (f.parent.name if path.is_dir() else f.name, n + 1), turn, jpeg))
    step = max(1, len(out) // limit) if limit else 1
    return out[::step][:limit] if limit else out  # spread over the day, not all from one visitor


class Mute:
    """Only the words of an answer are wanted: no speech is made or paid for."""

    def __init__(self, client) -> None:
        self.stream_chat = client.stream_chat

    def speech_stream(self, model: str, text: str, voice: str):
        yield b"\x00\x00" * 8000, 16000


async def ask(model: str, turn: bytes, jpeg: Optional[bytes], client=None, prompt: Optional[str] = None, group: bool = False,
              before: Sequence[dict] = (), mute: bool = False) -> dict:
    """``before``: the messages of the talk so far."""
    from greeter.dialogue.prompts import system_prompt

    voice = {"client": Mute(client), "tts_model": "mute"} if mute else {"client": client}
    backend = orb.OpenRouterBackend(model=model, system_prompt=prompt or system_prompt(), **voice)
    backend.history += before
    r = {"heard": "", "reply": "", "first": None, "cost": 0.0, "error": None, "aside": False, "join": ""}
    backend.set_others(group)
    backend.set_join(group)
    await backend.open(jpeg, "")
    t0 = orb.time.monotonic()
    backend._start_reply(backend._message(None, turn, jpeg))
    async for e in backend.events():
        if e.kind == "user_text":
            r["heard"] = e.data
        elif e.kind == "aside":
            r["heard"], r["aside"] = e.data, True
        elif e.kind == "join":
            r["heard"], r["join"] = e.data, "now"
        elif e.kind == "bot_text":
            r["reply"] += e.data
        elif e.kind == "audio" and r["first"] is None:
            r["first"] = orb.time.monotonic() - t0
        elif e.kind == "usage":
            r["cost"] += e.data["cost_usd"]
        elif e.kind in ("error", "provider_down"):
            r["error"] = e.data
        if e.kind in ("turn_complete", "error", "provider_down"):
            break
    if backend._offer is not None:   # made right after the turn: it would say this if nobody answers
        r["join"], r["reply"] = "if nobody answers", " ".join(line.words for line in backend._offer)
    await backend.close()
    return r


async def run(models: List[str], turns, client=None, prompt: Optional[str] = None, group: bool = False) -> dict:
    """With ``prompt``, every model answers twice: with today's prompt and with the new one."""
    plans = {m: (m, None) for m in models}
    if prompt:
        plans.update({m + " (new prompt)": (m, prompt) for m in models})
    models = sorted(plans)
    results = {m: [] for m in models}
    for name, turn, jpeg in turns:
        print("\n%s (%.1f s of speech)" % (name, len(turn) / 32000.0))
        for m in models:  # one at a time, so they do not slow each other down
            r = await ask(plans[m][0], turn, jpeg, client, plans[m][1], group)
            results[m].append(r)
            first = "%.1f s" % r["first"] if r["first"] is not None else "no sound"
            print("  %-34s %-9s heard: %s\n  %44s says:  %s" % (m, first, r["heard"] or "-", "", r["error"] or ("(overheard, helps %s) %s" % (r["join"], r["reply"].strip()) if r["join"] else
                                                                   "(not for me: stays quiet)" if r["aside"] else r["reply"].strip() or "-")))
    print("\nTime to the first sound, after the end of the turn")
    for m in models:
        t = [r["first"] for r in results[m] if r["first"] is not None]
        if t:
            print("  %-34s median %.1f s, slowest %.1f s, %d of %d answered, $%.4f"
                  % (m, statistics.median(t), max(t), len(t), len(results[m]), sum(r["cost"] for r in results[m])))
        else:
            print("  %-34s no answers" % m)
        if group:
            print("  %-34s left alone as not for the robot: %d of %d; helped uninvited: %d" % (
                "", sum(r["aside"] and not r["join"] for r in results[m]), len(results[m]), sum(bool(r["join"]) for r in results[m])))
    return results


def main(argv=None) -> None:
    from greeter.envfile import load_env_file

    load_env_file()
    p = argparse.ArgumentParser(prog="python -m greeter.bench", description="compare models on recorded visitor turns")
    p.add_argument("path", type=Path, help="a day folder of recordings, or one WAV file")
    p.add_argument("--models", default=MODELS)
    p.add_argument("--turns", type=int, default=5, help="how many visitor turns (0 = all)")
    p.add_argument("--prompt", type=Path, help="a text file with a changed system prompt, compared with today's on the same turns")
    p.add_argument("--group", action="store_true", help="as if several people were there: the model may decide a turn was not for it")
    args = p.parse_args(argv)
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit("OPENROUTER_API_KEY is not set (scripts/set-api-key.sh unitree@<robot> OPENROUTER_API_KEY)")
    turns = collect(args.path, args.turns, float(os.environ.get("GREETER_OPENROUTER_SPEECH_DBFS", "-38")))
    if not turns:
        raise SystemExit("no speech found in %s" % args.path)
    asyncio.run(run([m.strip() for m in args.models.split(",") if m.strip()], turns, group=args.group,
                    prompt=args.prompt.read_text(encoding="utf-8") if args.prompt else None))


if __name__ == "__main__":
    main()
