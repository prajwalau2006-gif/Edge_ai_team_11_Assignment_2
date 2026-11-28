# Mission 3 Record: Features on the Board (Windowing, Log-Mel/MFCC, Speed of Compute)

**Team:** 11 (`GigaChad`) — LALAN P, DHANUSH K M, LIKHITH RAJ, MANISH SHANMUKHAGOUDA HIREGOUDAR  
**Role Log (Mission 3):** Rotate across Builder, Measurer, Skeptic, Scribe (fill in who held which role).  

---

## 1. Aim
Implement the Section 5 log-mel / MFCC pipeline in NumPy, plot all 6 audio classes, benchmark the starter `features.h` (`dft()`) at real time (`speed=1.0`) on `COM10` (USB) and `COM3` (COM), optimize `features.h` to stay within **0.05 dB** of NumPy, identify the pipe vs compute bottleneck, and evaluate `win=25 ms / hop=10 ms / 13 MFCCs`.

## 2. Background
- For `fs = 16000 Hz`, `win = 480` (30 ms), `hop = 320` (20 ms), `nfft = 512`, a new frame arrives every **20,000 us (20 ms)**. Real-time streaming requires `compute_us` < 20,000 us.
- Starter `features.h` evaluates an $O(N^2)$ textbook DFT (`257 * 480 = 123,360` iterations), calling `cosf()` and `sinf()` **246,720 times per frame**.
- A radix-2 Cooley-Tukey FFT reduces complex arithmetic to $O(N \log_2 N)$ and precomputing twiddle factors in `begin()` removes all trig calls from `compute()`.

## 3. Prediction
- **Pre-Mission 3 LLM estimate:** A 512-point float32 FFT on a 240 MHz ESP32-S3 takes roughly ~100–500 us (well under 1 ms), whereas naive $O(N^2)$ `dft()` with `cosf`/`sinf` inside inner loops takes hundreds of milliseconds to seconds per frame and will completely miss the 20 ms budget on both `USB` and `COM`.
- Replacing `dft()` with a twiddle-table radix-2 FFT + sparse mel bounds will cut `compute_us` below 1 ms while keeping error well under 0.05 dB.

## 4. Method
1. Implemented `features_numpy()` in `mission3_features.py` matching Section 5 (`np.hanning`, `rfft`, `|X|^2/nfft`, HTK mel 20..8000 Hz, `10*log10(max(., 1e-10))`, optional orthonormal DCT-II).
2. Plotted 40 log-mel bands for one clip of each class (`m3_logmel_classes.png`).
3. Benchmarked starter `features.h` for 10 s (`499` expected frames) at `speed=1.0` on `COM10` and `COM3`.
4. Rewrote `features.h` (`fftRadix2()` with precomputed `twCos`/`twSin`, `bitrev`, and sparse mel ranges `[melLo[m], melHi[m])`), uploaded to ESP32-S3, and verified against NumPy on the same quantised `int16` samples.
5. Swept `speed = 1, 2, 4, 8, 0` on `COM3` (921,600) and `COM10` with `feat=0` vs `feat=1`, and measured `win=400, hop=160, mfcc=13`.

## 5. Observations

### A. Starter `features.h` (`dft()`) — 10 s @ `speed=1.0`
| Port | Frames Received / Expected | `compute_us` (avg / max) | `lag_s` (first -> last) | Max Diff vs NumPy |
|---|---|---|---|---|
| `COM10` (USB) | 16 / 499 (timeout) | **1,863,426 us** / 1,911,865 us | 1.93 s -> **29.56 s** | 0.000927 dB |
| `COM3` (COM) | 16 / 499 (timeout) | **1,860,076 us** / 1,873,973 us | 1.89 s -> **29.51 s** | 0.000927 dB |

### B. Optimized `features.h` (Radix-2 FFT + Twiddle Table) — 10 s @ `speed=1.0`
| Port | Frames Received | `compute_us` (avg / max) | `lag_s_max` | Max Diff vs NumPy |
|---|---|---|---|---|
| `COM10` (USB) | **499 / 499** (0 lost) | **568.0 us** / 621 us | 0.0253 s | **0.000099 dB** |
| `COM3` (COM) | **499 / 499** (0 lost) | **568.6 us** / 624 us | 0.0215 s | **0.000099 dB** |

