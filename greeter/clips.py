"""Pre-recorded lines in the robot's voice: instant fallbacks when a model is slow or offline.

Rendered once with OpenAI text-to-speech (``python -m greeter.clips --render``;
``install.sh`` does it when a key is present) into ``models/clips/*.wav``
(16 kHz mono). Missing clips are simply skipped: the robot then speaks live.

Without a key, ``--render-offline`` makes stand-ins with the machine's own speech program
(``espeak-ng`` on the Jetson, ``say`` on a Mac), so ``--scripted`` and the speaker test can
talk. They are marked, and the next ``--render`` with a key replaces them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import wave
from pathlib import Path
from typing import Dict, Optional, Tuple

log = logging.getLogger(__name__)

DEFAULT_DIR = Path(__file__).resolve().parent.parent / "models" / "clips"
VOICE_MARK = "VOICE"  # file in the clips folder: the OpenRouter speech model and voice they were made with
OFFLINE_MARK = "OFFLINE"  # file in the clips folder: these were made without OpenAI

LINES: Dict[str, str] = {
    "hey_green": "Hey, you in the green! Come and say hi!",
    "hey_there": "Hey there! Come and say hi!",
    "hello": "Hello! Lovely to meet you.",
    "just_talk": "When my light is green, just talk to me. Ask me anything!",
    "thinking": "Hmm, let me think.",
    "step_closer": "Come and stand on the green spot in front of me.",
    "say_again": "Sorry, it's a bit noisy in here. Could you say that again?",
    "one_moment": "Ooh, good question, give me a second.",
    "cant_move": "I can't move my arms today, but I'm very happy to chat.",
    "brain_offline": "Oops, my cloud brain has dropped out. Please ask one of the team!",
    "ask_team": "The researchers on the stand can tell you much more about that.",
    "busy": "Lots of people here! Step onto the green spot if you'd like a chat.",
    "what_am_i": "I'm a Unitree G1 humanoid robot, here to chat about robotics research.",
    "recorded": "Our chats are recorded on the robot to help the team improve me.",
    "battery": "My battery needs a swap in two minutes. Back soon!",
    "thanks": "Thank you!",
    "ask_me": "Hello! Ask me about today, the course, or me.",
    "goodbye": "Thanks for stopping by, and enjoy the open day!",
    "welcome_back": "Welcome back!",
}


# First sentences of answers to what visitors ask most (the robot itself, getting in, a normal week, jobs), made beforehand in the chat voice.
# The model is told about them and may start with one: it plays at once, and the rest is made meanwhile. All from facts.md.
READY: Dict[str, str] = {
    "say_hello": "Hello!",
    "say_hi": "Hi there!",
    "say_g1": "I'm a Unitree G1, a humanoid robot.",
    "say_name": "You can call me G1.",
    "say_well": "All good here, thanks.",
    "say_height": "I'm about one metre thirty tall.",
    "say_weight": "I weigh about thirty-five kilograms.",
    "say_battery": "About two hours on one battery.",
    "say_age": "My model came out in May 2024.",
    "say_arms": "I can't move my arms today.",
    "say_see": "I see through the camera on my chest.",
    "say_faces": "No, I don't recognise faces.",
    "say_hear": "Yes, I can hear you.",
    "say_language": "I only speak English today.",
    "say_unknown": "That one I don't know.",
    "say_welcome": "You're very welcome!",
    "say_overheard": "Sorry, I overheard.",
    # The course (facts.md: change both together, tests/test_day.py compares them).
    "say_offer": "The usual offer is A star, A, A, with an A in maths.",
    "say_maths": "Yes, you do need A level maths.",
    "say_test": "No, there's no admissions test for computer science here.",
    "say_coding": "No, you don't need to have coded before.",
    "say_week": "In first year it's about twenty hours of classes a week.",
    "say_jobs": "More than nine in ten are in work or further study.",
    "say_placement": "Yes, you can apply for a paid placement year.",
}

# How each line should sound in the OpenRouter chat voice (cues as in greeter.voice).
CUES: Dict[str, str] = {
    "hey_green": "excited", "hey_there": "happy", "hello": "happy", "just_talk": "playful", "thinking": "reflective",
    "say_again": "apologetic", "one_moment": "curious", "cant_move": "playful", "brain_offline": "apologetic",
    "ask_me": "happy", "say_hello": "happy", "say_hi": "happy", "say_g1": "proud", "say_well": "happy", "say_arms": "playful",
    "say_unknown": "apologetic", "say_overheard": "apologetic", "say_welcome": "happy", "say_coding": "happy", "say_placement": "happy",
    "busy": "happy", "what_am_i": "proud", "goodbye": "happy", "welcome_back": "excited", "thanks": "happy",
}


def load_ready(voice: str, model: str, directory: Path = DEFAULT_DIR) -> Dict[str, Tuple[str, bytes]]:
    """name -> (sentence, sound) of READY; {} if they were made in another voice than the chat's."""
    try:
        made_with = (Path(directory) / VOICE_MARK).read_text().split()
    except OSError:
        return {}
    if made_with[:2] != [model, voice]:
        return {}
    return {name: (READY[name], pcm) for name, pcm in load(directory, READY).items()}


