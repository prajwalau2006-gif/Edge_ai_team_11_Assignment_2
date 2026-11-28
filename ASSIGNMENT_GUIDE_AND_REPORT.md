# Complete Assignment Draft, Technical Report & Step-by-Step Runbook
**AI255TBD Edge AI — Module 2: "The Doorbell's Ears" | Team 11 (`GigaChad`)**

**Team Members (`TEAMS.csv`):** LALAN P · DHANUSH K M · LIKHITH RAJ · MANISH SHANMUKHAGOUDA HIREGOUDAR  
**Team Audio Room Signature (`team_audio.py`, `team=11`):**
- Regulator whine frequency: **6739.84 Hz** (`whine_amp = 0.0535`)
- Mains hum: **50.0 Hz** (`amp = 0.01`)
- Background Gaussian room noise std: **0.00748**
- Total clips: **144 one-second clips** (`24` each of `on`, `off`, `stop`, `go`, `_unknown`, `_silence`)

---

## 1. Complete Summary of What We Did & What Happened (Issues & Fixes)

This section documents every real problem encountered during hardware bring-up and Missions 1–5, why it occurred, and how we solved it.

### Hardware & Arduino IDE Setup
- **Board identified:** `ESP32-S3-N16R8` (`N16` = 16 MB Flash, `R8` = 8 MB Octal/OPI PSRAM) with two USB-C ports (`COM` UART bridge on `COM3` via `CH343`, and `USB` native USB-CDC on `COM10`).
- **Port Orientation (Front view, RF shield up, USB ports at bottom):** Left = `USB`, Right = `COM` (UART bridge chip visible just above it). Back view is mirrored (Left = `COM`, Right = `USB`).
- **Issue 1 — Wrong Arduino Board Selected:** Arduino IDE initially had `Board: "ESP32 Dev Module"` instead of **`ESP32S3 Dev Module`**, hiding ESP32-S3 options (`USB CDC On Boot`, `OPI PSRAM`).
  - *Fix:* Selected `esp32` by Espressif Systems (`v3.3.12`) -> **`ESP32S3 Dev Module`** and enabled **`USB CDC On Boot: Enabled`**.
- **Issue 2 — PowerShell `<COM_PORT>` Parser Error:** Running `python board_link.py --port <COM_PORT> info` failed in PowerShell because `<` is a redirection operator.
  - *Fix:* Substituted actual port names (`COM3` and `COM10`).

### Mission 1 — The Pipe (`COM3` UART vs `COM10` Native USB)
- **What we did:** Created `mission1_pipe.py` to test `speed=0` across `115200`, `921600`, `2000000` baud, real-time `speed=1` across 5 format/rate combinations, packet-size sweep (`8, 64, 320, 1024`), and feature return bandwidth.
- **Findings:**
  - `COM3` (CH343 UART) tracked `baud / 10 * 0.98` cleanly with **0 errors**: **11,351.5 B/s** (`115,200`), **90,823.1 B/s** (`921,600`), **191,616.8 B/s** (`2,000,000`).
  - `COM10` (USB CDC) ignored baud rate (~420 KB/s host `write()`), and `pyserial`'s `write()` returned early into OS buffers before the board finished draining bytes—at unthrottled `speed=0`, `COM10` overflowed its RX path (`bad_crc = 28..30`, `seq_gaps = 0..82`).
  - At `speed=1.0`, `115,200` baud failed all 16 kHz formats and 8 kHz `i16` (passing only `8 kHz i8`), while `COM3 >= 921,600` and `COM10` passed all 5 formats with zero loss.
  - Tiny packets (`samples_per_packet=8`) dropped wire efficiency to **55.2%** (13 B overhead per 16 B payload), cutting throughput to `51.1 KB/s` (`COM3`) and `75.8 KB/s` (`COM10`).
  - Return feature rate (`40` log-mels, `hop=320 @ 16 kHz`): `13 + 8 + 160 = 181 B/frame × 50 fps = 9,050 B/s`.

