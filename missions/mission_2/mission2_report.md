# Mission 2 Record: What to Send, and Where to Keep It

**Team:** 11 (`GigaChad`) — LALAN P, DHANUSH K M, LIKHITH RAJ, MANISH SHANMUKHAGOUDA HIREGOUDAR  
**Role Log (Mission 2):** Rotate across Builder, Measurer, Skeptic, Scribe (fill in who held which role).  
**Arduino IDE Tools Settings:** Board = `ESP32S3 Dev Module`, USB CDC On Boot = `Enabled`, Flash Size = `16MB (128Mb)`, PSRAM = `OPI PSRAM`, Partition Scheme = `Custom` (`doorbell_board_starter/partitions.csv`: 2 MB App + 13.8 MB LittleFS).

---

## 1. Aim
Choose the audio sampling rate, anti-alias filtering, quantisation bit depth, and scale factor `S`; quantify aliasing and SQNR trade-offs; measure internal SRAM vs OPI PSRAM storage limits; implement non-volatile LittleFS Flash storage (`cmdSave()`); and prove that all 144 clips survive a full power cut.

## 2. Background
- Downsampling a 48 kHz signal by integer factor $q = 48000 / f_s$ without a low-pass filter aliases any frequency $f > f_s/2$ to $|f - k \cdot f_s|$ (distance to the nearest integer multiple of $f_s$).
- Uniform signed $b$-bit quantisation with full-scale $S$ maps samples to $[-2^{b-1}, 2^{b-1}-1]$; decreasing $S$ lowers the quantisation noise floor on quiet signals at the risk of clipping peaks $> S$.
- On the ESP32-S3-N16R8, `N16` denotes 16 MB Flash and `R8` denotes 8 MB Octal (OPI) PSRAM. SRAM and PSRAM are volatile; Flash (via LittleFS) persists across power loss.

## 3. Prediction
- Team 11's regulator whine (~6740 Hz) will alias at 8 kHz without anti-aliasing to $|8000 - 6740| = \mathbf{1260\text{ Hz}}$, and disappear when `antialias=True` filters above ~3.6 kHz prior to decimation.
- `int16` (`S=1.0`) will achieve >70 dB SQNR with 0% clipping; `int8` (`S=1.0`) will lose ~48 dB relative to `int16`, and shrinking `S` will initially improve silence SQNR while severely clipping speech.
- All 144 clips at 16 kHz `int16` require $144 \times 16000 \times 2 = \mathbf{4,608,000\text{ B}}$ (~4.39 MB), which will NOT fit in ~200 KB internal SRAM (~4–6 s max), will fail on PSRAM until `OPI PSRAM` is enabled, and will require expanding Flash/LittleFS beyond the default 1.5 MB SPIFFS partition.

## 4. Method
1. Implemented `quantise()`, `pack()`, `unpack()`, and `sqnr_db()` in `mission2_storage.py`.
2. Plotted FFT spectra (dB) of Team 11 silence clip 120 at 48 kHz, 8 kHz (`antialias=False`), and 8 kHz (`antialias=True`).
3. Measured SQNR on word clip 0 (`"on"`) and silence clip 120 across `int16` (`S=1.0`) and `int8` (`S=1.0, 0.5, 0.25, 0.15, 0.10, 0.05`).
4. Tested `store="sram"` and `store="psram"` before changing Tools settings.
5. Implemented `cmdSave()` in `doorbell_board_starter.ino` (LittleFS `/rec.bin`), added `partitions.csv` (13.87 MB LittleFS), set `Flash Size=16MB (128Mb)`, `PSRAM=OPI PSRAM`, `Partition Scheme=Custom`, streamed all 144 clips (`4,608,000` B) into PSRAM, called `SAVE`, physically unplugged both USB cables for 3 s, replugged, and verified `crc("psram")`, `crc("flash")`, and `dump("flash")`.

## 5. Observations

### A. Aliasing Spectra (`clip_id = 120`, `_silence`)
- **48 kHz:** Dominant tone above 200 Hz at **6740.00 Hz** (`-25.6 dB`), plus 50 Hz mains hum.
- **8 kHz (`antialias=False`):** Peak folds to **1260.00 Hz** (`-25.6 dB`), matching $|8000 - 6740| = 1260\text{ Hz}$.
- **8 kHz (`antialias=True`):** Whine removed before sampling; max bin above 200 Hz drops to **`-72.3 dB`** (at 2437 Hz noise floor).
- Plot: `m2_aliasing_spectra.png`.

