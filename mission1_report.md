# Mission 1 Record: The Pipe (Data Rate and Data Type)

**Team:** 11 (`GigaChad`) — LALAN P, DHANUSH K M, LIKHITH RAJ, MANISH SHANMUKHAGOUDA HIREGOUDAR  
**Role Log (Mission 1):** Rotate across Builder, Measurer, Skeptic, Scribe (fill in who held which role).  
**Ports:** `COM3` = USB-to-UART bridge (`USB-Enhanced-SERIAL CH343`), `COM10` = Native USB CDC (`USB Serial Device`).

---

## 1. Aim
Measure the true byte throughput between the laptop (Python) and the ESP32-S3-N16R8 across both USB-C ports (`COM3` UART bridge and `COM10` native USB CDC), evaluate the impact of data format (`f32`, `i16`, `i8`), baud rate (`115200`, `921600`, `2000000`), and packet size (`samples_per_packet`), and calculate the return feature bandwidth.

## 2. Background
- Audio bandwidth is $\text{fs} \times \text{bytes per sample}$.
- A UART frame transmits 10 bits per byte (1 start bit, 8 data bits, 1 stop bit), giving a theoretical ceiling of $\text{baud}/10$ bytes/s.
- Each binary packet on the wire (`board_link.py` -> `doorbell_board_starter.ino`) adds **13 bytes** of framing overhead (`2` magic + `1` type + `4` seq + `2` len + `4` CRC-32).
- `COM3` passes through an external CH343 USB-to-UART bridge chip; `COM10` connects directly to the ESP32-S3's built-in USB Full-Speed (12 Mbps) CDC peripheral.

## 3. Prediction
- **16 kHz audio rates:** `f32` = **64,000 B/s**, `i16` = **32,000 B/s**, `i8` = **16,000 B/s**.
- **8 kHz audio rates:** `i16` = **16,000 B/s**, `i8` = **8,000 B/s**.
- **115,200 baud UART ceiling:** $115200 / 10 = \mathbf{11,520\text{ B/s}}$ -> will FAIL every 16 kHz format and 8 kHz `i16`, and PASS only 8 kHz `i8` (8,000 B/s).
- **921,600 baud UART ceiling:** **92,160 B/s** -> sufficient for all five formats including 16 kHz `f32` (64,000 B/s).
- **Native USB (`COM10`):** Should ignore the baud rate setting and exceed UART speeds, though `pyserial`'s `write()` may return into OS buffers before the board finishes receiving.
- **Small packets (`samples_per_packet = 8`):** 16 B payload + 13 B overhead = **55.2%** wire efficiency -> large throughput drop.
- **Return features (40 log-mels, `fs=16000`, `win=480`, `hop=320`):** $13 + 8 + 4\times 40 = 181\text{ B/frame}$ at $50\text{ frames/s} = \mathbf{9,050\text{ B/s}}$.

## 4. Method
Ran `mission1_pipe.py` with `feat=False, store="none"` using Team 11 clip 0 (`team_audio.get_clip(11, 0, ...)`):
1. Warm-up 0.5 s stream, then 3 s of 16 kHz `i16` (96,000 B) at `speed=0` across `115200`, `921600`, and `2000000` baud on `COM3` and `COM10`.
2. Real-time check (`speed=1.0`, 2 s per case) for 16 kHz (`f32`, `i16`, `i8`) and 8 kHz (`i16`, `i8`) on `COM3` (115200, 921600, 2000000) and `COM10`.
3. Packet size sweep (`samples_per_packet = 8, 64, 320, 1024`) on 2 s of 16 kHz `i16` at `speed=0`.

## 5. Observations

### A. Max Throughput (`speed=0`, 96,000 B payload)
| Port | Baud | Laptop `write()` (B/s) | Board Measured (B/s) | Board Time (ms) | `bad_crc` | `seq_gaps` | `uart_errors` |
|---|---|---|---|---|---|---|---|
| `COM3` (COM) | 115,200 | 11,341.5 | 11,351.5 | 8,457 | 0 | 0 | 0 |
| `COM3` (COM) | 921,600 | 90,698.9 | 90,823.1 | 1,057 | 0 | 0 | 0 |
| `COM3` (COM) | 2,000,000 | 191,172.1 | 191,616.8 | 501 | 0 | 0 | 0 |
| `COM10` (USB) | 115,200 | 421,130.9 | 294,478.5 | 326 | 29 | 81 | 0 |
| `COM10` (USB) | 921,600 | 422,924.4 | 295,384.6 | 325 | 30 | 82 | 0 |
| `COM10` (USB) | 2,000,000 | 418,524.2 | 384,000.0 | 250 | 28 | 0 | 0 |

See `m1_speed_vs_baud.png`.