### Mission 2 — Sampling, Quantisation & Non-Volatile Storage
- **What we did:** Implemented `quantise()`, `pack()`, `unpack()`, spectrum plots (`m2_aliasing_spectra.png`), SQNR sweeps (`m2_sqnr_vs_scale.png`), SRAM/PSRAM capacity probes, and `cmdSave()` in `doorbell_board_starter.ino`.
- **Findings & Issues:**
  - **Aliasing caught:** Team 11's **6740 Hz** whine aliased at 8 kHz without anti-aliasing (`antialias=False`) to $|8000 - 6740| = \mathbf{1260\text{ Hz}}$ (`-25.6 dB`). With `antialias=True`, the whine was attenuated to `-72.3 dB` *before* downsampling.
  - **SQNR:** `int16 S=1.0` gave **75.39 dB** (word) / **72.85 dB** (silence) with `0%` clipping. `int8 S=1.0` gave `27.14 dB` (word) / `24.56 dB` (silence); shrinking `S` to `0.10` improved silence to `44.61 dB` but clipped speech (`3.41%` clipped, word SQNR crashed to `9.89 dB`).
  - **Issue 3 — SRAM Fragmentation:** Binary search found 161,280 B initially, then hit `ERR alloc sram want=161280 largest=151540` due to `feat.begin()` heap fragmentation. Largest contiguous SRAM recording = **138,880 B = 4.34 seconds** at 16 kHz `i16`.
  - **Issue 4 — `ERR no psram`:** PSRAM refused until we set `Flash Size: 16MB (128Mb)` and `PSRAM: OPI PSRAM` (matching `N16R8`).
  - **Issue 5 — `ESP SR 16M` Upload Error (`srmodels.bin` missing):** Built-in `ESP SR 16M` failed during `esptool` because its `boards.txt` entry expects `srmodels.bin`, while `16M FATFS` schemes don't provide a `spiffs` partition for LittleFS.
    - *Fix:* Added `doorbell_board_starter/partitions.csv` (`2 MB App` + `13.87 MB spiffs` = `14,548,992 B` LittleFS), verified with `gen_esp32part.exe`, and selected `Partition Scheme: Custom`.
  - **Power-cut test:** Streamed all 144 clips (**4,608,000 B**, `CRC32 = 4cabcf6d`), ran `SAVE` (`10.23 s`), unplugged both cables for 3 s, replugged: `crc("psram")` was `n=0` (wiped), while `dump("flash")` returned all **4,608,000 B** with **`CRC32 = 4cabcf6d` (`MATCH = True`)**.

### Mission 3 — On-Board Features & FFT Optimization
- **What we did:** Implemented `features_numpy()`, plotted all 6 classes (`m3_logmel_classes.png`), benchmarked starter `dft()`, then rewrote `features.h` with precomputed twiddle tables, bit-reversal, iterative radix-2 FFT, and sparse mel bounds.
- **Findings:**
  - Starter `dft()` took **1,863,426 us (~1.86 s) per frame** on `COM10` and **1,860,076 us** on `COM3` (93x slower than the `20,000 us` budget), returning only 16/499 frames before timeout (`lag_last = 29.56 s`).
  - Optimized `features.h` ran in **`568.0 us` avg / `621 us` max** (**3,281x faster**, **2.8% CPU**) with **`0.000099 dB`** max difference vs NumPy.
  - Speed sweep (`feat=0` vs `feat=1`) proved the **pipe** (not compute) is now the bottleneck (`COM3` zero-loss up to `speed=0` at `3529 ms`; `COM10` overflows at `speed >= 8`).
  - `win=25 ms (400), hop=10 ms (160), 13 MFCCs`: **998/998** frames, `588.9 us` avg (<6% of 10 ms budget), `0.000092 dB` max error, `7,300 B/s` return rate.

### Mission 4 — Loss Accounting, Gap Fix & Dataset
- **What we did:** Tested `skip=(10, 11, 200)` before/after firmware fix, searched max zero-loss speeds on `COM3` and `COM10`, streamed all 144 clips at `speed=1.0`, and built `team_11_dataset.npz` + `data_card.md`.
- **Findings & Fix:**
  - **Issue 6 — `first_sample` Shift on Dropped Packets:** Before fixing, `skip=(10, 11, 200)` caused `last first_sample = 158,400` instead of `159,360` (**`-960` sample shift**), misaligning downstream labels.
    - *Fix:* Added `st.samplePos` in `doorbell_board_starter.ino` to advance by `gap * st.pktSamples` and reset `fcount = 0` on sequence gaps, keeping `st.samples` honest (`159,040`) while locking `last first_sample` to **`159,360` (`shift = 0`)**.
  - **Zero-loss ceilings:** `COM3` zero-loss up to `speed=0` at `2,000,000` baud (`861 ms` for 5 s, ~5.8x real time); `COM10` zero-loss up to `speed=6.0`, dropping at `speed=7.0` (`lost=76, crc=38`).
  - **Full 144-clip stream (`speed=1.0`):** `7,200` data packets (`7,201 frames_ok`), `0` errors/gaps, `7,199` received -> dropped `143` cross-clip straddling frames -> **`7,056` pure frames** (`1,176` per class).

### Mission 5 — Laptop vs Board Domain Shift & Classifier
- **Results across all 144 clips:**
  - `16 kHz i16 S=1.0`: **0.0043 dB mean** / `0.135 dB` max vs original float32 laptop (`0.00021 dB` vs quantised NumPy). Nearest-centroid test accuracy = **77.1% (37/48)** — identical to laptop!
  - `16 kHz i8 S=1.0`: `1.305 dB` mean / `15.51 dB` max (quantisation floor lifts band 39 & `_silence`) -> **64.6% (31/48)**.
  - `16 kHz i8 S=0.25`: `1.059 dB` mean / `34.42 dB` max (clipping distorts spoken words) -> **50.0% (24/48)**.
  - `8 kHz i16 no-AA` vs `8 kHz AA`: `8.078 dB` mean / `49.62 dB` max (mel band 21 = `+33.48 dB` from aliased 1260 Hz whine) -> collapses from `62.5%` to **16.7% (8/48)** (random chance).

