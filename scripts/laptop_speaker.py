#!/usr/bin/env python3
"""Play the robot's voice through this laptop's speakers (when the robot's own speaker is silent).

Run on the lab laptop (not the robot), leave it running, turn the laptop volume up:

    python3 ~/Unitree/scripts/laptop_speaker.py

and on the robot set ``GREETER_SPEAKER_DEVICE=tcp:192.168.123.99:5600`` in
~/.config/g1-greeter/greeter.env. The robot connects over the cable and streams 16 kHz mono
16-bit audio; this script hands it to ``aplay`` (the laptop's default output). Standard
library only. Ctrl-C to stop.
"""
import argparse
import socket
import subprocess


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=5600)
    p.add_argument("--bind", default="0.0.0.0")
    args = p.parse_args()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.bind, args.port))
    srv.listen(1)
    print("waiting for the robot on port %d (Ctrl-C to stop)..." % args.port, flush=True)
    try:
        while True:
            conn, addr = srv.accept()
            print("robot connected from %s: playing" % addr[0], flush=True)
            player = subprocess.Popen(
                ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", "16000", "-c", "1", "--buffer-time=250000"],
                stdin=subprocess.PIPE,
            )
            try:
                while True:
                    data = conn.recv(4096)
                    if not data:
                        break
                    player.stdin.write(data)
                    player.stdin.flush()
            except (OSError, BrokenPipeError):
                pass
            finally:
                conn.close()
                try:
                    player.stdin.close()
                except OSError:
                    pass
                player.wait()
            print("robot disconnected; waiting again...", flush=True)
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
