"""
mission1_pipe.py -- Mission 1: The pipe (data rate and data type)
Team 11 (GigaChad) -- AI255TBD Edge AI Module 2

Tests COM3 (USB-to-UART bridge) vs COM10 (Native USB CDC) with feat=False, store="none":
  1. Max speed (speed=0) at 115200, 921600, 2000000 baud on both ports
  2. Real-time check (speed=1) for 16 kHz (f32, i16, i8) and 8 kHz (i16, i8)
  3. Effect of samples_per_packet = 8, 64, 320, 1024 (13 bytes framing overhead)
  4. Feature return bandwidth calculation and plots
"""
import json
import time
import numpy as np
import matplotlib.pyplot as plt

from team_audio import get_clip
from board_link import Board

TEAM = 11
COM_PORT = "COM3"   # USB-to-UART bridge (CH343)
USB_PORT = "COM10"  # Native ESP32-S3 USB CDC
BAUDS = [115200, 921600, 2000000]


def pack_samples(x: np.ndarray, fmt: str) -> bytes:
    """Pack float32 [-1, 1] samples into f32, i16, or i8 little-endian bytes."""
    if fmt == "f32":
        return x.astype("<f4").tobytes()
    if fmt == "i16":
        q = np.clip(np.round(x * 32767.0), -32768, 32767)
        return q.astype("<i2").tobytes()
    if fmt == "i8":
        q = np.clip(np.round(x * 127.0), -128, 127)
        return q.astype(np.int8).tobytes()
    raise ValueError(f"Unsupported fmt: {fmt}")


def open_board_any_baud(port: str) -> Board:
    """Connect to port even if COM was left at another baud rate from an earlier run."""
    for try_baud in (921600, 115200, 2000000):
        b = Board(port, baud=try_baud, timeout=1.5)
        try:
            if b.ping():
                if try_baud != 921600:
                    b.set_baud(921600)
                b.ser.timeout = 5.0
                return b
        except TimeoutError:
            pass
        b.close()
    raise RuntimeError(f"Could not talk to board on {port}")


def measure_stream(b: Board, payload: bytes, fs: int, fmt: str, speed: float, spp: int) -> dict:
    """Run one stream with feat=False, store='none' and extract timing/error metrics."""
    r = b.stream(
        payload, fs=fs, fmt=fmt, feat=False, store="none",
        speed=speed, samples_per_packet=spp,
    )
    bd = r["board"] or {}
    board_ms = bd.get("ms", 0)
    board_s = board_ms / 1000.0 if board_ms > 0 else float("nan")
    return {
        "bytes_sent": r["bytes_sent"],
        "audio_seconds": r["audio_seconds"],
        "send_seconds": round(r["send_seconds"], 4),
        "board_ms": board_ms,
        "laptop_Bps": round(r["bytes_sent"] / r["send_seconds"], 1) if r["send_seconds"] > 0 else 0.0,
        "board_Bps": round(r["bytes_sent"] / board_s, 1) if board_ms > 0 else 0.0,
        "frames_ok": bd.get("frames_ok", -1),
        "bad_crc": bd.get("bad_crc", -1),
        "seq_gaps": bd.get("seq_gaps", -1),
        "uart_errors": bd.get("uart_errors", -1),
        "why": bd.get("why", ""),
    }


