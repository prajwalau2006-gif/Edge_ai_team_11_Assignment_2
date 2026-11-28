"""
mission3_features.py -- Mission 3: Features on the board
Team 11 (GigaChad) -- AI255TBD Edge AI Module 2

Usage:
  python mission3_features.py --stage baseline   # NumPy features, 6-class plot, starter 10s speed=1 benchmark (COM3 & COM10)
  python mission3_features.py --stage fast       # After optimizing features.h: verify <=0.05 dB diff, speed=1, max speed, win25/hop10 + 13 MFCC
"""
import argparse
import json
import time
import numpy as np
import matplotlib.pyplot as plt

from team_audio import CLASSES, get_clip
from board_link import Board
from mission2_storage import quantise, pack, unpack

TEAM = 11
COM_PORT = "COM3"
USB_PORT = "COM10"


def features_numpy(x: np.ndarray, fs: int = 16000, win: int = 480, hop: int = 320,
                   nfft: int = 512, mels: int = 40, mfcc: int = 0) -> np.ndarray:
    """Compute log-mel (or orthonormal DCT-II MFCC) features matching README Section 5 and features.h."""
    x = np.asarray(x, dtype=np.float32)
    n = len(x)
    if n < win:
        return np.zeros((0, mfcc or mels), dtype=np.float32)
    n_frames = 1 + (n - win) // hop
    idx = np.arange(win)[None, :] + np.arange(n_frames)[:, None] * hop
    frames = x[idx] * np.hanning(win).astype(np.float32)[None, :]

    spec = np.fft.rfft(frames, n=nfft, axis=1)
    power = (spec.real ** 2 + spec.imag ** 2) / float(nfft)  # (n_frames, nfft//2 + 1)

    nb = nfft // 2 + 1
    hz2mel = lambda f: 2595.0 * np.log10(1.0 + f / 700.0)
    mel2hz = lambda m: 700.0 * (10.0 ** (m / 2595.0) - 1.0)
    m0, m1 = hz2mel(20.0), hz2mel(fs / 2.0)
    edges = mel2hz(np.linspace(m0, m1, mels + 2))
    freqs = np.arange(nb, dtype=np.float64) * fs / nfft

    melw = np.zeros((mels, nb), dtype=np.float64)
    for m in range(mels):
        lo, ce, hi = edges[m], edges[m + 1], edges[m + 2]
        up = (freqs > lo) & (freqs <= ce)
        dn = (freqs > ce) & (freqs < hi)
        melw[m, up] = (freqs[up] - lo) / (ce - lo)
        melw[m, dn] = (hi - freqs[dn]) / (hi - ce)

    mel_pow = power.astype(np.float64) @ melw.T
    log_mel = 10.0 * np.log10(np.maximum(mel_pow, 1e-10))
    if not mfcc:
        return log_mel.astype(np.float32)

    q = np.arange(mfcc)[:, None]
    m_idx = np.arange(mels)[None, :]
    scale = np.where(q == 0, np.sqrt(1.0 / mels), np.sqrt(2.0 / mels))
    dct = scale * np.cos(np.pi * q * (2 * m_idx + 1) / (2.0 * mels))
    return (log_mel @ dct.T).astype(np.float32)