### B. SQNR Table (16 kHz, `antialias=True`; clip 0 peak `0.3762`, clip 120 peak `0.0773`)
| Format | Scale `S` | Word SQNR (dB) | Word Clipped | Silence SQNR (dB) | Silence Clipped |
|---|---|---|---|---|---|
| `int16` | 1.00 | **75.39** | 0.00% | **72.85** | 0.00% |
| `int8` | 1.00 | 27.14 | 0.00% | 24.56 | 0.00% |
| `int8` | 0.50 | 33.13 | 0.00% | 30.61 | 0.00% |
| `int8` | 0.25 | 24.17 | 0.42% | 36.72 | 0.00% |
| `int8` | 0.15 | 13.76 | 1.66% | 41.13 | 0.00% |
| `int8` | 0.10 | 9.89 | 3.41% | **44.61** | 0.00% |
| `int8` | 0.05 | 6.23 | 26.54% | 19.41 | 21.80% |

Plot: `m2_sqnr_vs_scale.png`.

### C. Storage & Power-Cut Persistence
- **Internal SRAM (`store="sram"`):** Max contiguous allocation = **138,880 bytes = 4.34 seconds** at 16 kHz `i16`.
- **PSRAM before Tools change:** `ERR no psram (Tools > PSRAM)`.
- **After Tools update (`OPI PSRAM`, `16MB`, `Custom` `partitions.csv`):**
  - `psram_size = 8,388,608` B (`psram_largest = 8,257,524` B), `flash_chip = 16,777,216` B, `fs_total = 14,548,992` B.
  - Streamed all 144 clips: `4,608,000` B, `frames_ok = 7201`, `bad_crc = 0`, `seq_gaps = 0`, `store_full = 0`.
  - `SAVE`: `n = 4608000`, `us = 10234683` (**10.23 s**), `crc = 4cabcf6d`.
- **After physical unplug (3 s) and replug:**
  - `crc("psram")`: **`n = 0, crc = 00000000`** (volatile PSRAM wiped).
  - `crc("flash")`: **`n = 4608000, crc = 4cabcf6d`**.
  - `dump("flash")`: **4,608,000 bytes**, `CRC32 = 4cabcf6d` -> **`MATCH = True`**.

## 6. Analysis
- **Why the anti-alias filter must come before sampling:** Once the 6740 Hz whine aliases down to 1260 Hz during decimation, it overlaps actual speech frequencies and no post-sampling digital filter can separate it from voice formants without erasing speech.
- **Format choice (`16 kHz`, `antialias=True`, `int16`, `S=1.0`):** At 16 kHz, Team 11's 6740 Hz whine lies below the 8 kHz Nyquist limit so it does not alias into lower speech bands, while preserving consonant energy up to 8 kHz. `int16` (`S=1.0`) avoids the clipping vs noise-floor dilemma of `int8` (75.39 dB SQNR, 0% clipping) and totals 4,608,000 B (4.39 MB), fitting easily in 8 MB OPI PSRAM and 13.87 MB LittleFS with ~9.92 MB free.
- **Partition scheme lesson:** `ESP SR 16M` failed upload because it expects `srmodels.bin`, and `16M FATFS` schemes use FATFS instead of SPIFFS/LittleFS. Providing a custom `partitions.csv` (`0xDE0000` = 14.5 MB `spiffs` subtype) solved both cleanly.

## 7. What we learnt
- Sampling without a pre-ADC anti-aliasing filter permanently corrupts baseband speech with folded high-frequency noise.
- Lowering `S` in `int8` improves quiet-clip SQNR by 6 dB per halving of `S`, until peaks exceed `S` and clipping destroys SQNR.
- `ESP32-S3-N16R8` requires explicitly enabling `OPI PSRAM`, `16MB` flash, and an appropriately sized `spiffs` partition for LittleFS persistence.

## 8. LLM Log (Mission 2)
1. **Tools/Partition Debugging:** Asked/verified why `store="psram"` returned `ERR no psram` (OPI PSRAM disabled by default on `ESP32S3 Dev Module`) and why `ESP SR 16M` failed during `esptool` upload (`srmodels.bin` extra flag in `boards.txt`). Resolved by creating `doorbell_board_starter/partitions.csv` with `Partition Scheme = Custom` and validating with `gen_esp32part.exe`.
2. **SRAM Fragmentation Note:** Binary-search SRAM probe found 161,280 B initially, then hit `ERR alloc sram want=161280 largest=151540` due to `feat.begin()` + `freeStore()` heap fragmentation; aligned down to 138,880 B (4.34 s) to confirm contiguous storage.
