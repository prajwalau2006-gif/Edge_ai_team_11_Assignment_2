# Commitment Memo — Smart Doorbell Audio Front-End

**To:** Client / Product Engineering  
**From:** Team 11 (`GigaChad`) — LALAN P, DHANUSH K M, LIKHITH RAJ, MANISH SHANMUKHAGOUDA HIREGOUDAR  
**Date:** 28 November 2026  
**Subject:** Verified Hardware/Firmware Configuration for "The Doorbell's Ears" (ESP32-S3-N16R8)

---

### 1. Recommended Audio & Quantisation Settings
* **Sampling Rate & Filter:** **`16,000 Hz`** with **pre-sampling anti-alias low-pass filter ON** (`antialias=True`, 0.45·fs cutoff). At 16 kHz, speech consonants up to 8 kHz are preserved and our doorbell's **6739.84 Hz** power-supply whine stays below the 8 kHz Nyquist limit rather than aliasing to 1260 Hz (as happens at unfiltered 8 kHz, which caused a 33.5 dB shift in mel band 21 and collapsed classifier accuracy to 16.7%).
* **Format & Scale:** **`int16` (`fmt="i16"`) with `S = 1.0`** (`75.39 dB` word SQNR, `0.00%` clipping).
* **Choosing `S` Before Hearing Anything:** Because `int16` provides ~96 dB theoretical dynamic range (75.39 dB measured on our clips) and our microphone/ADC front-end is bounded by full scale (`±1.0` normalised to `±32767`), **`S = 1.0` is set statically from the ADC's full-scale rail** with zero need to guess signal loudness ahead of time—avoiding both the high noise floor of `int8 S=1.0` and the 34.4 dB clipping distortion of `int8 S=0.25`.

### 2. Transport Link, Speed & Margin Over Real Time
* **Audio Rate:** `16,000 samples/s × 2 bytes = 32,000 B/s` (`32,650 B/s` including 13-byte framing per `320`-sample packet).
* **Primary Link:** **`COM3` (CH343 USB-to-UART bridge) at `921,600` baud** (zero-loss measured at **`90,823 B/s`** -> **2.84x margin** over real time; or **`2,000,000` baud at `191,617 B/s` -> 5.99x margin**).
* **Secondary Link:** **`COM10` (Native USB CDC)** runs zero-loss up to **`speed = 6.0` (~192 KB/s -> 6.0x margin)**, though unthrottled bursts (`speed >= 7.0` or `speed=0`) overflow its USB RX path.

### 3. Storage Architecture, Tools Settings & Capacity Remaining
* **Volatile Buffer (`store="psram"`):** **8 MB OPI PSRAM** (`8,388,608 B` total, `8,257,524 B` largest contiguous block). All 144 clips occupy **`4,608,000 bytes` (~4.39 MB)**, leaving **~3.65 MB** PSRAM free. (Internal SRAM only fits `138,880 B` = 4.34 s.)
* **Persistent Storage (`SAVE` -> LittleFS `/rec.bin`):** **16 MB Flash** with custom partition table (`doorbell_board_starter/partitions.csv`: 2 MB App + **13.87 MB LittleFS** = `14,548,992 B`). Storing `4,608,000 B` uses `4,628,480 B`, leaving **`9,920,512 bytes` (~9.46 MB) free** and surviving power loss (`CRC32 = 4cabcf6d`, `MATCH = True`).
* **Required Arduino IDE Tools Settings:** `Board = ESP32S3 Dev Module`, `USB CDC On Boot = Enabled`, `Flash Size = 16MB (128Mb)`, `PSRAM = OPI PSRAM`, `Partition Scheme = Custom`, `Flash Mode = QIO 80MHz`.

### 4. On-Board Feature Pipeline, Compute Budget & Return Bandwidth
* **Settings:** `win = 480` (30 ms), `hop = 320` (20 ms), `nfft = 512`, `mels = 40` HTK log-mel (`10·log10`), `mfcc = 0`.
* **Compute Time vs Budget:** Precomputed-twiddle radix-2 FFT + sparse mel filterbank runs in **`569 us` avg / `624 us` max** per frame (down from `1,863,426 us` starter DFT — **3,281x speedup**), consuming only **2.8% of the `20,000 us` (20 ms) real-time frame budget**.
* **Return Bandwidth:** Each `'F'` frame is `13` (wire) + `8` (meta) + `160` (`40 × f32`) = **`181 bytes/frame`**, or **`9,050 B/s`** at 50 frames/s continuous (~10% of 921,600 UART capacity).

### 5. Loss Accounting & Data Fidelity
* **Zero Loss Verified:** Across all 144 clips at `speed=1.0`, `packets_sent = 7,200`, `frames_ok = 7,201`, `seq_gaps = 0`, `bad_crc = 0`, `dup = 0`, `uart_errors = 0`, `samples = 2,304,000`, `expected_features = 7,199`, `received = 7,199`, `lost_features = 0`, `bad_crc_back = 0`. Firmware `samplePos` tracking + `fcount = 0` on gaps verified with `skip=(10, 11, 200)` (`shift = 0` samples).
* **Laptop vs Board Difference:** Frame-by-frame difference vs original float32 laptop features is **`0.0043 dB` mean / `0.135 dB` max** (`0.00021 dB` max vs quantised NumPy). On a 48-clip held-out test set, nearest-centroid accuracy is **77.1% (37/48)** on **both** original laptop and board features—no model degradation.

### 6. Highest-Risk Failure Mode
* **Unpaced USB CDC bursts (`speed >= 7.0` or `speed=0`) or omitting the hardware anti-aliasing filter:** Native USB drops packets (`bad_crc` / `seq_gaps`) when blasted faster than the main loop drains TinyUSB buffers, while dropping the anti-alias filter folds our 6740 Hz regulator whine into 1260 Hz and collapses classification accuracy to chance (16.7%).
