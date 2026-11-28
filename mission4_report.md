# Mission 4 Record: Nothing Lost (Loss Accounting, Labelled Dataset, Data Card)

**Team:** 11 (`GigaChad`) — LALAN P, DHANUSH K M, LIKHITH RAJ, MANISH SHANMUKHAGOUDA HIREGOUDAR  
**Role Log (Mission 4):** Rotate across Builder, Measurer, Skeptic, Scribe (fill in who held which role).  

---

## 1. Aim
Account for every packet, sample, and feature frame across all 144 clips; prove that sequence numbers + CRC catch lost/damaged packets; fix `first_sample` alignment in firmware so packet drops never shift downstream labels; find the maximum zero-loss speed on `COM3` and `COM10`; and produce a labelled dataset (`team_11_dataset.npz`) with a Data Card.

## 2. Background
- A sequence number (`seq`) detects missing/out-of-order packets (`seq_gaps`), while CRC-32 (`bad_crc`) detects corrupted payloads inside received packets.
- In the starter sketch, `first_sample` used `st.samples` (only *received* samples), causing every frame after a dropped packet to shift earlier by the lost packet's sample count and misalign clip labels.

## 3. Prediction
For all 144 clips (`fs = 16000 Hz`, `i16`, `win = 480`, `hop = 320`, `samples_per_packet = 320`):
- **Samples:** $144 \times 16,000 = \mathbf{2,304,000}$ (`4,608,000` bytes).
- **Packets:** $2,304,000 / 320 = \mathbf{7,200}$ data packets + `1` END = **`7,201` `frames_ok`**.
- **Feature frames:** $1 + (2,304,000 - 480) / 320 = \mathbf{7,199}$ frames (`143` of which straddle adjacent 1 s clip boundaries, leaving $144 \times 49 = \mathbf{7,056}$ pure single-clip frames).
- **With `skip=(10, 11, 200)` (before fix):** `seq_gaps = 3`, `samples = 159,040` (on 10 s test), and `first_sample` at the end will shift by $-3 \times 320 = \mathbf{-960\text{ samples}}$.

## 4. Method
1. Ran `mission4_accounting.py --stage check` before modifying `.ino`: tested `skip=(10, 11, 200)` on 10 s and swept speeds on `COM3` (921,600 & 2,000,000 baud) and `COM10` (`speed = 1..8, 0`).
2. Updated `doorbell_board_starter.ino`: separated `st.samples` (received count) from `st.samplePos` (true timeline), advancing `st.samplePos += gap * st.pktSamples` and resetting `fcount = 0` on sequence gaps.
3. Re-uploaded and ran `mission4_accounting.py --stage final`: streamed all 144 clips at `speed=1.0` (`COM3`, `921,600` baud, `store="psram"`), re-ran `skip=(10, 11, 200)`, dropped the 143 straddling frames, and saved `team_11_dataset.npz` + `data_card.md`.

## 5. Observations

### A. Full 144-Clip Stream (`speed=1.0`, `COM3` @ 921,600)
- `packets_sent = 7,200`, `board["frames_ok"] = 7,201`, `seq_gaps = 0`, `bad_crc = 0`, `dup = 0`, `uart_errors = 0`.
- `samples = 2,304,000`, `stored = 4,608,000`, `store_full = 0`.
- `expected_features = 7,199`, `received = 7,199`, `lost_features = 0`, `bad_crc_back = 0`.
- `avg_us = 569`, `max_us = 623`, `ms = 143,991` (143.99 s).

### B. `skip=(10, 11, 200)` Proof (10 s stream = 500 data packets)
| Stage | `packets_sent` | `frames_ok` | `seq_gaps` | `samples` | Last `first_sample` | Shift vs True (`159,360`) |
|---|---|---|---|---|---|---|
| **Before fix** | 497 | 498 | 3 | 159,040 | 158,400 | **-960 samples** (-60 ms) |
| **After fix** | 497 | 498 | 3 | 159,040 | **159,360** | **0 samples** (0 ms) |

### C. Fastest Zero-Loss Setting Per Port (5 s, `feat=1`, `i16`)
- **`COM3` (UART):** Zero-loss up to **`speed = 0`** at both `921,600` (`1,765 ms`, ~2.8x real time) and **`2,000,000` baud (`861 ms`, ~5.8x real time)** (`lost=0, crc=0, gaps=0, uerr=0`).
- **`COM10` (USB):** Zero-loss up to **`speed = 6.0`** (`913 ms`, ~5.5x real time). At **`speed = 7.0`**, RX overflow begins (`lost=76, crc=38, gaps=76`).

### D. Labelled Dataset (`team_11_dataset.npz`)
- `7,199` received -> `143` straddling frames dropped -> **`7,056` pure frames** (`1,176` per class across `on, off, stop, go, _unknown, _silence`).

## 6. Analysis
- Dropping the 143 straddling frames (`320` samples in clip $c$, `160` in clip $c+1$) ensures every frame's label is 100% pure without cross-word leakage between adjacent clips.
- Advancing `samplePos` by `gap * pktSamples` and clearing the partial window (`fcount = 0`) ensures missing packets never shift downstream timestamps or corrupt a frame by stitching across a gap, while keeping `st.samples` honest about actually received samples.

## 7. What we learnt
- Exact end-to-end accounting across both uplink and downlink catches both wire corruption (`bad_crc`) and dropped frames (`seq_gaps`).
- `COM3` at 2,000,000 baud with hardware UART pacing sustained ~5.8x real time with zero loss, whereas `COM10` USB CDC overflowed past `speed=6.0`.

## 8. LLM Log (Mission 4)
1. **Firmware Timeline Design:** Evaluated whether to zero-pad missing packets into `pushSamples()` vs advancing `st.samplePos` and resetting `fcount = 0`. Chose `st.samplePos` + `fcount = 0` so `st.samples` accurately reports actually received samples (`159,040` instead of fabricating `160,000`) while locking post-gap `first_sample` to `159,360` (`0` shift).
