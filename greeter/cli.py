"""Proactive greeter for the Unitree G1 EDU.

Default: everything in one process on the G1's Jetson (webcam, detector,
interaction ladder, OpenAI Realtime, mic, speaker, LED). The robot never moves.

  python -m greeter                       all on the Jetson, OpenAI Realtime (gpt-realtime-2.1)
  python -m greeter --backend gemini      Gemini Live (gemini-3.8-live) first instead
  python -m greeter --local               offline cascade (Silero, Whisper, Ollama VLM, Kokoro)
  python -m greeter --check               self-test: keys, internet, camera, YOLO, robot SDK, mic
  python -m greeter --mock [--scripted]   laptop webcam/mic/speaker stand in for the G1

Optional laptop split (not needed for normal use):
  python -m greeter --serve               robot side: hardware + detector behind ws://0.0.0.0:8765
  python -m greeter --robot ws://IP:8765  laptop side: dialogue only

Settings and API keys come from ~/.config/g1-greeter/greeter.env (see README).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys
import time
from pathlib import Path

from greeter import protocol
from greeter.dialogue.prompts import INVITE_MODES, system_prompt
from greeter.envfile import DEFAULT_ENV_FILE, load_env_file
from greeter.vision import GreenConfig, SceneConfig

REPO = Path(__file__).resolve().parent.parent
MOUNTS = ("chest", "head")
BACKENDS = ("openai", "gemini", "openrouter", "local", "scripted")
BOTSORT_REID = Path(__file__).resolve().parent / "robot" / "botsort_reid.yaml"


def on_jetson() -> bool:
    return os.path.exists("/etc/nv_tegra_release")


def env(name: str, default=None):
    return os.environ.get(name) or default


def default_yolo_model() -> str:
    for name in ("yolo26n-pose.engine", "yolo26n-pose.pt"):
        bundled = REPO / "models" / name
        if bundled.exists():
            return env("GREETER_YOLO_MODEL", str(bundled))
    return env("GREETER_YOLO_MODEL", "yolo26n-pose.pt")


def add_vision_args(p: argparse.ArgumentParser) -> None:
    g = p.add_argument_group("camera and scene")
    g.add_argument("--camera", default=env("GREETER_CAMERA", "auto"), help="auto, an index, /dev/v4l/by-id/... or a video file (looped)")
    g.add_argument("--width", type=int, default=640)
    g.add_argument("--height", type=int, default=480)
    g.add_argument("--no-lock-exposure", action="store_true", help="leave white balance/exposure on auto")
    g.add_argument("--yolo-model", default=default_yolo_model(), help="yolo26n-pose .pt or exported .engine")
    g.add_argument("--imgsz", type=int, default=int(env("GREETER_IMGSZ", 640)))
    g.add_argument("--device", default=env("GREETER_DEVICE"), help="Ultralytics device, e.g. 0 (CUDA) or cpu")
    g.add_argument("--tracker", default=env("GREETER_TRACKER", str(BOTSORT_REID)), help="Ultralytics tracker yaml (default: BoT-SORT with ReID)")
    g.add_argument("--min-green", type=float, default=float(env("GREETER_MIN_GREEN", 0.25)), help="green fraction of the torso")
    g.add_argument("--hue", type=float, nargs=2, default=(110.0, 170.0), metavar=("LO", "HI"), help="CIELAB hue window, degrees")
    g.add_argument("--min-chroma", type=float, default=20.0, help="CIELAB C* above which a pixel counts as coloured")
    g.add_argument("--mount", choices=MOUNTS, default=env("GREETER_MOUNT", "chest"),
                   help="where the webcam is now; each place keeps its own distance calibration, nothing else has to be set")
    g.add_argument("--dist-k", type=float, default=None,
                   help="shoulder px x metres (default: the one measured for this place, GREETER_DIST_K_CHEST or _HEAD, "
                        "else the other place's, else GREETER_DIST_K); "
                        "measure it with python -m greeter.robot.calibrate --stand-at 1 2 3")
    g.add_argument("--live-view", type=int, default=int(env("GREETER_LIVE_VIEW", 0) or 0), metavar="PORT",
                   help="watch both cameras, what it hears and decides, and why, in a browser: http://<robot, by cable>:PORT (0 = off)")
    g.add_argument("--cameras-only", action="store_true", help="only show both cameras in the browser: no talking, no AI, no key")
    g.add_argument("--demo-video", default=env("GREETER_DEMO_VIDEO"),
                   help="record what the robot sees, with boxes, distance and state, to this .mp4 (plus -robot.wav and -mic.wav)")
    g.add_argument("--depth", choices=("auto", "realsense", "synthetic", "off"), default=env("GREETER_DEPTH", "auto"),
                   help="talk spot from the head D435i depth (auto: on the robot when pyrealsense2 works; off in --mock)")
    g.add_argument("--depth-scenario", choices=("visit", "walkby", "bag", "empty"), default="visit",
                   help="--depth synthetic: what the fake D435i sees (visit is timed to scripts/make_test_clip.py)")
    g.add_argument("--depth-pitch", type=float, default=float(env("GREETER_DEPTH_PITCH", 47.6)), help="D435i pitch below horizontal (URDF 47.6); refined from the floor")
    g.add_argument("--depth-height", type=float, default=float(env("GREETER_DEPTH_HEIGHT", 1.258)), help="D435i height above the floor (m)")


def resolve_depth(args: argparse.Namespace) -> str:
    """auto -> realsense on the robot if pyrealsense2 imports, otherwise off (always off in --mock)."""
    if args.depth != "auto":
        return args.depth
    if getattr(args, "mock", False):
        return "off"
    try:
        import pyrealsense2  # noqa: F401
    except ImportError:
        return "off"
    return "realsense"


def open_depth_source(args: argparse.Namespace):
    """Start the depth source, or return None (talk spot then comes from the webcam estimate)."""
    from greeter.robot.depth_source import open_depth

    kind = resolve_depth(args)
    try:
        return open_depth(kind, args.depth_scenario, color=bool(getattr(args, "live_view", 0)))
    except Exception as exc:
        if args.depth == "auto":
            logging.getLogger("greeter").warning("head D435i depth unavailable (%s): talk spot from the webcam only", exc)
            return None
        raise


def distance_k(args: argparse.Namespace) -> float:
    """The distance calibration for the place the webcam is in. Not measured there yet: the other place's, as it is the same
    lens, then the general one from before there were two places."""
    if args.dist_k is not None:
        return args.dist_k
    other = dist_k_name("chest" if args.mount == "head" else "head")
    return float(env(dist_k_name(args.mount)) or env(other) or env("GREETER_DIST_K") or 160.0)


def dist_k_name(mount: str) -> str:
    return "GREETER_DIST_K_" + mount.upper()


def scene_config(args: argparse.Namespace) -> SceneConfig:
    return SceneConfig(
        green=GreenConfig(hue_lo=args.hue[0], hue_hi=args.hue[1], chroma_min=args.min_chroma, min_ratio=args.min_green),
        dist_k=distance_k(args),
        invite=args.invite,
        crowd_pauses=getattr(args, "crowd_pauses", False),
    )


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m greeter", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--env-file", default=str(DEFAULT_ENV_FILE), help="settings and API keys (KEY=value lines)")
    p.add_argument("--check", action="store_true", help="run the self-test and exit")
    p.add_argument("--check-sound", action="store_true", help="with --check: also play a short line on the speaker")
    p.add_argument("-v", "--verbose", action="store_true")

    b = p.add_argument_group("conversation backend")
    b.add_argument("--backend", choices=BACKENDS, default=env("GREETER_BACKEND", "openai"))
    b.add_argument("--local", dest="backend", action="store_const", const="local", help="same as --backend local")
    b.add_argument("--scripted", dest="backend", action="store_const", const="scripted", help="canned replies, for plumbing tests")
    b.add_argument("--openai-model", default=env("GREETER_OPENAI_MODEL", "gpt-realtime-2.1"))
    b.add_argument("--openai-fallback-model", default=env("GREETER_OPENAI_FALLBACK_MODEL", "gpt-realtime-2.1-mini"))
    b.add_argument("--openai-voice", default=env("GREETER_OPENAI_VOICE", "marin"), help="marin, cedar, alloy, coral, ...")
    b.add_argument("--vad-eagerness", choices=("auto", "low", "medium", "high"), default=env("GREETER_VAD_EAGERNESS", "auto"))
    b.add_argument("--gemini-model", default=env("GREETER_GEMINI_MODEL", "gemini-3.8-live"))
    b.add_argument("--gemini-voice", default=env("GREETER_GEMINI_VOICE", "Puck"))
    b.add_argument("--media-resolution", choices=("low", "medium", "high"), default=None, help="Gemini only")
    b.add_argument("--vlm", default=env("GREETER_VLM", "qwen3-vl:2b-instruct" if on_jetson() else "qwen3.5:4b"), help="Ollama model for --local")
    b.add_argument("--ollama-host", default=env("OLLAMA_HOST"))
    b.add_argument("--asr", choices=("whisper", "parakeet"), default="whisper")
    b.add_argument("--asr-model", default=env("GREETER_ASR_MODEL"), help="default base.en on the Jetson, small.en elsewhere")
    b.add_argument("--kokoro-voice", default="bf_emma")
    b.add_argument("--openrouter-model", default=env("GREETER_OPENROUTER_MODEL", "qwen/qwen3.8-omni-flash"), help="hears + sees, replies in text")
    b.add_argument("--openrouter-tts", default=env("GREETER_OPENROUTER_TTS", "mistralai/voxtral-mini-tts-3-1"), help="OpenRouter text-to-speech model")
    b.add_argument("--openrouter-voice", default=env("GREETER_OPENROUTER_VOICE", "voice_590"))

    d = p.add_argument_group("dialogue")
    d.add_argument("--invite", choices=INVITE_MODES, default=env("GREETER_INVITE", "anyone"),
                   help="anyone (default): invite whoever looks interested; green: only people wearing green; nobody: an "
                        "information point that answers whoever comes to it (fill in today's programme: python -m greeter.today)")
    d.add_argument("--point", dest="invite", action="store_const", const="nobody", help="information point: same as --invite nobody")
    d.add_argument("--point-dist", type=float, default=float(env("GREETER_POINT_DIST", 1.8)),
                   help="information point: someone facing the robot within this many metres is standing at it")
    d.add_argument("--roam", action="store_true", default=env("GREETER_ROAM") == "1",
                   help="a team member walks the robot with the Unitree remote: pause invitations while it walks; SELECT+UP/DOWN/LEFT on the remote = invite ahead / end / pause")
    d.add_argument("--crowd-pauses", action="store_true", default=env("GREETER_CROWD_PAUSES") == "1",
                   help="invite nobody while there is a crowd (the behaviour before January 2027)")
    d.add_argument("--no-second-try", action="store_true", default=env("GREETER_SECOND_TRY") == "0",
                   help="give up after one unanswered invitation")
    d.add_argument("--nudge-after", type=float, default=float(env("GREETER_NUDGE_AFTER", 7.0)),
                   help="seconds of quiet in a chat before one relaxed remark (0 = off)")
    d.add_argument("--coin", action="store_true", default=env("GREETER_COIN") == "1",
                   help="study: at every quiet moment draw speak or wait at random and log it (python -m greeter.coin)")
    d.add_argument("--filler-after", type=float, default=float(env("GREETER_FILLER_AFTER", 3.0)),
                   help='say "let me think" when a reply takes longer than this many seconds (0 = never)')
    d.add_argument("--max-visit", type=float, default=float(env("GREETER_MAX_VISIT", 240.0)), help="seconds")
    d.add_argument("--silence", type=float, default=float(env("GREETER_SILENCE", 15.0)), help="close after this much silence (0 = never)")
    d.add_argument("--no-transcripts", action="store_true", default=env("GREETER_TRANSCRIPTS") == "0", help="don't print what is said")

    rec = p.add_argument_group("recording (for tuning)")
    rec.add_argument("--record-dir", default=env("GREETER_RECORD_DIR", str(REPO / "recordings")))
    rec.add_argument("--record-video", action="store_true", default=env("GREETER_RECORD_VIDEO") == "1",
                     help="also save the webcam's pictures during visits (faces: only with approval, and tell people)")
    rec.add_argument("--no-record", action="store_true", default=env("GREETER_RECORD") == "0")

    r = p.add_argument_group("robot hardware")
    r.add_argument("--iface", default=env("GREETER_IFACE", "eth0"), help="Jetson interface on 192.168.123.0/24")
    r.add_argument("--local-ip", default=env("GREETER_LOCAL_IP", "192.168.123.164"), help="address used to join the mic multicast group")
    r.add_argument("--volume", type=int, default=int(env("GREETER_VOLUME", 80)), help="G1 speaker volume 0..100")
    r.add_argument("--duplex", action="store_true", default=env("GREETER_DUPLEX") == "1", help="keep the mic open while the robot speaks (barge-in)")
    r.add_argument("--mic-device", default=env("GREETER_MIC_DEVICE"), help="Tier 1: USB mic (ALSA/PortAudio name) instead of the robot mic")
    r.add_argument("--speaker-device", default=env("GREETER_SPEAKER_DEVICE"), help="Tier 1: USB DAC instead of PlayStream")

    m = p.add_argument_group("mock robot (laptop testing)")
    m.add_argument("--mock", action="store_true", help="laptop webcam/mic/speaker instead of the G1")
    m.add_argument("--no-mic", action="store_true", help="send silence instead of the laptop mic")
    m.add_argument("--no-speaker", action="store_true", help="time playback without playing it")

    s = p.add_argument_group("optional laptop split")
    s.add_argument("--serve", action="store_true", help="robot side only: serve the hardware over WebSocket")
    s.add_argument("--robot", metavar="URL", help="laptop side only: connect to a bridge, e.g. ws://192.168.123.164:8765")
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--port", type=int, default=protocol.DEFAULT_PORT)
    s.add_argument("--token", default=env("GREETER_TOKEN"), help="bridge shared secret")
    add_vision_args(p)
    args = p.parse_args(argv)
    if args.serve and args.robot:
        p.error("--serve and --robot are the two halves of the split; pick one")
    # values from the env file arrive as defaults, which argparse doesn't check against choices
    for name, allowed in (("backend", BACKENDS), ("depth", ("auto", "realsense", "synthetic", "off")), ("invite", INVITE_MODES)):
        if getattr(args, name) not in allowed:
            p.error("%s must be one of %s, not %r (check GREETER_%s in the env file)" % (name, ", ".join(allowed), getattr(args, name), name.upper()))
    return args


def _has(*names: str) -> bool:
    return any(os.environ.get(n) for n in names)


def providers(args: argparse.Namespace):
    """The fallback chain: the chosen backend first, then whatever else is configured, then clips."""
    from greeter import clips

    def persona() -> str:  # made again for every visitor, so that a change in facts.md or today.csv counts at once
        return system_prompt(args.invite, args.roam)

    def openai(model):
        from greeter.backends.openai_realtime import OpenAIRealtimeBackend

        return ("openai:" + model, lambda: OpenAIRealtimeBackend(model=model, voice=args.openai_voice, eagerness=args.vad_eagerness, system_prompt=persona()))

    def gemini():
        from greeter.backends.gemini import GeminiBackend

        return ("gemini:" + args.gemini_model, lambda: GeminiBackend(model=args.gemini_model, voice=args.gemini_voice, media_resolution=args.media_resolution, system_prompt=persona()))

    def gemini_available() -> bool:
        if not _has("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            return False
        try:
            import google.genai  # noqa: F401
        except ImportError:
            return False
        return True

    backend = args.backend
    if backend == "scripted":
        from greeter.backends.scripted import ScriptedBackend

        loaded = clips.load()  # with clips on disk it speaks; without, it chimes
        return [("scripted", lambda: ScriptedBackend(clips=loaded, texts=clips.LINES))]
    chain = []
    if backend == "local":
        from greeter.backends.local import LocalBackend

        asr_model = args.asr_model or ("base.en" if on_jetson() else None)
        chain.append(("local", lambda: LocalBackend(
            vlm_model=args.vlm, ollama_host=args.ollama_host, asr=args.asr, asr_model=asr_model, voice=args.kokoro_voice,
            system_prompt=persona(),
        )))
    elif backend == "gemini":
        if not gemini_available():
            sys.exit("--backend gemini needs GEMINI_API_KEY and google-genai (Python 3.10+)")
        chain.append(gemini())
    elif backend == "openrouter":
        if not _has("OPENROUTER_API_KEY"):
            sys.exit("OPENROUTER_API_KEY is not set. Put it in %s (scripts/set-api-key.sh unitree@<robot> OPENROUTER_API_KEY)." % args.env_file)
        from greeter.backends.openrouter import OpenRouterBackend

        ready = clips.load_ready(args.openrouter_voice, args.openrouter_tts)
        chain.append(("openrouter:" + args.openrouter_model, lambda: OpenRouterBackend(
            model=args.openrouter_model, tts_model=args.openrouter_tts, voice=args.openrouter_voice, system_prompt=persona(),
            ready=ready)))
    elif not _has("OPENAI_API_KEY"):
        sys.exit("OPENAI_API_KEY is not set. Put it in %s (README: What the human does), or try --scripted." % args.env_file)
    if backend in ("openai", "gemini") and _has("OPENAI_API_KEY"):
        chain.append(openai(args.openai_model))
        if backend == "openai" and gemini_available():
            chain.append(gemini())  # hot standby on another provider
        if args.openai_fallback_model:
            chain.append(openai(args.openai_fallback_model))
    loaded = clips.load()
    if loaded:
        from greeter.backends.scripted import CannedBackend

        chain.append(("clips", lambda: CannedBackend(loaded, clips.LINES)))
    return chain


def make_io(args: argparse.Namespace):
    if args.mock:
        from greeter.robot.mock_io import MockRobotIO

        return MockRobotIO(speaker=not args.no_speaker, mic=not args.no_mic)
    from greeter.robot.g1_io import G1RobotIO

    return G1RobotIO(
        iface=args.iface, local_ip=args.local_ip, volume=args.volume,
        mic_device=args.mic_device, speaker_device=args.speaker_device, walk_detect=args.roam,
    )


def build_core(args: argparse.Namespace, io):
    from greeter.robot.camera import Camera, parse_source
    from greeter.robot.core import RobotCore
    from greeter.robot.detector import PersonDetector

    from greeter.robot.depth_spot import CameraPose

    camera = Camera(parse_source(args.camera), args.width, args.height, lock_exposure=not args.no_lock_exposure).start()
    detector = PersonDetector(args.yolo_model, imgsz=args.imgsz, device=args.device, tracker=args.tracker)
    depth = open_depth_source(args)
    pose = CameraPose(pitch_deg=args.depth_pitch, height_m=args.depth_height)
    demo = None
    if getattr(args, "demo_video", None):
        from greeter.robot.demo import DemoRecorder

        demo = DemoRecorder(args.demo_video)
    live = None
    if getattr(args, "live_view", 0):
        from greeter.robot.liveview import LiveView

        try:
            live = LiveView(args.live_view, host="127.0.0.1" if args.mock else args.local_ip)
        except OSError as exc:  # port in use (another greeter running?): carry on without it
            logging.getLogger("greeter").warning("live view on port %d unavailable: %s", args.live_view, exc)
    core = RobotCore(io, camera, detector, scene_config(args), mock=args.mock, gate_mic=not args.duplex, depth=depth,
                     depth_pose=pose, demo=demo, live=live)
    if live is not None:
        live.scene = core.scene
    if getattr(args, "record_video", False) and not args.no_record:
        from greeter.robot.rawvideo import VisitVideo

        core.video = VisitVideo(Path(args.record_dir))
        logging.getLogger("greeter").warning("the webcam video of every visit is saved (--record-video): people must know")
    return core


def dialogue_config(args: argparse.Namespace):
    from greeter.dialogue.machine import DialogueConfig

    return DialogueConfig(max_visit_s=args.max_visit, silence_s=args.silence, invite=args.invite, roam=args.roam,
                          crowd_pauses=args.crowd_pauses, second_try=not args.no_second_try, filler_after_s=args.filler_after,
                          nudge_after_s=args.nudge_after, coin=args.coin, point_dist=args.point_dist,
                          wrap_after_s=0.0 if args.invite == "nobody" else DialogueConfig.wrap_after_s)


def make_app(link, args, demo=None, live=None):
    from greeter import clips
    from greeter.dialogue.app import GreeterApp
    from greeter.recorder import NullRecorder, Recorder
    from greeter.today import Today, read

    items, problems = read()
    if items or problems or args.invite == "nobody":
        logging.getLogger("greeter").info("today's programme: %d things (python -m greeter.today shows them)", len(items))
    for problem in problems:
        logging.getLogger("greeter").warning("today's programme: %s", problem)
    chain = providers(args)
    logging.getLogger("greeter").info("providers: %s", " -> ".join(name for name, _ in chain))
    recorder = NullRecorder() if args.no_record else Recorder(Path(args.record_dir))
    sinks = [x for x in (demo, live) if x is not None]
    if sinks:  # --demo-video / --live-view: what is said also becomes subtitles
        from greeter.robot.demo import CaptionTee

        recorder = CaptionTee(recorder, *sinks)
    return GreeterApp(link, chain, dialogue_config(args), transcripts=not args.no_transcripts, recorder=recorder, clips=clips.load(), today=Today(), live=live)


def _install_stop_signals(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # Windows
            pass


async def run_all_in_one(core, app) -> None:
    """Default mode: robot core and dialogue in one event loop, linked by direct calls."""
    stop = asyncio.Event()
    _install_stop_signals(stop)
    core_task = asyncio.ensure_future(core.run(stop))
    app_task = asyncio.ensure_future(app.run())
    stop_task = asyncio.ensure_future(stop.wait())
    try:
        done, _ = await asyncio.wait({core_task, app_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
        for task in done & {core_task, app_task}:
            task.result()  # surface a crash so systemd restarts us
    finally:
        await app.stop()
        app_task.cancel()
        stop.set()
        await asyncio.wait({core_task}, timeout=5)
        stop_task.cancel()


async def run_bridge(core, args) -> None:
    from greeter.robot.server import BridgeServer

    stop = asyncio.Event()
    _install_stop_signals(stop)
    await BridgeServer(core, args.host, args.port, token=args.token).run(stop)


async def run_remote(app) -> None:
    stop = asyncio.Event()
    _install_stop_signals(stop)
    app_task = asyncio.ensure_future(app.run())
    await stop.wait()
    await app.stop()
    app_task.cancel()


async def run_cameras(args: argparse.Namespace) -> None:
    """Both cameras in the browser and nothing else: no voice, no microphone, no language model, no robot SDK."""
    from greeter.robot.mock_io import MockRobotIO

    args.live_view = args.live_view or 8080
    args.demo_video, args.record_video = None, False
    core = build_core(args, MockRobotIO(speaker=False, mic=False))
    live, t0 = core.live, time.monotonic()
    if live is None:
        core.camera.stop()
        sys.exit("the page could not be opened on port %d: is another greeter running?" % args.live_view)

    def sink(event) -> None:
        if event.kind == "tracks":
            now = time.monotonic()
            live.mind({"state": "idle", "now": "Cameras only", "doing": "it does not talk or listen in this mode",
                       "why": "you chose to look at the cameras", "for_s": now - t0, "steps": [],
                       "people": event.data.get("people") or [], "target": None}, now)

    core.attach(sink)
    stop = asyncio.Event()
    _install_stop_signals(stop)  # Ctrl-C is the normal end, not an error
    await core.run(stop)


EX_CONFIG = 78  # sysexits.h: configuration error; the service unit does not restart on it


def require_providers(args: argparse.Namespace) -> None:
    """Stop before the camera and the robot are opened if no conversation backend can run."""
    try:
        providers(args)
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(EX_CONFIG)


def main(argv=None) -> None:
    if argv is None:
        from greeter import libpath

        libpath.ensure("greeter")
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--env-file", default=str(DEFAULT_ENV_FILE))
    known, _ = pre.parse_known_args(argv)
    loaded = load_env_file(Path(known.env_file))  # before parse_args: the file supplies defaults
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    from greeter import clock

    logging.Formatter.converter = staticmethod(clock.log_time)
    for noisy in ("websockets", "httpx", "google_genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if loaded:
        logging.getLogger("greeter").info("settings from %s: %s", args.env_file, ", ".join(sorted(loaded)))

    if args.check:
        from greeter.check import run_checks

        sys.exit(run_checks(args))
    if args.serve:
        asyncio.run(run_bridge(build_core(args, make_io(args)), args))
        return
    if args.robot:
        from greeter.dialogue.links import WebSocketLink

        url = args.robot
        if args.token:
            url += ("&" if "?" in url else "?") + "token=" + args.token
        asyncio.run(run_remote(make_app(WebSocketLink(url), args)))
        return
    from greeter.dialogue.links import InProcessLink

    if args.cameras_only:
        asyncio.run(run_cameras(args))
        return
    require_providers(args)
    if args.backend != "scripted":
        import threading

        threading.Thread(target=clock.sync, daemon=True).start()  # the robot's own clock is minutes off
    core = build_core(args, make_io(args))
    asyncio.run(run_all_in_one(core, make_app(InProcessLink(core), args, demo=core.demo, live=core.live)))
