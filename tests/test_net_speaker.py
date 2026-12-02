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
    assert bytes(got[: len(pcm)]) == pcm  # speech first, unchanged
    assert set(got[len(pcm):]) <= {0}  # then silence keeps the player fed
    assert 0.7 * BYTES_PER_S < len(got) < 1.4 * BYTES_PER_S  # paced at about real time
    assert spk.playing_until() == 0.0


def test_stop_drops_queued_audio():
    spk = NetSpeaker("127.0.0.1:9")  # nothing listening: start() must not block
    spk.start(None)
    spk.play(b"\x01\x00" * 1000)
    spk.stop()
    assert spk.playing_until() == 0.0
    spk.close()