def main():
    clip16 = get_clip(TEAM, 0, fs=16000, antialias=True)
    clip8 = get_clip(TEAM, 0, fs=8000, antialias=True)

    # 3 seconds of 16 kHz i16 (96,000 bytes) for speed=0 measurements
    pay_3s_16k_i16 = pack_samples(np.tile(clip16, 3), "i16")

    results = {"team": TEAM, "com_port": COM_PORT, "usb_port": USB_PORT}

    # ------------------------------------------------------------------
    # 1. Speed vs Baud (speed=0) on COM3 and COM10
    # ------------------------------------------------------------------
    print("\n=== 1. SPEED=0 THROUGHPUT (COM vs USB) ===")
    baud_rows = []
    for label, port in [("COM", COM_PORT), ("USB", USB_PORT)]:
        b = open_board_any_baud(port)
        try:
            # Warm-up 0.5 s stream (first run can be slower)
            _ = measure_stream(b, pack_samples(clip16[:8000], "i16"), 16000, "i16", speed=0, spp=320)
            for baud in BAUDS:
                b.set_baud(baud)
                time.sleep(0.05)
                m = measure_stream(b, pay_3s_16k_i16, 16000, "i16", speed=0, spp=320)
                m.update({"port_type": label, "port": port, "baud": baud})
                baud_rows.append(m)
                print(
                    f"{label:3s} ({port}) baud={baud:7d} | "
                    f"laptop={m['laptop_Bps']:9.1f} B/s | board={m['board_Bps']:9.1f} B/s | "
                    f"ms={m['board_ms']:5d} | bad_crc={m['bad_crc']} gaps={m['seq_gaps']} uart_err={m['uart_errors']}"
                )
        finally:
            if label == "COM":
                try:
                    b.set_baud(921600)
                except Exception:
                    pass
            b.close()
    results["speed_vs_baud"] = baud_rows

    # ------------------------------------------------------------------
    # 2. Real-Time Table (speed=1.0)
    # ------------------------------------------------------------------
    print("\n=== 2. REAL-TIME TABLE (speed=1.0, 2 s per test) ===")
    rt_configs = [
        (16000, "f32", pack_samples(np.tile(clip16, 2), "f32"), 64000),
        (16000, "i16", pack_samples(np.tile(clip16, 2), "i16"), 32000),
        (16000, "i8",  pack_samples(np.tile(clip16, 2), "i8"),  16000),
        (8000,  "i16", pack_samples(np.tile(clip8, 2),  "i16"), 16000),
        (8000,  "i8",  pack_samples(np.tile(clip8, 2),  "i8"),   8000),
    ]
    rt_rows = []
    targets = [("COM", COM_PORT, 115200), ("COM", COM_PORT, 921600), ("COM", COM_PORT, 2000000), ("USB", USB_PORT, 921600)]
    for label, port, baud in targets:
        b = open_board_any_baud(port)
        try:
            if label == "COM":
                b.set_baud(baud)
            for fs, fmt, pay, req_bps in rt_configs:
                spp = 320 if fs == 16000 else 160
                m = measure_stream(b, pay, fs, fmt, speed=1.0, spp=spp)
                # Real-time passes if no errors/drops AND stream didn't lag behind audio_seconds
                kept_up = (
                    m["bad_crc"] == 0
                    and m["seq_gaps"] == 0
                    and m["uart_errors"] == 0
                    and m["send_seconds"] <= m["audio_seconds"] + 0.25
                    and (m["board_ms"] / 1000.0) <= m["audio_seconds"] + 0.25
                )
                m.update({"port_type": label, "port": port, "baud": baud, "fs": fs, "fmt": fmt, "req_Bps": req_bps, "realtime_ok": kept_up})
                rt_rows.append(m)
                status = "PASS" if kept_up else "FAIL"
                print(
                    f"{label:3s} baud={baud:7d} | {fs:5d} Hz {fmt:3s} ({req_bps:5d} B/s) -> {status} | "
                    f"send={m['send_seconds']:.2f}s board={m['board_ms']}ms "
                    f"crc={m['bad_crc']} gap={m['seq_gaps']} uerr={m['uart_errors']}"
                )
        finally:
            if label == "COM":
                try:
                    b.set_baud(921600)
                except Exception:
                    pass
            b.close()
    results["realtime_table"] = rt_rows

    # ------------------------------------------------------------------
    # 3. Packet Size Effect (samples_per_packet = 8, 64, 320, 1024)
    # ------------------------------------------------------------------
    print("\n=== 3. PACKET SIZE EFFECT (16 kHz i16, speed=0) ===")
    spp_list = [8, 64, 320, 1024]
    spp_rows = []
    # 2 seconds of 16 kHz i16 (64,000 bytes)
    pay_2s_16k_i16 = pack_samples(np.tile(clip16, 2), "i16")
    for label, port, baud in [("COM", COM_PORT, 921600), ("USB", USB_PORT, 921600)]:
        b = open_board_any_baud(port)
        try:
            _ = measure_stream(b, pack_samples(clip16[:8000], "i16"), 16000, "i16", speed=0, spp=320)
            for spp in spp_list:
                m = measure_stream(b, pay_2s_16k_i16, 16000, "i16", speed=0, spp=spp)
                pay_bytes = spp * 2
                wire_eff = pay_bytes / (pay_bytes + 13)
                m.update({"port_type": label, "port": port, "baud": baud, "spp": spp, "wire_efficiency": round(wire_eff, 4)})
                spp_rows.append(m)
                print(
                    f"{label:3s} spp={spp:4d} (eff={wire_eff*100:5.1f}%) | "
                    f"laptop={m['laptop_Bps']:9.1f} B/s | board={m['board_Bps']:9.1f} B/s | ms={m['board_ms']}"
                )
        finally:
            b.close()
    results["packet_size"] = spp_rows

    # ------------------------------------------------------------------
    # 4. Feature Return Bandwidth Calculation
    # ------------------------------------------------------------------
    # Frame = 9B header + 4B CRC + 8B (first_sample, compute_us) + 4 * out_dim B
    frame_bytes_40mel = 13 + 8 + 4 * 40
    fps_cont = 16000 / 320  # 50 frames/sec continuous at hop=320
    ret_bps_cont = fps_cont * frame_bytes_40mel
    results["return_bandwidth"] = {
        "frame_bytes_40mel": frame_bytes_40mel,
        "frames_per_sec_continuous": fps_cont,
        "bytes_per_sec_continuous": ret_bps_cont,
    }
    print(f"\n=== 4. RETURN BANDWIDTH (40 log-mels, hop=320 @ 16 kHz) ===")
    print(f"Per 'F' frame = 13 (wire) + 8 (meta) + 160 (40*f32) = {frame_bytes_40mel} bytes")
    print(f"At 50 frames/s continuous = {ret_bps_cont:.0f} bytes/s")

    with open("mission1_results.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    # ------------------------------------------------------------------
    # Plots
    # ------------------------------------------------------------------
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for label, marker in [("COM", "o"), ("USB", "s")]:
        sub = [r for r in baud_rows if r["port_type"] == label]
        xs = [r["baud"] for r in sub]
        ys_board = [r["board_Bps"] / 1000.0 for r in sub]
        ys_lap = [r["laptop_Bps"] / 1000.0 for r in sub]
        ax.plot(xs, ys_board, marker=marker, linewidth=2, label=f"{label} ({sub[0]['port']}) - board measured")
        ax.plot(xs, ys_lap, marker=marker, linestyle="--", alpha=0.65, label=f"{label} ({sub[0]['port']}) - laptop write()")
    ax.plot(BAUDS, [b / 10.0 / 1000.0 for b in BAUDS], "k:", label="Theoretical UART max (baud / 10)")
    ax.axhline(64.0, color="gray", linestyle="-.", alpha=0.6, label="16 kHz f32 (64 KB/s)")
    ax.axhline(32.0, color="brown", linestyle="-.", alpha=0.6, label="16 kHz i16 (32 KB/s)")
    ax.set_xscale("log")
    ax.set_xticks(BAUDS)
    ax.set_xticklabels(["115,200", "921,600", "2,000,000"])
    ax.set_xlabel("Configured Baud Rate")
    ax.set_ylabel("Throughput (KB/s, 1000 B/s)")
    ax.set_title("Mission 1: Throughput vs Baud Rate (COM3 UART vs COM10 USB)")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig("m1_speed_vs_baud.png", dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4.5))
    for label, marker in [("COM", "o"), ("USB", "s")]:
        sub = [r for r in spp_rows if r["port_type"] == label]
        xs = [r["spp"] for r in sub]
        ys = [r["board_Bps"] / 1000.0 for r in sub]
        ax.plot(xs, ys, marker=marker, linewidth=2, label=f"{label} ({sub[0]['port']}) - board measured")
    ax.set_xscale("log", base=2)
    ax.set_xticks(spp_list)
    ax.set_xticklabels([str(s) for s in spp_list])
    ax.set_xlabel("samples_per_packet (16 kHz int16, +13 B overhead/packet)")
    ax.set_ylabel("Effective Audio Throughput (KB/s)")
    ax.set_title("Mission 1: Effect of Packet Size on Throughput (speed=0)")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend(fontsize=9)
    fig.tight_layout()
    fig.savefig("m1_packet_size.png", dpi=150)
    plt.close(fig)

    print("\nSaved mission1_results.json, m1_speed_vs_baud.png, m1_packet_size.png")


if __name__ == "__main__":
    main()
