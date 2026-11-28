"""
mission4_accounting.py -- Mission 4: Nothing lost (loss accounting, dataset, data card)
Team 11 (GigaChad) -- AI255TBD Edge AI Module 2

Usage:
  python mission4_accounting.py --stage check   # Before .ino fix: 144-clip speed=1 stream + skip=(10,11,200) bug demo + max zero-loss speed search
  python mission4_accounting.py --stage final   # After .ino fix: 144-clip speed=1 dataset build + skip=(10,11,200) verification
"""
import argparse
import json
import numpy as np

from team_audio import CLASSES, clip_list, get_clip
from board_link import Board
from mission2_storage import quantise, pack, unpack
from mission3_features import features_numpy

TEAM = 11
COM_PORT = "COM3"
USB_PORT = "COM10"
FS = 16000
FMT = "i16"
SCALE = 1.0
WIN = 480
HOP = 320
NFFT = 512
MELS = 40
SPP = 320


def build_dataset_payload():
    clips = clip_list(TEAM)
    xs = [get_clip(TEAM, cid, fs=FS, antialias=True) for cid, _ in clips]
    x_all = np.concatenate(xs)
    pay = pack(quantise(x_all, 16, SCALE), 16)
    return clips, pay


def check_skip_behavior(port: str, label: str):
    """Stream 10 s with skip=(10, 11, 200) to inspect seq_gaps and first_sample alignment."""
    clips = [get_clip(TEAM, cid, fs=FS, antialias=True) for cid in range(10)]
    pay = pack(quantise(np.concatenate(clips), 16, SCALE), 16)
    b = Board(port, baud=921600, timeout=10.0)
    try:
        r = b.stream(pay, fs=FS, fmt=FMT, scale=SCALE, win=WIN, hop=HOP, nfft=NFFT, mels=MELS, mfcc=0,
                     feat=True, store="none", speed=2.0, samples_per_packet=SPP, skip=(10, 11, 200))
    finally:
        b.close()

    bd = r["board"] or {}
    fs_arr = r["first_sample"]
    # Expected first_sample of the LAST frame if NO shift happened: (160000 - 480) // 320 * 320 = 159360
    last_fs = int(fs_arr[-1]) if len(fs_arr) else -1
    expected_last_unshifted = ((10 * FS - WIN) // HOP) * HOP
    # Also check around packet 10 (sample 3200) and packet 200 (sample 64000)
    print(f"\n--- SKIP=(10, 11, 200) [{label}] ---")
    print(f"packets_sent={r['packets_sent']} (expected 500-3=497), "
          f"frames_ok={bd.get('frames_ok')} (497 data + 1 end = 498), "
          f"seq_gaps={bd.get('seq_gaps')}, bad_crc={bd.get('bad_crc')}, samples={bd.get('samples')}")
    print(f"received_features={len(fs_arr)}, last first_sample={last_fs} (true end={expected_last_unshifted}, "
          f"shift={last_fs - expected_last_unshifted} samples)")
    return {
        "label": label,
        "packets_sent": r["packets_sent"],
        "board": bd,
        "expected_features": r["expected_features"],
        "received_features": int(len(fs_arr)),
        "lost_features": r["lost_features"],
        "last_first_sample": last_fs,
        "expected_last_unshifted": expected_last_unshifted,
        "shift_samples": last_fs - expected_last_unshifted,
    }


def find_max_zero_loss(port: str, is_com: bool):
    """Find fastest zero-loss setting on port (sweeping speed and COM baud)."""
    clips = [get_clip(TEAM, cid, fs=FS, antialias=True) for cid in range(5)]
    pay = pack(quantise(np.concatenate(clips), 16, SCALE), 16)
    rows = []
    if is_com:
        for baud in (921600, 2000000):
            b = Board(port, baud=921600, timeout=10.0)
            try:
                b.set_baud(baud)
                for spd in (1.0, 4.0, 8.0, 0.0):
                    r = b.stream(pay, fs=FS, fmt=FMT, scale=SCALE, win=WIN, hop=HOP, nfft=NFFT, mels=MELS, mfcc=0,
                                 feat=True, store="none", speed=spd, samples_per_packet=SPP)
                    bd = r["board"] or {}
                    ok = (r["lost_features"] == 0 and bd.get("bad_crc", 1) == 0 and
                          bd.get("seq_gaps", 1) == 0 and bd.get("uart_errors", 1) == 0 and r["bad_crc_back"] == 0)
                    rows.append({"port": port, "baud": baud, "speed": spd, "zero_loss": ok, "board": bd, "lost": r["lost_features"]})
                    print(f"COM3 baud={baud} speed={spd} -> {'ZERO-LOSS' if ok else 'LOSS'} "
                          f"(lost={r['lost_features']}, crc={bd.get('bad_crc')}, gaps={bd.get('seq_gaps')}, uerr={bd.get('uart_errors')}, ms={bd.get('ms')})")
            finally:
                try:
                    b.set_baud(921600)
                except Exception:
                    pass
                b.close()
    else:
        b = Board(port, baud=921600, timeout=10.0)
        try:
            for spd in (1.0, 2.0, 4.0, 5.0, 6.0, 7.0, 8.0, 0.0):
                r = b.stream(pay, fs=FS, fmt=FMT, scale=SCALE, win=WIN, hop=HOP, nfft=NFFT, mels=MELS, mfcc=0,
                             feat=True, store="none", speed=spd, samples_per_packet=SPP)
                bd = r["board"] or {}
                ok = (r["lost_features"] == 0 and bd.get("bad_crc", 1) == 0 and
                      bd.get("seq_gaps", 1) == 0 and r["bad_crc_back"] == 0)
                rows.append({"port": port, "baud": 921600, "speed": spd, "zero_loss": ok, "board": bd, "lost": r["lost_features"]})
                print(f"COM10 USB speed={spd} -> {'ZERO-LOSS' if ok else 'LOSS'} "
                      f"(lost={r['lost_features']}, crc={bd.get('bad_crc')}, gaps={bd.get('seq_gaps')}, ms={bd.get('ms')})")
        finally:
            b.close()
    return rows


def stage_check():
    # 1. Skip test BEFORE firmware fix
    skip_before = check_skip_behavior(COM_PORT, "before_fix")

    # 2. Max zero-loss speed search on COM3 and COM10
    print("\n=== ZERO-LOSS SPEED SEARCH ===")
    com_rows = find_max_zero_loss(COM_PORT, is_com=True)
    usb_rows = find_max_zero_loss(USB_PORT, is_com=False)

    with open("mission4_check_results.json", "w", encoding="utf-8") as f:
        json.dump({"skip_before": skip_before, "com_speed_search": com_rows, "usb_speed_search": usb_rows}, f, indent=2)
    print("\nSaved mission4_check_results.json")


def stage_final():
    clips, pay = build_dataset_payload()
    n_samples = len(pay) // 2
    pred_packets = n_samples // SPP
    pred_features = 1 + (n_samples - WIN) // HOP

    print(f"=== MISSION 4 FINAL: Full 144 clips @ speed=1.0 on {COM_PORT} ===")
    print(f"Predicted: samples={n_samples:,}, data_packets={pred_packets:,} (+1 END = {pred_packets+1:,} frames_ok), expected_features={pred_features:,}")

    b = Board(COM_PORT, baud=921600, timeout=10.0)
    try:
        r = b.stream(pay, fs=FS, fmt=FMT, scale=SCALE, win=WIN, hop=HOP, nfft=NFFT, mels=MELS, mfcc=0,
                     feat=True, store="psram", max_bytes=len(pay), speed=1.0, samples_per_packet=SPP)
    finally:
        b.close()

    bd = r["board"] or {}
    print("Stream summary:", bd)
    print(f"packets_sent={r['packets_sent']}, expected_features={r['expected_features']}, "
          f"received={r['features'].shape[0]}, lost_features={r['lost_features']}, bad_crc_back={r['bad_crc_back']}")

    # Verify skip=(10, 11, 200) AFTER firmware fix
    skip_after = check_skip_behavior(COM_PORT, "after_fix")

    # Label frames using first_sample and clip_list(11), dropping frames that straddle two clips
    feats = r["features"]
    first_s = r["first_sample"]
    clip_id_arr = np.empty(len(first_s), dtype=np.int32)
    label_arr = []
    keep_mask = np.zeros(len(first_s), dtype=bool)
    straddle_count = 0
    for i, s0 in enumerate(first_s):
        c0 = int(s0) // FS
        c1 = int(s0 + WIN - 1) // FS
        if c0 == c1 and 0 <= c0 < len(clips):
            keep_mask[i] = True
            clip_id_arr[i] = clips[c0][0]
            label_arr.append(clips[c0][1])
        else:
            clip_id_arr[i] = -1
            straddle_count += 1

    clean_feats = feats[keep_mask]
    clean_first = first_s[keep_mask]
    clean_cids = clip_id_arr[keep_mask]
    clean_labels = np.array(label_arr)

    np.savez(
        "team_11_dataset.npz",
        features=clean_feats,
        labels=clean_labels,
        clip_id=clean_cids,
        first_sample=clean_first,
        classes=np.array(CLASSES),
        fs=FS, fmt=FMT, scale=SCALE, win=WIN, hop=HOP, nfft=NFFT, mels=MELS,
    )

    from collections import Counter
    per_class = dict(Counter(label_arr))
    print(f"\nLabelled dataset saved to team_11_dataset.npz:")
    print(f"Total received frames={len(feats)}, straddling frames dropped={straddle_count}, pure kept={len(clean_feats)}")
    print(f"Frames per class: {per_class}")

    summary = {
        "predicted": {"samples": n_samples, "data_packets": pred_packets, "frames_ok": pred_packets + 1, "expected_features": pred_features},
        "full_144_stream": {
            "packets_sent": r["packets_sent"],
            "bytes_sent": r["bytes_sent"],
            "send_seconds": round(r["send_seconds"], 3),
            "expected_features": r["expected_features"],
            "received_features": int(feats.shape[0]),
            "lost_features": r["lost_features"],
            "bad_crc_back": r["bad_crc_back"],
            "board": bd,
        },
        "skip_after_fix": skip_after,
        "dataset": {
            "total_frames": int(len(feats)),
            "straddling_dropped": straddle_count,
            "pure_frames_saved": int(len(clean_feats)),
            "frames_per_class": per_class,
        },
    }
    with open("mission4_final_results.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print("Saved mission4_final_results.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["check", "final"], required=True)
    args = ap.parse_args()
    if args.stage == "check":
        stage_check()
    else:
        stage_final()