### B. Real-Time Table (`speed=1.0`, 2 s clips)
| Stream Setting | Required B/s | `COM3` 115,200 | `COM3` 921,600 | `COM3` 2,000,000 | `COM10` (USB) |
|---|---|---|---|---|---|
| 16 kHz `f32` | 64,000 | FAIL (11.19 s) | PASS (2.01 s) | PASS (2.01 s) | PASS (2.00 s) |
| 16 kHz `i16` | 32,000 | FAIL (5.66 s) | PASS (2.01 s) | PASS (2.00 s) | PASS (2.00 s) |
| 16 kHz `i8` | 16,000 | FAIL (2.90 s) | PASS (2.00 s) | PASS (2.00 s) | PASS (2.00 s) |
| 8 kHz `i16` | 16,000 | FAIL (2.90 s) | PASS (2.00 s) | PASS (2.00 s) | PASS (2.00 s) |
| 8 kHz `i8` | 8,000 | PASS (2.01 s) | PASS (2.00 s) | PASS (2.00 s) | PASS (2.00 s) |

All PASS rows recorded `bad_crc=0`, `seq_gaps=0`, `uart_errors=0`.

### C. Packet Size Sweep (`16 kHz i16`, `speed=0`, 64,000 B)
| `samples_per_packet` | Wire Efficiency | `COM3` (921,600) Board B/s | `COM10` (USB) Board B/s |
|---|---|---|---|
| 8 | 55.2% | 51,077.4 | 75,829.4 |
| 64 | 90.8% | 84,099.9 | 200,000.0 |
| 320 | 98.0% | 90,780.1 | 250,000.0 |
| 1024 | 99.4% | 92,086.3 | 324,873.1 |

See `m1_packet_size.png`.

### D. Return Feature Bandwidth
- Frame size: `13` (wire header+CRC) + `8` (`first_sample` + `compute_us`) + `4 * 40` (`float32[40]`) = **181 bytes/frame**.
- Continuous 16 kHz rate (`hop=320`, 50 frames/s): **9,050 B/s** (49 frames in a single 1 s clip = 8,869 B/s).

## 6. Analysis
- **`COM3` vs `COM10`:** `COM3` closely follows `baud / 10 * 0.98` (with 2% lost to framing overhead) because it is physically clocked by the CH343 UART bridge. `COM10` ignores the baud rate completely (~420 KB/s laptop write speed across all 3 bauds) because USB CDC runs over USB 2.0 Full-Speed packets without UART bit timing.
- **Laptop vs Board Speed & Drops on `COM10`:** On `COM10` at `speed=0`, `laptop_Bps` (~420 KB/s) was significantly higher than `board_Bps` (294–384 KB/s) because `ser.write()` buffers data in the OS USB stack and returns early. Unthrottled `speed=0` bursts over USB CDC overflowed the board's receive path before the main loop drained it, producing 28–30 CRC errors and up to 82 sequence gaps; at paced `speed=1.0`, `COM10` had zero errors.
- **Packet Size:** Small packets (`spp=8`) waste 44.8% of bytes on framing headers/CRCs and add high per-packet software/USB transfer overhead, cutting `COM3` to 51 KB/s and `COM10` to 75.8 KB/s.

## 7. What we learnt
- Real UART throughput is bounded by `baud / 10` minus framing overhead, while USB CDC speed is independent of baud rate.
- High peak USB speed (`speed=0`) can silently drop bytes on the receiver if unpaced, whereas `COM3` at 921,600 or 2,000,000 baud and `COM10` at `speed=1.0` both carry 16 kHz `f32`/`i16`/`i8` cleanly.
- Choosing `samples_per_packet >= 320` keeps framing overhead at 2% or less.

## 8. LLM Log (Mission 1)
1. **Pre-Mission 1 Question:** *"How many bytes per second can you send to an ESP32-S3 over USB?"*
   - **LLM Answer Summary:** Native USB CDC on ESP32-S3 uses USB 2.0 Full-Speed (12 Mbps theoretical), typically yielding ~400–800 KB/s in practice depending on packet size and host/firmware buffering, while the USB-to-UART bridge (`COM`) is limited by its baud rate (`baud / 10` B/s).
   - **Board Verification:** Confirmed on hardware — `COM3` measured 11.35 KB/s (115,200), 90.8 KB/s (921,600), and 191.6 KB/s (2,000,000); `COM10` ignored baud rate and reached ~294–384 KB/s (and ~420 KB/s host write) at `spp=320`, though unthrottled `speed=0` caused RX drops (`bad_crc=28..30`).
2. **Debugging & Tooling Notes:**
   - Used LLM to diagnose PowerShell `<COM_PORT>` parser error (`<` redirection operator) and identify `COM3` (CH343 UART) vs `COM10` (native USB CDC) and verify `board_link.py` baud-reset behavior (`set_baud(921600)`).
