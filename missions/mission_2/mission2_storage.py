"""
mission2_storage.py -- Mission 2: What to send, and where to keep it
Team 11 (GigaChad) -- AI255TBD Edge AI Module 2

Usage:
  python mission2_storage.py --part A   # Quantisation, aliasing spectra, SQNR, SRAM max & PSRAM error check
  python mission2_storage.py --part B   # Stream all 144 clips -> PSRAM -> SAVE to Flash (before unplug)
  python mission2_storage.py --part C   # After unplug & replug: dump("flash") + CRC check vs sent payload
"""
import argparse
import json
import zlib
import numpy as np
import matplotlib.pyplot as plt

from team_audio import CLASSES, clip_list, get_clip
from board_link import Board

TEAM = 11
PORT = "COM3"  # Reliable 921600 UART (can also pass --port COM10)


def quantise(x: np.ndarray, bits: int, S: float = 1.0) -> np.ndarray:
    """Quantise float32 signal x to signed integer with b bits and full-scale S."""
    if bits not in (8, 16):
        raise ValueError("bits must be 8 or 16")
    qmax = (1 << (bits - 1)) - 1
    qmin = -(1 << (bits - 1))
    q = np.clip(np.round(x / S * qmax), qmin, qmax)
    return q.astype(np.int16 if bits == 16 else np.int8)


def pack(q: np.ndarray, bits: int) -> bytes:
    """Pack quantised int16/int8 samples into little-endian wire bytes."""
    if bits == 16:
        return q.astype("<i2").tobytes()
    if bits == 8:
        return q.astype(np.int8).tobytes()
    raise ValueError("bits must be 8 or 16")


def unpack(buf: bytes, bits: int, S: float = 1.0) -> np.ndarray:
    """Unpack wire bytes back to dequantised float32 samples xhat."""
    qmax = (1 << (bits - 1)) - 1
    if bits == 16:
        q = np.frombuffer(buf, dtype="<i2").astype(np.float32)
    elif bits == 8:
        q = np.frombuffer(buf, dtype=np.int8).astype(np.float32)
    else:
        raise ValueError("bits must be 8 or 16")
    return q * (S / qmax)


def sqnr_db(x: np.ndarray, xhat: np.ndarray) -> float:
    """Signal-to-Quantisation-Noise Ratio in dB."""
    sig_pow = float(np.mean(x.astype(np.float64) ** 2))
    err_pow = float(np.mean((x.astype(np.float64) - xhat.astype(np.float64)) ** 2))
    if err_pow == 0.0:
        return float("inf")
    return 10.0 * np.log10(sig_pow / err_pow)


def spectrum_db(x: np.ndarray, fs: int):
    """Compute single-sided magnitude spectrum in dB."""
    n = len(x)
    win = np.hanning(n)
    X = np.fft.rfft(x * win)
    freqs = np.fft.rfftfreq(n, d=1.0 / fs)
    mag = np.abs(X) / (np.sum(win) / 2.0)
    db = 20.0 * np.log10(np.maximum(mag, 1e-12))
    return freqs, db


