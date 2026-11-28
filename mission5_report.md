# Mission 5 Record: Laptop vs Board (Domain Shift)

**Team:** 11 (`GigaChad`) — LALAN P, DHANUSH K M, LIKHITH RAJ, MANISH SHANMUKHAGOUDA HIREGOUDAR  
**Role Log (Mission 5):** Rotate across Builder, Measurer, Skeptic, Scribe (fill in who held which role).  

---

## 1. Aim
Quantify the frame-by-frame dB difference between original float32 laptop features and ESP32-S3 board features across formats, scales, and anti-alias settings; separate implementation error from quantisation/clipping/aliasing error; and measure the downstream impact on a nearest-centroid speech classifier.

## 2. Background
- Even with an identical feature formula, board features can differ from laptop training features for three distinct reasons: (a) float32/FFT rounding differences, (b) quantisation noise floor (`int8` with large `S`) or peak clipping (`int8` with small `S`), and (c) aliasing when sampling without an anti-aliasing filter.
- Nearest-centroid classification standardises per-clip `[mean(40 bands), std(40 bands)]` (80-D vector) using training statistics and assigns each test clip to the closest class centroid.

## 3. Prediction
- **`16 kHz i16 S=1.0`:** Mean difference vs original laptop < 0.01 dB, zero classifier accuracy drop.
- **`16 kHz i8 S=1.0`:** Quantisation noise will raise the floor under quiet bands (band 39 and `_silence` clips), degrading accuracy.
- **`16 kHz i8 S=0.25`:** Quiet `_silence` error will shrink, but speech peaks (`~0.38`) will clip and create >20 dB spikes on loud bands, hurting word classification.
- **`8 kHz i16 (no filter)` vs `8 kHz (filtered)`:** Team 11's 6740 Hz whine aliases to 1260 Hz (mel band ~21), creating a >30 dB spike that breaks classifier centroids (near-random accuracy).

## 4. Method
1. Used `team_11_dataset.npz` (`16 kHz i16 S=1.0`, `antialias=True`) and streamed all 144 clips on `COM3` (2,000,000 baud, zero-loss) for three comparison settings: `16 kHz i8 S=1.0`, `16 kHz i8 S=0.25`, and `8 kHz i16 S=1.0` (`antialias=False`).
2. Compared board features frame-by-frame against original float32 laptop features (`antialias=True`) AND against NumPy features computed on the exact same quantised samples (`x_hat`).
3. Plotted 6-class x 40-band difference heatmaps (`m5_diff_heatmaps.png`).
4. Trained a standardised nearest-centroid classifier on 2/3 of clips (`96` clips, 16/class) using laptop features and evaluated on the held-out 1/3 (`48` clips, 8/class) for laptop and all board settings (`m5_classifier_accuracy.png`).

## 5. Observations

### A. Frame-by-Frame Domain Shift (All 144 Clips, Pure Frames)
| Setting | Mean Diff vs Orig Laptop | Worst Diff vs Orig Laptop | Worst Band (Mean) | Board vs Quant NumPy Max |
|---|---|---|---|---|
| **`16 kHz i16 S=1.0`** | **0.0043 dB** | **0.135 dB** | Band 39 (`0.009 dB`) | `0.000210 dB` |
| `16 kHz i8 S=1.0` | 1.3051 dB | 15.512 dB | Band 39 (`7.585 dB`) | `0.000084 dB` |
| `16 kHz i8 S=0.25` | 1.0587 dB | 34.419 dB | Band 39 (`4.443 dB`) | `0.000057 dB` |
| `8 kHz i16 no-AA` vs `8k AA` | 8.0777 dB | 49.621 dB | **Band 21 (`33.482 dB`)** | `0.000061 dB` |

Per-class highlights:
- At `16 kHz i8 S=1.0`, `_silence` has the largest mean shift (`1.604 dB`, max `15.51 dB`).
- At `16 kHz i8 S=0.25`, `_silence` improves to `0.365 dB` mean, while spoken words jump to `30.8–34.4 dB` max error (`go` mean `1.518 dB`).
- At `8 kHz no-AA`, mel band 21 (~1260 Hz) shifts by **33.48 dB mean** (up to **49.62 dB**) across all classes.

### B. Nearest-Centroid Classifier Accuracy (96 Train / 48 Test)
| Evaluation Set | Test Accuracy | Correct / 48 |
|---|---|---|
| `16 kHz Laptop (float32, AA)` | **77.1%** | 37 / 48 |
| **`16 kHz Board (int16, S=1.0, AA)`** | **77.1%** | **37 / 48** |
| `16 kHz Board (int8, S=1.0, AA)` | 64.6% | 31 / 48 |
| `16 kHz Board (int8, S=0.25, AA)` | 50.0% | 24 / 48 |
| `8 kHz Laptop (float32, AA)` | 62.5% | 30 / 48 |
| `8 kHz Board (int16, no-AA)` | 16.7% | 8 / 48 (chance) |

## 6. Analysis
- **Cause separation:** Comparing the board to NumPy on the *same quantised samples* yields `< 0.00021 dB` max difference across all four runs, proving **ESP32-S3 radix-2 FFT + mel math is exact**. Virtually 100% of the domain shift comes from the input representation (quantisation noise, clipping, or aliasing).
- **Why `int8` failed:** With `S=1.0`, quantisation noise lifts the floor of quiet high-frequency bands by up to 15.5 dB, dropping accuracy by 12.5 percentage points (`77.1% -> 64.6%`). Shrinking `S` to `0.25` helps silence, but clips speech peaks (up to 34.4 dB error), dropping accuracy further to `50.0%`.
- **Why `8 kHz` no-AA collapsed:** The unattenuated 6740 Hz whine aliases into mel band 21 (~1260 Hz) with +33.5 dB shift, making every test clip match the wrong speech centroids and collapsing accuracy from 62.5% to random chance (16.7%).
- **Why we ship `16 kHz, AA=True, int16, S=1.0`:** Mean error is **0.0043 dB** and classifier accuracy is **77.1% (37/48)**—zero measurable degradation relative to float32 laptop audio.

## 7. What we learnt
- Board-vs-laptop feature mismatch is dominated by front-end ADC/quantisation/aliasing choices, not MCU floating-point math.
- Training on clean laptop audio and deploying on degraded edge audio (`int8` or unfiltered `8 kHz`) introduces severe domain shift that breaks models trained without matching front-end characteristics.

## 8. LLM Log (Mission 5)
1. **Experimental Design Check:** Verified comparing `8 kHz no-AA` board features against `8 kHz AA` laptop features (`win=240, hop=160, nfft=256, mels=40`) so mel bands align across 0–4 kHz and isolate aliasing at mel band 21 (~1260 Hz).