def load(directory: Path = DEFAULT_DIR, lines: Optional[Dict[str, str]] = None) -> Dict[str, bytes]:
    """name -> 16 kHz mono s16le PCM, for every clip that exists."""
    clips = {}
    for name in LINES if lines is None else lines:
        path = Path(directory) / (name + ".wav")
        if not path.is_file():
            continue
        try:  # a clip cut short (e.g. the robot lost power while making it) must not stop everything
            with wave.open(str(path), "rb") as w:
                if w.getframerate() != 16000 or w.getnchannels() != 1 or w.getsampwidth() != 2:
                    log.warning("skipping %s: not 16 kHz mono 16-bit", path)
                    continue
                pcm = w.readframes(w.getnframes())
        except (EOFError, wave.Error, OSError) as exc:
            log.warning("skipping %s: unreadable (%s); delete it and it will be made again", path, exc)
            continue
        if pcm:
            clips[name] = pcm
    return clips


def render(directory: Path, api_key: str, voice: str = "marin", model: str = "gpt-4o-mini-tts", force: bool = False) -> int:
    """Render every line with OpenAI TTS (24 kHz PCM) and save 16 kHz WAVs. Returns how many were made."""
    from greeter.audio import StreamResampler

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stand_ins = (directory / OFFLINE_MARK).exists()  # replace the offline stand-ins
    made = 0
    for name, text in LINES.items():
        path = directory / (name + ".wav")
        if path.exists() and not (force or stand_ins):
            continue
        body = json.dumps({
            "model": model, "voice": voice, "input": text, "response_format": "pcm",
            "instructions": "Warm, quick, friendly British robot greeter at a busy university open day.",
        }).encode()
        req = urllib.request.Request(
            "https://api.openai.com/v1/audio/speech",
            data=body,
            headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            pcm24 = resp.read()
        pcm16 = StreamResampler(24000, 16000).process(pcm24)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(pcm16)
        made += 1
    if stand_ins:
        (directory / OFFLINE_MARK).unlink()
    return made


def render_openrouter(directory: Path, api_key: str, voice: str, model: str, force: bool = False, client=None) -> int:
    """Render the lines with the same speech model and voice as the OpenRouter chat, so the instant
    lines and the live replies sound like one robot. Returns how many were made."""
    from greeter.backends.openrouter import OpenRouterClient, to_16k

    client = client or OpenRouterClient(api_key, timeout=60.0)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    mark = directory / VOICE_MARK
    lines = {name: ("{%s} " % CUES[name] if name in CUES else "") + text for name, text in {**LINES, **READY}.items()}
    # the mark also covers the wording, so a changed line is made again without --force
    made_with = "%s %s %s" % (model, voice, hashlib.sha1(json.dumps(lines, sort_keys=True).encode()).hexdigest()[:8])
    same = mark.exists() and mark.read_text().strip() == made_with
    made = 0
    for name in lines:
        path = directory / (name + ".wav")
        if path.exists() and same and not force:
            continue
        pcm, rate = client.speech(model, lines[name], voice)
        with tempfile.NamedTemporaryFile(dir=str(directory), suffix=".part", delete=False) as tmp:
            part = Path(tmp.name)
        with wave.open(str(part), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(to_16k(pcm, rate))
        part.replace(path)  # a failure half-way keeps the old clip
        made += 1
    mark.write_text(made_with + "\n")  # only once every line is in this voice
    if (directory / OFFLINE_MARK).exists():
        (directory / OFFLINE_MARK).unlink()
    return made


def offline_command(text: str, out: Path):
    """The command that speaks ``text`` into the WAV file ``out``, or None if this machine has none."""
    if shutil.which("espeak-ng"):
        return ["espeak-ng", "-v", "en-gb", "-s", "155", "-w", str(out), text]
    if sys.platform == "darwin" and shutil.which("say"):
        return ["say", "-o", str(out), "--data-format=LEI16@16000", text]
    return None


def to_clip(src: Path, dest: Path) -> None:
    """Any 16-bit PCM WAV -> the clip format (16 kHz mono)."""
    import numpy as np

    from greeter.audio import StreamResampler

    with wave.open(str(src), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("%s is not 16-bit PCM" % src)
        rate, channels = w.getframerate(), w.getnchannels()
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    if channels > 1:
        samples = samples[: len(samples) // channels * channels].reshape(-1, channels).mean(axis=1).astype("<i2")
    pcm = samples.tobytes()
    if rate != 16000:
        try:  # fast C resampler: seconds for all 16 lines (Python 3.8-3.12)
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                import audioop
            pcm, _ = audioop.ratecv(pcm, 2, 1, rate, 16000, None)
        except ImportError:  # Python 3.13+: the numpy filter (slow on the Jetson: minutes per line)
            pcm = StreamResampler(rate, 16000).process(pcm)
    with wave.open(str(dest), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(pcm)


def render_offline(directory: Path, force: bool = False) -> int:
    """Make the missing clips with the machine's own speech program. Returns how many were made;
    raises RuntimeError if there is no such program."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    made = 0
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in LINES.items():
            path = directory / (name + ".wav")
            if path.exists() and not force:
                continue
            raw = Path(tmp) / (name + ".wav")
            cmd = offline_command(text, raw)
            if cmd is None:
                raise RuntimeError("no offline speech program found (espeak-ng, or say on a Mac)")
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            to_clip(raw, path)
            made += 1
    if made:
        (directory / OFFLINE_MARK).write_text("made without OpenAI; `python -m greeter.clips --render` with a key replaces them\n")
    return made


def main(argv=None) -> None:
    from greeter.envfile import load_env_file

    load_env_file()
    p = argparse.ArgumentParser(prog="python -m greeter.clips")
    p.add_argument("--render", action="store_true", help="render missing clips with OpenAI TTS")
    p.add_argument("--render-offline", action="store_true", help="render missing clips without a key (espeak-ng, or say on a Mac)")
    p.add_argument("--render-openrouter", action="store_true", help="render all clips in the OpenRouter chat voice (OPENROUTER_API_KEY)")
    p.add_argument("--force", action="store_true", help="re-render all clips")
    p.add_argument("--dir", default=str(DEFAULT_DIR))
    p.add_argument("--voice", default=os.environ.get("GREETER_OPENAI_VOICE", "marin"))
    args = p.parse_args(argv)
    if args.render:
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            sys.exit("OPENAI_API_KEY is not set")
        made = render(Path(args.dir), key, voice=args.voice, force=args.force)
        print("rendered %d clips into %s" % (made, args.dir))
    if args.render_openrouter:
        from greeter.backends.openrouter import DEFAULT_TTS, DEFAULT_VOICE

        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            sys.exit("OPENROUTER_API_KEY is not set")
        try:
            made = render_openrouter(Path(args.dir), key, os.environ.get("GREETER_OPENROUTER_VOICE", DEFAULT_VOICE),
                                     os.environ.get("GREETER_OPENROUTER_TTS", DEFAULT_TTS), force=args.force)
        except (RuntimeError, OSError, ValueError) as exc:
            sys.exit("clips not rendered: %s" % exc)
        print("rendered %d clips in the chat voice into %s" % (made, args.dir))
    if args.render_offline:
        try:
            made = render_offline(Path(args.dir), force=args.force)
        except (RuntimeError, OSError, subprocess.CalledProcessError, ValueError) as exc:
            sys.exit("offline clips not rendered: %s" % exc)
        print("rendered %d offline clips into %s" % (made, args.dir))
    have = load(Path(args.dir))
    print("%d/%d clips present" % (len(have), len(LINES)))


if __name__ == "__main__":
    main()
