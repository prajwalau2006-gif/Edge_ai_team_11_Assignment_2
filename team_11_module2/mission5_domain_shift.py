"""
mission5_domain_shift.py -- Mission 5: Laptop vs board (domain shift & nearest-centroid)
Team 11 (GigaChad) -- AI255TBD Edge AI Module 2
"""
import json
import numpy as np
import matplotlib.pyplot as plt

from team_audio import CLASSES, clip_list, get_clip
from board_link import Board
from mission2_storage import quantise, pack, unpack
from mission3_features import features_numpy

TEAM = 11
COM_PORT = "COM3"


def stream_all_clips(fs: int, antialias: bool, fmt: str, scale: float,
                     win: int, hop: int, nfft: int, mels: int = 40) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Stream all 144 Team 11 clips over COM3 @ 2,000,000 baud (zero-loss) and keep pure non-straddling frames."""
    clips = clip_list(TEAM)
    bits = 16 if fmt == "i16" else 8
    xs_orig = [get_clip(TEAM, cid, fs=fs, antialias=antialias) for cid, _ in clips]
    x_cat = np.concatenate(xs_orig)
    q = quantise(x_cat, bits, scale)
    pay = pack(q, bits)
    x_hat = unpack(pay, bits, scale)

    spp = 320 if fs == 16000 else 160
    b = Board(COM_PORT, baud=921600, timeout=10.0)
    try:
        b.set_baud(2000000)
        r = b.stream(pay, fs=fs, fmt=fmt, scale=scale, win=win, hop=hop, nfft=nfft, mels=mels, mfcc=0,
                     feat=True, store="none", speed=0, samples_per_packet=spp)
        b.set_baud(921600)
    finally:
        b.close()

    bd = r["board"] or {}
    assert r["lost_features"] == 0 and bd.get("bad_crc", 1) == 0 and bd.get("seq_gaps", 1) == 0, f"Loss detected: {bd}"

    feats = r["features"]
    first_s = r["first_sample"]
    keep = ((first_s // fs) == ((first_s + win - 1) // fs))
    return feats[keep], first_s[keep], x_hat


def pure_laptop_clip_features(fs: int, antialias: bool, win: int, hop: int, nfft: int,
                              mels: int = 40, from_x: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Compute pure per-clip NumPy features matching the non-straddling board frames."""
    clips = clip_list(TEAM)
    feats_list, cids = [], []
    for idx, (cid, _lab) in enumerate(clips):
        if from_x is None:
            x = get_clip(TEAM, cid, fs=fs, antialias=antialias)
        else:
            x = from_x[idx * fs:(idx + 1) * fs]
        F = features_numpy(x, fs=fs, win=win, hop=hop, nfft=nfft, mels=mels, mfcc=0)
        feats_list.append(F)
        cids.append(np.full(len(F), cid, dtype=np.int32))
    return np.vstack(feats_list), np.concatenate(cids)


