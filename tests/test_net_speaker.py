"""NetSpeaker streams the robot's voice to a laptop over TCP in real time."""
import socket
import threading
import time

from greeter.robot.io_base import BYTES_PER_S, NetSpeaker, SplitAudio


def _listener():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    got = bytearray()

    def run():
        conn, _ = srv.accept()
        conn.settimeout(3.0)
        while True:
            try:
                data = conn.recv(65536)
            except OSError:
                break
            if not data:
                break
            got.extend(data)
        conn.close()

    threading.Thread(target=run, daemon=True).start()
    return srv, got


def test_streams_speech_then_silence_at_audio_rate():
    srv, got = _listener()
    spk = SplitAudio(None, NetSpeaker("127.0.0.1:%d" % srv.getsockname()[1]))
    assert spk.use_output and not spk.use_input
    spk.start(None)
    pcm = b"\x10\x20" * (BYTES_PER_S // 4)  # 0.5 s of speech
    spk.play(pcm)
    assert spk.playing_until() > time.monotonic()
    time.sleep(1.0)
    spk.close()
    srv.close()
    start = bytes(got).find(pcm)  # a slow machine may connect and send some silence first
    assert start >= 0  # speech in one piece, unchanged
    assert set(got[:start]) <= {0} and set(got[start + len(pcm):]) <= {0}  # silence keeps the player fed
    assert 0.7 * BYTES_PER_S < len(got) < 1.4 * BYTES_PER_S  # paced at about real time
    # finished on the robot side; the laptop's own buffer is counted on top
    assert spk.playing_until() < time.monotonic() + NetSpeaker.LATENCY


def test_stop_drops_queued_audio():
    spk = NetSpeaker("127.0.0.1:9")  # nothing listening: start() must not block
    spk.start(None)
    spk.play(b"\x01\x00" * 1000)
    spk.stop()
    assert spk.playing_until() <= time.monotonic() + NetSpeaker.LATENCY
    assert spk.connected is False
    spk.close()


def test_playing_until_counts_the_laptop_buffer():
    spk = NetSpeaker("127.0.0.1:9")
    t = time.monotonic()
    spk.play(b"\x00\x00" * (BYTES_PER_S // 2))  # 1 s
    end = spk.playing_until()
    assert t + 1.0 + NetSpeaker.LATENCY - 0.05 < end < time.monotonic() + 1.0 + NetSpeaker.LATENCY + 0.05


def test_stereo_only_mic_is_mixed_to_mono(monkeypatch):
    """The Brio's hw device refuses mono: open stereo and mix down (2 Dec)."""
    import sys
    import types

    from greeter.robot.io_base import SoundDeviceAudio

    opened = []

    class Stream:
        def __init__(self, samplerate, channels, callback, **kw):
            if channels != 2:
                raise RuntimeError("Device unavailable")
            opened.append((samplerate, channels))
            self.callback = callback

        def start(self):
            pass

        def stop(self):
            pass

        def close(self):
            pass

    sd = types.SimpleNamespace(RawInputStream=Stream, query_devices=lambda d, k: {"default_samplerate": 48000.0})
    monkeypatch.setitem(sys.modules, "sounddevice", sd)
    got = []
    mic = SoundDeviceAudio("BRIO", None, use_input=True, use_output=False)
    mic.start(got.append)
    assert opened == [(16000, 2)]
    # left 1000, right 3000 -> mono 2000
    mic._in.callback(b"\xe8\x03\xb8\x0b" * 4, 4, None, None)
    assert got == [b"\xd0\x07" * 4]