**Speedup:** $1,863,426 / 568.0 \approx \mathbf{3,281\times}$ faster (`0.57 ms` vs `20 ms` budget = **2.8% CPU utilization** at `speed=1.0`).

### C. Speed Sweep (`feat=0` vs `feat=1`, 10 s `i16`)
| Port | `feat` | `speed=1` | `speed=2` | `speed=4` | `speed=8` | `speed=0` |
|---|---|---|---|---|---|---|
| `COM3` (921,600) | `0` | OK (9987 ms) | OK (4997 ms) | OK (3529 ms) | OK (3527 ms) | OK (3527 ms) |
| `COM3` (921,600) | `1` | OK (9988 ms) | OK (4998 ms) | OK (3529 ms) | OK (3530 ms) | OK (3529 ms) |
| `COM10` (USB) | `0` | OK (9982 ms) | OK (4992 ms) | OK (2498 ms) | LOSS (crc=133, gap=236) | LOSS (crc=206) |
| `COM10` (USB) | `1` | OK (9983 ms) | OK (4993 ms) | OK (2499 ms) | LOSS (crc=189, gap=378) | LOSS (crc=185) |

### D. `win = 25 ms (400)`, `hop = 10 ms (160)`, `13 MFCCs` (`speed=1.0`, `COM3`)
- Frames: **998 / 998** (0 lost), `compute_us`: **588.9 us avg / 649 us max** (budget = 10,000 us -> 5.9% CPU).
- Max diff vs NumPy: **0.000092 dB**.
- Return bandwidth: `13 + 8 + 4*13 = 73 B/frame` at `100 frames/s` = **7,300 B/s** (vs 9,050 B/s for 40 log-mels @ 50 fps).

## 6. Analysis
- **Starter bottleneck:** `dft()` took 1.86 seconds/frame on both `COM10` and `COM3` (~93x slower than real time), proving CPU compute—not the serial link—caused the 29.5 s lag and timeout.
- **Optimized bottleneck:** After optimization (`568 us`/frame, capable of ~35x real time), `feat=0` and `feat=1` took identical times on `COM3` (saturating at ~90.7 KB/s = `3529 ms` for `320 KB`) and failed at the exact same speed (`speed >= 8`, >256 KB/s) on `COM10`. Thus **the pipe is now the bottleneck**, not compute.
- **Log-mel plot (`m3_logmel_classes.png`):** Shows Team 11's 6740 Hz whine clearly as a constant bright band near mel bands 37–38 across all classes and 50 Hz hum at band 0, with distinct speech energy patterns in bands 1–35.

## 7. What we learnt
- Eliminating `cosf`/`sinf` calls via precomputed twiddle tables and radix-2 FFT turned an unusable 1.86 s/frame implementation into a 0.57 ms/frame real-time pipeline with **< 0.0001 dB** numerical difference vs NumPy.
- Using 13 MFCCs at 10 ms hop doubles temporal resolution (100 fps) while still reducing return bandwidth (7,300 B/s vs 9,050 B/s) and staying under 6% of the compute budget.

## 8. LLM Log (Mission 3)
1. **Pre-Mission 3 Question:** *"How long does a 512-point FFT take on an ESP32-S3?"*
   - **LLM Answer Summary:** On a 240 MHz ESP32-S3 with single-precision FPU, an optimized radix-2 float32 FFT typically takes ~150–400 us (~0.15–0.4 ms), whereas a naive $O(N^2)$ DFT with `cosf`/`sinf` inside loops takes tens to hundreds of milliseconds or longer.
   - **Board Verification:** Confirmed — starter `dft()` measured **1,863 ms** per frame (`~1.86 s`), and our precomputed-twiddle radix-2 FFT + mel/log pipeline measured **568 us** (`0.568 ms`) total per frame.