def clip_summary_vectors(frame_feats: np.ndarray, clip_ids: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Build (144, 2*mels) per-clip [mean, std] feature vectors and integer class labels."""
    clips = clip_list(TEAM)
    X = np.zeros((len(clips), frame_feats.shape[1] * 2), dtype=np.float64)
    y = np.zeros(len(clips), dtype=np.int32)
    for idx, (cid, lab) in enumerate(clips):
        m = (clip_ids == cid)
        F = frame_feats[m]
        X[idx] = np.concatenate([np.mean(F, axis=0), np.std(F, axis=0)])
        y[idx] = CLASSES.index(lab)
    return X, y


def train_eval_nearest_centroid(X_train_lap: np.ndarray, y_train: np.ndarray,
                                X_test_eval: np.ndarray, y_test: np.ndarray) -> float:
    """Standardise with training laptop mean/std, fit class centroids, evaluate on test vectors."""
    mu = np.mean(X_train_lap, axis=0)
    sd = np.maximum(np.std(X_train_lap, axis=0), 1e-6)
    Ztr = (X_train_lap - mu) / sd
    Zte = (X_test_eval - mu) / sd

    centroids = np.array([np.mean(Ztr[y_train == c], axis=0) for c in range(len(CLASSES))])
    dists = np.sum((Zte[:, None, :] - centroids[None, :, :]) ** 2, axis=2)
    preds = np.argmin(dists, axis=1)
    return float(np.mean(preds == y_test))


def analyze_diff(name: str, board_f: np.ndarray, laptop_orig_f: np.ndarray,
                 clip_ids: np.ndarray, laptop_quant_f: np.ndarray | None = None) -> dict:
    diff = np.abs(board_f - laptop_orig_f)
    per_band_mean = np.mean(diff, axis=0)
    per_band_max = np.max(diff, axis=0)
    per_class = {}
    class_band_mean = np.zeros((len(CLASSES), board_f.shape[1]))
    for c_idx, lab in enumerate(CLASSES):
        c_cids = [cid for cid, l in clip_list(TEAM) if l == lab]
        mask = np.isin(clip_ids, c_cids)
        per_class[lab] = {
            "mean_db": round(float(np.mean(diff[mask])), 4),
            "max_db": round(float(np.max(diff[mask])), 4),
        }
        class_band_mean[c_idx] = np.mean(diff[mask], axis=0)

    out = {
        "name": name,
        "overall_mean_db": round(float(np.mean(diff)), 4),
        "overall_max_db": round(float(np.max(diff)), 4),
        "worst_band_idx": int(np.argmax(per_band_mean)),
        "worst_band_mean_db": round(float(np.max(per_band_mean)), 4),
        "per_class": per_class,
    }
    if laptop_quant_f is not None:
        impl_diff = np.abs(board_f - laptop_quant_f)
        quant_diff = np.abs(laptop_quant_f - laptop_orig_f)
        out["board_vs_quant_numpy_mean_db"] = round(float(np.mean(impl_diff)), 6)
        out["board_vs_quant_numpy_max_db"] = round(float(np.max(impl_diff)), 6)
        out["quant_vs_orig_numpy_mean_db"] = round(float(np.mean(quant_diff)), 4)
        out["quant_vs_orig_numpy_max_db"] = round(float(np.max(quant_diff)), 4)
    return out, class_band_mean


def main():
    # 1. Load our saved Mission 4 dataset (16 kHz, int16, S=1.0, antialias=True)
    d = np.load("team_11_dataset.npz", allow_pickle=False)
    board_16k_i16 = d["features"]
    cids_16k = d["clip_id"]

    # Reference laptop features from ORIGINAL float32 clips (16 kHz, antialias=True)
    lap16_orig, _ = pure_laptop_clip_features(16000, True, 480, 320, 512, 40)
    # Also compute NumPy on the SAME quantised samples for 16 kHz i16 S=1.0
    xs16 = np.concatenate([get_clip(TEAM, cid, fs=16000, antialias=True) for cid, _ in clip_list(TEAM)])
    x16_i16_hat = unpack(pack(quantise(xs16, 16, 1.0), 16), 16, 1.0)
    lap16_i16_q, _ = pure_laptop_clip_features(16000, True, 480, 320, 512, 40, from_x=x16_i16_hat)

    # 2. Stream additional settings on the board
    print("Streaming 16 kHz int8 S=1.0...")
    board_16k_i8_s1, _, x16_i8_s1_hat = stream_all_clips(16000, True, "i8", 1.0, 480, 320, 512, 40)
    lap16_i8_s1_q, _ = pure_laptop_clip_features(16000, True, 480, 320, 512, 40, from_x=x16_i8_s1_hat)

    print("Streaming 16 kHz int8 S=0.25...")
    board_16k_i8_s025, _, x16_i8_s025_hat = stream_all_clips(16000, True, "i8", 0.25, 480, 320, 512, 40)
    lap16_i8_s025_q, _ = pure_laptop_clip_features(16000, True, 480, 320, 512, 40, from_x=x16_i8_s025_hat)

    print("Streaming 8 kHz int16 S=1.0 WITHOUT anti-alias filter...")
    board_8k_noaa, _, x8_noaa_hat = stream_all_clips(8000, False, "i16", 1.0, 240, 160, 256, 40)
    lap8_aa_orig, cids_8k = pure_laptop_clip_features(8000, True, 240, 160, 256, 40)
    lap8_noaa_q, _ = pure_laptop_clip_features(8000, False, 240, 160, 256, 40, from_x=x8_noaa_hat)

    # 3. Frame-by-frame domain shift comparisons
    s1, hm1 = analyze_diff("16k_i16_S1.0", board_16k_i16, lap16_orig, cids_16k, lap16_i16_q)
    s2, hm2 = analyze_diff("16k_i8_S1.0", board_16k_i8_s1, lap16_orig, cids_16k, lap16_i8_s1_q)
    s3, hm3 = analyze_diff("16k_i8_S0.25", board_16k_i8_s025, lap16_orig, cids_16k, lap16_i8_s025_q)
    s4, hm4 = analyze_diff("8k_i16_noAA_vs_8k_AA", board_8k_noaa, lap8_aa_orig, cids_8k, lap8_noaa_q)

    print("\n=== DOMAIN SHIFT SUMMARY (dB) ===")
    for s in (s1, s2, s3, s4):
        print(f"{s['name']:22s} | mean={s['overall_mean_db']:6.3f} dB | max={s['overall_max_db']:6.3f} dB | "
              f"impl_max={s.get('board_vs_quant_numpy_max_db', 0):.6f} dB | "
              f"quant/alias_mean={s.get('quant_vs_orig_numpy_mean_db', 0):.3f} dB")

    # Heatmaps of mean |board - laptop| (6 classes x 40 mel bands)
    fig, axes = plt.subplots(2, 2, figsize=(11, 6.5), sharex=True, sharey=True)
    hms = [
        ("16 kHz i16 S=1.0 (Chosen)", hm1),
        ("16 kHz i8 S=1.0 (Quantisation Floor)", hm2),
        ("16 kHz i8 S=0.25 (Loud Clipping)", hm3),
        ("8 kHz i16 No-AA vs 8 kHz AA (Aliasing)", hm4),
    ]
    vmax = max(np.max(hm2), np.max(hm3), np.max(hm4), 1.0)
    for ax, (title, hm) in zip(axes.ravel(), hms):
        im = ax.imshow(hm, aspect="auto", origin="upper", vmin=0, vmax=vmax, cmap="viridis")
        ax.set_title(title, fontsize=10)
        ax.set_yticks(range(len(CLASSES)))
        ax.set_yticklabels(CLASSES)
        ax.set_xlabel("Mel Band (0..39)")
    fig.colorbar(im, ax=axes.ravel().tolist(), label="Mean |Board - Laptop| (dB)")
    fig.suptitle("Mission 5: Frame-by-Frame Domain Shift Heatmaps (dB)")
    fig.savefig("m5_diff_heatmaps.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # 4. Nearest-centroid classifier (stratified 2/3 train = 96 clips, 1/3 test = 48 clips)
    train_mask = np.array([(cid % 24) % 3 != 0 for cid, _ in clip_list(TEAM)])  # 16 per class
    test_mask = ~train_mask                                                    # 8 per class

    X16_lap, y16 = clip_summary_vectors(lap16_orig, cids_16k)
    X16_b_i16, _ = clip_summary_vectors(board_16k_i16, cids_16k)
    X16_b_i8_s1, _ = clip_summary_vectors(board_16k_i8_s1, cids_16k)
    X16_b_i8_s025, _ = clip_summary_vectors(board_16k_i8_s025, cids_16k)

    acc_16_lap = train_eval_nearest_centroid(X16_lap[train_mask], y16[train_mask], X16_lap[test_mask], y16[test_mask])
    acc_16_i16 = train_eval_nearest_centroid(X16_lap[train_mask], y16[train_mask], X16_b_i16[test_mask], y16[test_mask])
    acc_16_i8_s1 = train_eval_nearest_centroid(X16_lap[train_mask], y16[train_mask], X16_b_i8_s1[test_mask], y16[test_mask])
    acc_16_i8_s025 = train_eval_nearest_centroid(X16_lap[train_mask], y16[train_mask], X16_b_i8_s025[test_mask], y16[test_mask])

    X8_lap, y8 = clip_summary_vectors(lap8_aa_orig, cids_8k)
    X8_b_noaa, _ = clip_summary_vectors(board_8k_noaa, cids_8k)
    acc_8_lap = train_eval_nearest_centroid(X8_lap[train_mask], y8[train_mask], X8_lap[test_mask], y8[test_mask])
    acc_8_noaa = train_eval_nearest_centroid(X8_lap[train_mask], y8[train_mask], X8_b_noaa[test_mask], y8[test_mask])

    clf_results = {
        "16k_laptop_orig": round(acc_16_lap * 100, 2),
        "16k_board_i16_S1.0": round(acc_16_i16 * 100, 2),
        "16k_board_i8_S1.0": round(acc_16_i8_s1 * 100, 2),
        "16k_board_i8_S0.25": round(acc_16_i8_s025 * 100, 2),
        "8k_laptop_AA": round(acc_8_lap * 100, 2),
        "8k_board_noAA": round(acc_8_noaa * 100, 2),
    }
    print("\n=== NEAREST-CENTROID ACCURACY (Train 96 / Test 48 clips) ===")
    for k, v in clf_results.items():
        print(f"  {k:22s}: {v:5.1f}% ({int(round(v/100*48))}/48)")

    fig, ax = plt.subplots(figsize=(8, 4.2))
    labels_bar = ["16k Laptop\n(f32)", "16k Board\n(i16 S=1)", "16k Board\n(i8 S=1)", "16k Board\n(i8 S=0.25)", "8k Laptop\n(AA f32)", "8k Board\n(no-AA i16)"]
    vals = list(clf_results.values())
    colors = ["tab:blue", "tab:green", "tab:orange", "tab:red", "tab:purple", "tab:brown"]
    bars = ax.bar(labels_bar, vals, color=colors, width=0.6)
    ax.set_ylim(0, 105)
    ax.set_ylabel("Test Accuracy (%)")
    ax.set_title("Mission 5: Nearest-Centroid Accuracy (Trained on Laptop, Tested on Laptop vs Board)")
    ax.grid(axis="y", alpha=0.3)
    for bar, v in zip(bars, vals):
        ax.text(bar.get_x() + bar.get_width() / 2, v + 1.5, f"{v:.1f}%", ha="center", fontsize=9)
    fig.tight_layout()
    fig.savefig("m5_classifier_accuracy.png", dpi=150)
    plt.close(fig)

    with open("mission5_results.json", "w", encoding="utf-8") as f:
        json.dump({"domain_shift": [s1, s2, s3, s4], "classifier_accuracy_pct": clf_results}, f, indent=2)
    print("\nSaved mission5_results.json, m5_diff_heatmaps.png, m5_classifier_accuracy.png")


if __name__ == "__main__":
    main()
