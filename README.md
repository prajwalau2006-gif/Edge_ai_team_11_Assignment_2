# AI255TBD Edge AI — Assignment 2: The Doorbell's Ears (Team 11: GigaChad)

**Team 11 (`GigaChad`)**: LALAN P · DHANUSH K M · LIKHITH RAJ · MANISH SHANMUKHAGOUDA HIREGOUDAR  
**Hardware:** ESP32-S3-DevKitC-1 **N16R8** (16 MB Flash, 8 MB OPI PSRAM, dual USB-C: `COM` UART bridge + `USB` native CDC)

---

## Repository Structure (Organized by Mission)

| Folder / File | Contents |
|---|---|
| [`missions/mission_1/`](missions/mission_1/) | **Mission 1 (The Pipe):** `mission1_pipe.py`, `mission1_report.md`, `mission1_results.json`, `m1_speed_vs_baud.png`, `m1_packet_size.png` |
| [`missions/mission_2/`](missions/mission_2/) | **Mission 2 (Sampling, Quantisation & Flash):** `mission2_storage.py`, `mission2_report.md`, `mission2_part{A,B,C}_results.json`, `m2_aliasing_spectra.png`, `m2_sqnr_vs_scale.png` |
| [`missions/mission_3/`](missions/mission_3/) | **Mission 3 (On-Board Features & Fast FFT):** `mission3_features.py`, `mission3_report.md`, `mission3_baseline_results.json`, `mission3_fast_results.json`, `m3_logmel_classes.png` |
| [`missions/mission_4/`](missions/mission_4/) | **Mission 4 (Loss Accounting & Dataset):** `mission4_accounting.py`, `mission4_report.md`, `mission4_check_results.json`, `mission4_final_results.json`, `data_card.md`, `team_11_dataset.npz` |
| [`missions/mission_5/`](missions/mission_5/) | **Mission 5 (Domain Shift & Classifier):** `mission5_domain_shift.py`, `mission5_report.md`, `mission5_results.json`, `m5_diff_heatmaps.png`, `m5_classifier_accuracy.png`, `commitment_memo.md` |
| [`doorbell_board_starter/`](doorbell_board_starter/) | **ESP32-S3 Sketch:** `doorbell_board_starter.ino` (`cmdSave()` + `samplePos` gap fix), `features.h` (radix-2 FFT), `partitions.csv` (13.87 MB LittleFS) |
| [`team_11_module2/`](team_11_module2/) | **Official Submission Folder** + [`team_11_module2.zip`](team_11_module2.zip) + [`Team_11_Module2_Report.pdf`](team_11_module2/Team_11_Module2_Report.pdf) |
| [`ASSIGNMENT_GUIDE_AND_REPORT.md`](ASSIGNMENT_GUIDE_AND_REPORT.md) | **Complete Walkthrough, Troubleshooting Log & Step-by-Step Runbook** (Repo + Zip commands) |
| [`INSTRUCTOR_README.md`](INSTRUCTOR_README.md) | Original assignment brief from instructor |
| Core Starter & Helpers | `team_audio.py`, `speech_pool.npz`, `board_link.py`, `TEAMS.csv`, `live_demo_check.py`, `build_submission.py` |

---

## Key Headline Results (Team 11)

- **Chosen Front-End:** `16,000 Hz`, `antialias=True`, `int16`, `scale=1.0`, `win=480` (30 ms), `hop=320` (20 ms), `nfft=512`, `mels=40`.
- **Throughput (`Mission 1`):** `COM3` (CH343 UART) scales cleanly up to **191.6 KB/s** (`2,000,000` baud, 0 errors); `COM10` (native USB CDC) ignores baud and reaches **295–384 KB/s** (`speed=0`), zero-loss up to `speed=6.0`.
- **Storage & Power-Cut Persistence (`Mission 2`):** Internal SRAM holds only **4.34 s** (`138,880 B`); enabling **OPI PSRAM (8 MB)** + custom **13.87 MB LittleFS** partition stores all 144 clips (**4,608,000 B**) and survives unplugging (`CRC32 = 4cabcf6d`, `MATCH = True`).
- **On-Board Compute (`Mission 3`):** Replaced starter `dft()` (`1,863,426 us/frame`) with precomputed-twiddle radix-2 FFT + sparse mel filterbank -> **`568 us/frame`** (**3,281x faster**, **2.8%** of 20 ms budget, **`0.000099 dB`** max diff vs NumPy).
- **Zero-Loss Dataset (`Mission 4`):** `7,200` data packets (`7,201 frames_ok`), `0` bad CRC, `0` seq gaps, `7,199` received -> `7,056` pure labelled frames (`1,176` per class). Firmware `samplePos` fix keeps `shift = 0` samples on `skip=(10, 11, 200)`.
- **Domain Shift (`Mission 5`):** `16 kHz i16 S=1.0` matches laptop float32 features within **0.0043 dB mean** and achieves **77.1% (37/48)** nearest-centroid accuracy (identical to laptop), vs `64.6%` (`i8 S=1`), `50.0%` (`i8 S=0.25`), and `16.7%` (unfiltered `8 kHz`, where Team 11's **6740 Hz** whine aliases to **1260 Hz**).

---

## Quick Start (Run From Repo Root)

```bash
git clone https://github.com/prajwalau2006-gif/Edge_ai_team_11_Assignment_2.git
cd Edge_ai_team_11_Assignment_2
pip install numpy pyserial matplotlib reportlab pymupdf
python board_link.py ports
python live_demo_check.py --phase stream_save --port COM3
# Unplug both USB cables for 3s, then replug:
python live_demo_check.py --phase verify_after_replug --port COM3
```

See [`ASSIGNMENT_GUIDE_AND_REPORT.md`](ASSIGNMENT_GUIDE_AND_REPORT.md) for the complete hardware, Arduino IDE, Mission 1–5, and Zip usage instructions.