def plot_six_classes():
    """Plot log-mel spectrograms for one Team 11 clip of each of the 6 classes."""
    fig, axes = plt.subplots(2, 3, figsize=(11, 6), sharex=True, sharey=True)
    for c_idx, lab in enumerate(CLASSES):
        cid = c_idx * 24
        x = get_clip(TEAM, cid, fs=16000, antialias=True)
        F = features_numpy(x, fs=16000, win=480, hop=320, nfft=512, mels=40, mfcc=0)
        ax = axes[c_idx // 3, c_idx % 3]
        im = ax.imshow(F.T, aspect="auto", origin="lower", vmin=-95, vmax=-10, cmap="magma")
        ax.set_title(f"{lab} (clip {cid})")
        if c_idx // 3 == 1:
            ax.set_xlabel("Frame (hop=20 ms)")
        if c_idx % 3 == 0:
            ax.set_ylabel("Mel Band (0..39)")
    fig.colorbar(im, ax=axes.ravel().tolist(), label="Log-Mel Power (dB)")
    fig.suptitle("Mission 3: Team 11 Log-Mel Features (16 kHz, win=30 ms, hop=20 ms, 40 mels)")
    fig.savefig("m3_logmel_classes.png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    print("Saved m3_logmel_classes.png")


def build_10s_i16_payload() -> tuple[bytes, np.ndarray]:
    """Build 10 seconds of Team 11 audio (clips 0..9) quantised to int16."""
    clips = [get_clip(TEAM, cid, fs=16000, antialias=True) for cid in range(10)]
    x = np.concatenate(clips)
    pay = pack(quantise(x, 16, 1.0), 16)
    x_hat = unpack(pay, 16, 1.0)
    return pay, x_hat


def run_benchmark(port: str, payload: bytes, x_hat: np.ndarray, win: int = 480, hop: int = 320,
                  nfft: int = 512, mels: int = 40, mfcc: int = 0, speed: float = 1.0, feat: bool = True) -> dict:
    b = Board(port, baud=921600, timeout=10.0)
    try:
        r = b.stream(payload, fs=16000, fmt="i16", scale=1.0,
                     win=win, hop=hop, nfft=nfft, mels=mels, mfcc=mfcc,
                     feat=feat, store="none", speed=speed, samples_per_packet=320)
    finally:
        b.close()

    bd = r["board"] or {}
    res = {
        "port": port,
        "speed": speed,
        "feat": feat,
        "win": win, "hop": hop, "nfft": nfft, "mels": mels, "mfcc": mfcc,
        "expected_features": r["expected_features"],
        "received_features": int(r["features"].shape[0]),
        "lost_features": r["lost_features"],
        "bad_crc_back": r["bad_crc_back"],
        "send_seconds": round(r["send_seconds"], 3),
        "board": bd,
    }
    if feat and r["features"].shape[0] > 0:
        ref = features_numpy(x_hat, fs=16000, win=win, hop=hop, nfft=nfft, mels=mels, mfcc=mfcc)
        n_cmp = min(len(ref), len(r["features"]))
        diff = np.abs(r["features"][:n_cmp] - ref[:n_cmp])
        res["max_abs_diff_db"] = float(np.max(diff))
        res["mean_abs_diff_db"] = float(np.mean(diff))
        res["compute_us_min"] = int(np.min(r["compute_us"]))
        res["compute_us_avg"] = float(np.mean(r["compute_us"]))
        res["compute_us_max"] = int(np.max(r["compute_us"]))
        if len(r["lag_s"]) > 0:
            res["lag_s_first"] = float(r["lag_s"][0])
            res["lag_s_last"] = float(r["lag_s"][-1])
            res["lag_s_max"] = float(np.max(r["lag_s"]))
    return res


def stage_baseline():
    plot_six_classes()
    pay, x_hat = build_10s_i16_payload()

    print("\n=== MISSION 3 BASELINE: Starter features.h (10 s @ speed=1.0) ===")
    rows = []
    for port in (USB_PORT, COM_PORT):
        print(f"\nStreaming 10 s on {port} (speed=1.0, feat=True)...")
        m = run_benchmark(port, pay, x_hat, speed=1.0, feat=True)
        rows.append(m)
        bd = m["board"]
        print(f"Port {port}: recv={m['received_features']}/{m['expected_features']} "
              f"lost={m['lost_features']} bad_crc={bd.get('bad_crc')} gaps={bd.get('seq_gaps')} "
              f"avg_us={bd.get('avg_us')} max_us={bd.get('max_us')} "
              f"lag_last={m.get('lag_s_last', float('nan')):.3f}s "
              f"max_diff={m.get('max_abs_diff_db', float('nan')):.6f} dB")

    with open("mission3_baseline_results.json", "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)
    print("\nSaved mission3_baseline_results.json")


def stage_fast():
    pay, x_hat = build_10s_i16_payload()
    out = {"team": TEAM}

    print("\n=== 1. FAST features.h @ speed=1.0 (10 s, COM10 & COM3) ===")
    fast_rt = []
    for port in (USB_PORT, COM_PORT):
        m = run_benchmark(port, pay, x_hat, speed=1.0, feat=True)
        fast_rt.append(m)
        print(f"{port}: recv={m['received_features']}/{m['expected_features']} lost={m['lost_features']} "
              f"avg_us={m['compute_us_avg']:.1f} max_us={m['compute_us_max']} "
              f"lag_max={m['lag_s_max']:.4f}s max_diff={m['max_abs_diff_db']:.6f} dB")
    out["fast_realtime"] = fast_rt

    print("\n=== 2. SPEED SWEEP (COM3 921600 & COM10 USB): feat=False vs feat=True ===")
    sweep = []
    for port in (COM_PORT, USB_PORT):
        for feat_on in (False, True):
            for spd in (1.0, 2.0, 4.0, 8.0, 0.0):
                m = run_benchmark(port, pay, x_hat, speed=spd, feat=feat_on)
                bd = m["board"]
                ok = (m["lost_features"] == 0 and bd.get("bad_crc", 1) == 0 and
                      bd.get("seq_gaps", 1) == 0 and m["bad_crc_back"] == 0)
                m["zero_loss"] = ok
                sweep.append(m)
                print(f"{port:5s} feat={int(feat_on)} speed={spd:3.1f} -> {'OK' if ok else 'LOSS'} | "
                      f"recv={m['received_features']}/{m['expected_features']} "
                      f"crc={bd.get('bad_crc')} gap={bd.get('seq_gaps')} avg_us={bd.get('avg_us')} ms={bd.get('ms')}")
    out["speed_sweep"] = sweep

    print("\n=== 3. WIN=25ms (400), HOP=10ms (160), 13 MFCCs ===")
    m_mfcc = run_benchmark(COM_PORT, pay, x_hat, win=400, hop=160, nfft=512, mels=40, mfcc=13, speed=1.0, feat=True)
    frame_bytes = 13 + 8 + 4 * 13
    ret_bps = (16000 / 160) * frame_bytes
    m_mfcc["return_bytes_per_frame"] = frame_bytes
    m_mfcc["return_bytes_per_sec"] = ret_bps
    out["mfcc13_25ms_10ms"] = m_mfcc
    print(f"13 MFCC (win=400, hop=160): recv={m_mfcc['received_features']}/{m_mfcc['expected_features']} "
          f"avg_us={m_mfcc['compute_us_avg']:.1f} max_us={m_mfcc['compute_us_max']} "
          f"max_diff={m_mfcc['max_abs_diff_db']:.6f} dB | return={ret_bps:.0f} B/s ({frame_bytes} B/frame @ 100 fps)")

    with open("mission3_fast_results.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print("\nSaved mission3_fast_results.json")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["baseline", "fast"], required=True)
    args = ap.parse_args()
    if args.stage == "baseline":
        stage_baseline()
    else:
        stage_fast()