def part_a(port: str):
    results = {"team": TEAM, "port": port}

    # ------------------------------------------------------------------
    # 1. Aliasing spectra on Team 11 silence clip (clip_id=120)
    # ------------------------------------------------------------------
    silence_id = CLASSES.index("_silence") * 24  # clip 120
    x48 = get_clip(TEAM, silence_id, fs=48000, antialias=False)
    x8_no = get_clip(TEAM, silence_id, fs=8000, antialias=False)
    x8_aa = get_clip(TEAM, silence_id, fs=8000, antialias=True)

    f48, db48 = spectrum_db(x48, 48000)
    f8n, db8n = spectrum_db(x8_no, 8000)
    f8a, db8a = spectrum_db(x8_aa, 8000)

    # Locate dominant peaks above 200 Hz (ignoring 50 Hz hum)
    mask48 = f48 > 200
    peak48_hz = float(f48[mask48][np.argmax(db48[mask48])])
    peak48_db = float(np.max(db48[mask48]))

    mask8n = f8n > 200
    peak8n_hz = float(f8n[mask8n][np.argmax(db8n[mask8n])])
    peak8n_db = float(np.max(db8n[mask8n]))

    mask8a = f8a > 200
    peak8a_hz = float(f8a[mask8a][np.argmax(db8a[mask8a])])
    peak8a_db = float(np.max(db8a[mask8a]))

    print("\n=== 1. ALIASING SPECTRUM (Silence clip_id=120) ===")
    print(f"48 kHz peak (>200 Hz):              {peak48_hz:.2f} Hz ({peak48_db:.1f} dB)")
    print(f" 8 kHz antialias=False peak (>200): {peak8n_hz:.2f} Hz ({peak8n_db:.1f} dB)  "
          f"[predicted |8000 - {peak48_hz:.2f}| = {abs(8000 - peak48_hz):.2f} Hz]")
    print(f" 8 kHz antialias=True  peak (>200): {peak8a_hz:.2f} Hz ({peak8a_db:.1f} dB)")

    results["aliasing"] = {
        "clip_id": silence_id,
        "peak_48k_hz": round(peak48_hz, 2),
        "peak_48k_db": round(peak48_db, 2),
        "peak_8k_no_aa_hz": round(peak8n_hz, 2),
        "peak_8k_no_aa_db": round(peak8n_db, 2),
        "predicted_alias_hz": round(abs(8000.0 - peak48_hz), 2),
        "peak_8k_aa_hz": round(peak8a_hz, 2),
        "peak_8k_aa_db": round(peak8a_db, 2),
    }

    fig, axes = plt.subplots(3, 1, figsize=(8, 8))
    axes[0].plot(f48, db48, lw=0.8)
    axes[0].set_title(f"Silence Clip {silence_id} at 48 kHz (Whine peak at {peak48_hz:.1f} Hz)")
    axes[0].set_xlim(0, 24000); axes[0].set_ylim(-100, -15); axes[0].set_ylabel("Mag (dB)"); axes[0].grid(alpha=0.3)

    axes[1].plot(f8n, db8n, lw=0.9, color="tab:red")
    axes[1].set_title(f"8 kHz WITHOUT Anti-Alias Filter (Aliased whine at {peak8n_hz:.1f} Hz!)")
    axes[1].set_xlim(0, 4000); axes[1].set_ylim(-100, -15); axes[1].set_ylabel("Mag (dB)"); axes[1].grid(alpha=0.3)

    axes[2].plot(f8a, db8a, lw=0.9, color="tab:green")
    axes[2].set_title("8 kHz WITH Anti-Alias Filter (antialias=True) — Whine Removed Before Sampling")
    axes[2].set_xlim(0, 4000); axes[2].set_ylim(-100, -15); axes[2].set_xlabel("Frequency (Hz)"); axes[2].set_ylabel("Mag (dB)"); axes[2].grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig("m2_aliasing_spectra.png", dpi=150)
    plt.close(fig)

    # ------------------------------------------------------------------
    # 2. SQNR for int16 and int8 (word vs silence, varying S)
    # ------------------------------------------------------------------
    word_x = get_clip(TEAM, 0, fs=16000, antialias=True)            # "on"
    sil_x = get_clip(TEAM, silence_id, fs=16000, antialias=True)    # "_silence"
    print(f"\n=== 2. SQNR MEASUREMENTS (16 kHz, antialias=True) ===")
    print(f"Word clip 0 peak |x| = {np.max(np.abs(word_x)):.4f}, Silence clip {silence_id} peak |x| = {np.max(np.abs(sil_x)):.4f}")

    sqnr_rows = []
    configs = [(16, 1.0)] + [(8, s) for s in (1.0, 0.5, 0.25, 0.15, 0.10, 0.05)]
    for bits, S in configs:
        qw = quantise(word_x, bits, S)
        xw_hat = unpack(pack(qw, bits), bits, S)
        sw = sqnr_db(word_x, xw_hat)
        clip_w = float(np.mean(np.abs(word_x) > S) * 100.0)

        qs = quantise(sil_x, bits, S)
        xs_hat = unpack(pack(qs, bits), bits, S)
        ss = sqnr_db(sil_x, xs_hat)
        clip_s = float(np.mean(np.abs(sil_x) > S) * 100.0)

        sqnr_rows.append({
            "bits": bits, "S": S,
            "word_sqnr_db": round(sw, 2), "word_clipped_pct": round(clip_w, 3),
            "silence_sqnr_db": round(ss, 2), "silence_clipped_pct": round(clip_s, 3),
        })
        print(f"int{bits:2d} S={S:4.2f} | Word SQNR={sw:6.2f} dB (clipped={clip_w:5.2f}%) | "
              f"Silence SQNR={ss:6.2f} dB (clipped={clip_s:5.2f}%)")
    results["sqnr"] = sqnr_rows

    i8_rows = [r for r in sqnr_rows if r["bits"] == 8]
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.plot([r["S"] for r in i8_rows], [r["word_sqnr_db"] for r in i8_rows], "o-", label="Word clip (on)")
    ax.plot([r["S"] for r in i8_rows], [r["silence_sqnr_db"] for r in i8_rows], "s-", label="Silence clip")
    ax.axhline(sqnr_rows[0]["word_sqnr_db"], color="tab:blue", ls="--", alpha=0.6,
               label=f"int16 S=1.0 word ({sqnr_rows[0]['word_sqnr_db']:.1f} dB)")
    ax.invert_xaxis()
    ax.set_xlabel("Scale S (decreasing ->)")
    ax.set_ylabel("SQNR (dB)")
    ax.set_title("Mission 2: int8 SQNR vs Scale S (Noise Floor vs Clipping)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig("m2_sqnr_vs_scale.png", dpi=150)
    plt.close(fig)

    # ------------------------------------------------------------------
    # 3. Board SRAM capacity & PSRAM check (before enabling PSRAM in Tools)
    # ------------------------------------------------------------------
    print(f"\n=== 3. BOARD MEMORY TEST ({port}) ===")
    b = Board(port, baud=921600)
    try:
        info = b.info()
        print("Board INFO:", info)
        results["info_before"] = info

        # Binary search largest SRAM buffer that succeeds in runStream(feat=False, store="sram")
        lo, hi = 32000, info["heap_largest"]
        best = 0
        while lo <= hi:
            mid = ((lo + hi) // 2 // 640) * 640  # multiple of 320 samples (640 bytes)
            if mid < lo:
                mid = lo
            try:
                # Test allocation only with 640-byte payload, max_bytes=mid
                r = b.stream(b"\x00" * 640, fs=16000, fmt="i16", feat=False, store="sram", max_bytes=mid, speed=0)
                b.free()
                best = mid
                lo = mid + 640
            except RuntimeError as e:
                hi = mid - 640

        # Stream full 'best' bytes (if heap fragmented slightly, align down to reported largest)
        while best >= 640:
            full_sram_pay = pack(quantise(np.tile(word_x, best // 32000 + 1)[:best // 2], 16, 1.0), 16)
            try:
                r_sram = b.stream(full_sram_pay, fs=16000, fmt="i16", feat=False, store="sram", max_bytes=len(full_sram_pay), speed=0)
                b.free()
                break
            except RuntimeError as e:
                msg = str(e)
                if "largest=" in msg:
                    largest = int(msg.split("largest=")[1].split()[0])
                    best = min(best - 640, (largest // 640) * 640)
                else:
                    best -= 640
        sram_sec = len(full_sram_pay) / 32000.0
        print(f"Max SRAM recording (16 kHz i16): {len(full_sram_pay):,} bytes = {sram_sec:.2f} seconds "
              f"(stored={r_sram['board']['stored']}, store_full={r_sram['board']['store_full']})")
        results["sram_max"] = {
            "max_bytes": len(full_sram_pay),
            "seconds_at_16k_i16": round(sram_sec, 3),
            "store_full": r_sram["board"]["store_full"],
        }

        # Now try PSRAM (expect ERR no psram before Tools -> OPI PSRAM is enabled)
        try:
            b.stream(b"\x00" * 640, fs=16000, fmt="i16", feat=False, store="psram", max_bytes=4608000, speed=0)
            psram_msg = "OK (PSRAM already enabled)"
        except RuntimeError as e:
            psram_msg = str(e)
        print(f"PSRAM attempt before Tools change -> {psram_msg}")
        results["psram_before_tools"] = psram_msg
    finally:
        b.close()

    with open("mission2_partA_results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print("\nSaved mission2_partA_results.json, m2_aliasing_spectra.png, m2_sqnr_vs_scale.png")


def build_all_144_payload(fs: int = 16000, bits: int = 16, S: float = 1.0, antialias: bool = True) -> bytes:
    """Quantise and pack all 144 Team 11 clips into one contiguous payload."""
    clips = clip_list(TEAM)
    chunks = []
    for cid, _lab in clips:
        x = get_clip(TEAM, cid, fs=fs, antialias=antialias)
        chunks.append(pack(quantise(x, bits, S), bits))
    return b"".join(chunks)


def part_b(port: str):
    """Stream all 144 clips to PSRAM and SAVE to Flash (before unplugging)."""
    payload = build_all_144_payload(fs=16000, bits=16, S=1.0, antialias=True)
    expected_crc = zlib.crc32(payload)
    print(f"All 144 clips payload: {len(payload):,} bytes, CRC32 = {expected_crc:08x}")

    b = Board(port, baud=921600)
    try:
        info = b.info()
        print("Board INFO:", info)
        if info["psram_size"] == 0:
            raise RuntimeError("PSRAM is still 0! Set Tools -> PSRAM = OPI PSRAM and re-upload.")
        if info["fs_total"] < len(payload):
            raise RuntimeError(f"LittleFS too small ({info['fs_total']} < {len(payload)})! Change Partition Scheme & Flash Size.")

        print("Streaming 144 clips into PSRAM (speed=0 on USB/COM)...")
        r = b.stream(payload, fs=16000, fmt="i16", feat=False, store="psram",
                     max_bytes=len(payload), speed=0 if "COM10" not in port else 4.0)
        print("Stream board summary:", r["board"])
        psram_crc = b.crc("psram")
        print("PSRAM CRC:", psram_crc)

        print("Saving PSRAM -> Flash (/rec.bin)...")
        save_res = b.save()
        print("SAVE reply:", save_res)
        flash_crc = b.crc("flash")
        print("Flash CRC:", flash_crc)

        out = {
            "payload_bytes": len(payload),
            "expected_crc": f"{expected_crc:08x}",
            "info": info,
            "stream_board": r["board"],
            "psram_crc": psram_crc,
            "save_reply": save_res,
            "flash_crc": flash_crc,
        }
        with open("mission2_partB_results.json", "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
        print("\nNOW physically UNPLUG both USB cables, wait 3 seconds, REPLUG, then run:")
        print(f"  python mission2_storage.py --part C --port {port}")
    finally:
        b.close()


def part_c(port: str):
    """After unplug & replug: check PSRAM wiped, dump Flash and verify CRC."""
    payload = build_all_144_payload(fs=16000, bits=16, S=1.0, antialias=True)
    expected_crc = zlib.crc32(payload)

    b = Board(port, baud=921600)
    try:
        info = b.info()
        print("Board INFO after replug:", info)
        psram_crc = b.crc("psram")
        flash_crc = b.crc("flash")
        print("PSRAM CRC after replug:", psram_crc)
        print("Flash CRC after replug:", flash_crc)
        print("Dumping full recording from Flash...")
        dumped = b.dump("flash")
        dumped_crc = zlib.crc32(dumped)
        match = (len(dumped) == len(payload)) and (dumped_crc == expected_crc)
        print(f"Dumped {len(dumped):,} bytes | dumped_crc={dumped_crc:08x} | expected_crc={expected_crc:08x} | MATCH={match}")
        out = {
            "info_after_replug": info,
            "psram_crc_after_replug": psram_crc,
            "flash_crc_after_replug": flash_crc,
            "dumped_bytes": len(dumped),
            "dumped_crc": f"{dumped_crc:08x}",
            "expected_crc": f"{expected_crc:08x}",
            "match": match,
        }
        with open("mission2_partC_results.json", "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
    finally:
        b.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=["A", "B", "C"], required=True)
    ap.add_argument("--port", default=PORT)
    args = ap.parse_args()
    if args.part == "A":
        part_a(args.port)
    elif args.part == "B":
        part_b(args.port)
    else:
        part_c(args.port)