---

## 2. Exact Arduino IDE Setup (Tools Menu)

Always configure **Arduino IDE 2.3.10** with **esp32 by Espressif Systems (v3.x)** (`3.3.12` used) before uploading `doorbell_board_starter/doorbell_board_starter.ino`:
- **Board:** `ESP32S3 Dev Module`
- **USB CDC On Boot:** `Enabled`
- **CPU Frequency:** `240MHz (WiFi)`
- **Flash Mode:** `QIO 80MHz`
- **Flash Size:** `16MB (128Mb)`
- **PSRAM:** `OPI PSRAM`
- **Partition Scheme:** `Custom` *(uses `doorbell_board_starter/partitions.csv`)*
- **Upload Mode:** `UART0 / Hardware CDC`
- **Upload Speed:** `921600`
- **USB Mode:** `Hardware CDC and JTAG`
- **Port:** Select the CH343 UART port (`COM3` on our laptop). **Close Arduino IDE after uploading** so Python can open the COM port.

---

## 3. Step-by-Step Instructions to Run Using the GitHub Repository

```powershell
# 1. Clone the repository and enter the folder
git clone https://github.com/prajwalau2006-gif/Edge_ai_team_11_Assignment_2.git
cd Edge_ai_team_11_Assignment_2

# 2. Install required Python libraries (Python 3.10+)
pip install numpy pyserial matplotlib reportlab pymupdf

# 3. Plug in both USB-C cables (COM + USB) and find your port numbers
python board_link.py ports
# Example output: COM3 (CH343 UART = COM), COM10 (USB Serial Device = USB)

# 4. Flash doorbell_board_starter/doorbell_board_starter.ino using Arduino IDE (Section 2 settings), then close Arduino IDE!

# 5. Verify both ports respond
python board_link.py --port COM3 info
python board_link.py --port COM10 info

# 6. Generate Team 11 preview audio
python team_audio.py 11

# 7. Run Missions 1 to 5 in order (update COM3/COM10 inside scripts if your port numbers differ)
python mission1_pipe.py
python mission2_storage.py --part A --port COM3
python mission2_storage.py --part B --port COM3
# Unplug BOTH USB cables for 3 seconds, replug, then run:
python mission2_storage.py --part C --port COM3

python mission3_features.py --stage fast
python mission4_accounting.py --stage final
python mission5_domain_shift.py

# 8. Rebuild PDF report + team_11_module2/ + team_11_module2.zip anytime
python build_submission.py
```

---

## 4. Step-by-Step Instructions to Run Using the Zip Files

We provide **two** zip files:
1. **`Edge_ai_team_11_Assignment_2_Complete.zip`** — Complete shareable archive for teammates/friends (contains all runnable scripts, `speech_pool.npz`, all mission folders, reports, plots, firmware, and the submission zip).
2. **`team_11_module2.zip`** — Official clean submission archive formatted per Section 4 of `INSTRUCTOR_README.md`.

### A. Running From `Edge_ai_team_11_Assignment_2_Complete.zip`
```powershell
# 1. Unzip into a clean folder
Expand-Archive -Path .\Edge_ai_team_11_Assignment_2_Complete.zip -DestinationPath .\edge_ai_team11
cd .\edge_ai_team11

# 2. Install Python dependencies
pip install numpy pyserial matplotlib

# 3. Open doorbell_board_starter\doorbell_board_starter.ino in Arduino IDE, apply Section 2 Tools settings, upload to COM3, then close Arduino IDE.

# 4. Verify board and run live demo or any mission script
python board_link.py ports
python board_link.py --port COM3 info
python live_demo_check.py --phase stream_save --port COM3
# Unplug both cables for 3 seconds, replug:
python live_demo_check.py --phase verify_after_replug --port COM3
```

### B. Running / Verifying From Official Submission `team_11_module2.zip`
```powershell
# 1. Unzip team_11_module2.zip
Expand-Archive -Path .\team_11_module2.zip -DestinationPath .\sub_check
cd .\sub_check\team_11_module2

# 2. IMPORTANT: Copy speech_pool.npz into this folder so team_audio.py can generate clips!
Copy-Item ..\..\speech_pool.npz .

# 3. Install dependencies and run the live check
pip install numpy pyserial matplotlib
python board_link.py ports
python live_demo_check.py --phase stream_save --port COM3
# Unplug both cables for 3 seconds, replug:
python live_demo_check.py --phase verify_after_replug --port COM3

# 4. Inspect saved dataset (7,056 pure frames, 1,176 per class)
python -c "import numpy as np; from collections import Counter; d=np.load('team_11_dataset.npz'); print(d['features'].shape, dict(Counter(d['labels'])))"
```
