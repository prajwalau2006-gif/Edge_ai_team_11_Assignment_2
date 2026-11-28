"""
live_demo_check.py -- Live Demo Verification Script for Team 11 (GigaChad)
Usage:
  1. python live_demo_check.py --phase stream_save --port COM3
  2. Unplug board for 3 seconds, replug
  3. python live_demo_check.py --phase verify_after_replug --port COM3
"""
import argparse
import zlib
import numpy as np

from team_audio import clip_list, get_clip
from board_link import Board
from mission2_storage import quantise, pack

TEAM = 11
FS = 16000


def build_payload() -> bytes:
    clips = clip_list(TEAM)
    return b"".join(pack(quantise(get_clip(TEAM, cid, fs=FS, antialias=True), 16, 1.0), 16) for cid, _ in clips)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["stream_save", "verify_after_replug"], required=True)
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--speed", type=float, default=1.0)
    args = ap.parse_args()

    payload = build_payload()
    exp_crc = zlib.crc32(payload)
    b = Board(args.port, baud=921600, timeout=10.0)
    try:
        if args.phase == "stream_save":
            print("Board INFO:", b.info())
            print(f"Streaming 144 clips ({len(payload):,} B) at speed={args.speed} with features ON & store='psram'...")
            r = b.stream(payload, fs=FS, fmt="i16", scale=1.0, win=480, hop=320, nfft=512, mels=40, mfcc=0,
                         feat=True, store="psram", max_bytes=len(payload), speed=args.speed, samples_per_packet=320)
            print("Loss accounting:", {
                "packets_sent": r["packets_sent"],
                "expected_features": r["expected_features"],
                "received_features": int(r["features"].shape[0]),
                "lost_features": r["lost_features"],
                "bad_crc_back": r["bad_crc_back"],
                "board": r["board"],
            })
            print("Running SAVE to Flash...")
            print("SAVE:", b.save())
            print("Flash CRC:", b.crc("flash"))
            print(f"Expected CRC: {exp_crc:08x}")
        else:
            print("Board INFO after replug:", b.info())
            print("PSRAM CRC after replug:", b.crc("psram"))
            print("Flash CRC after replug:", b.crc("flash"))
            dumped = b.dump("flash")
            got_crc = zlib.crc32(dumped)
            print(f"Dumped {len(dumped):,} bytes | CRC={got_crc:08x} | Expected={exp_crc:08x} | MATCH={got_crc == exp_crc and len(dumped) == len(payload)}")
    finally:
        b.close()


if __name__ == "__main__":
    main()
