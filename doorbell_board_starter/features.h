// features.h -- the board's feature pipeline (Module 2 starter)
// It follows the definition in your handout exactly:
//   frame -> Hann (symmetric, numpy.hanning) -> zero-pad to nfft -> |FFT|^2 / nfft
//   -> HTK mel triangles, 20 Hz .. fs/2 -> 10*log10(max(m,1e-10)) -> optional DCT-II (ortho)
// Pure C++, no Arduino calls, so it also compiles on a laptop for testing.
//
// It is CORRECT but written the slow, textbook way (see dft() at the bottom).
// Mission 3: measure how long compute() takes on the board, decide whether that is
// fast enough, and if not, make it faster without changing a single output number
// by more than about 0.05 dB. Ask an LLM for hints, not code, and log what you asked.
#pragma once
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

struct FeatCfg {
  int fs = 16000, win = 480, hop = 320, nfft = 512, mels = 40, mfcc = 0;
};

class FeaturePipeline {
 public:
  FeatCfg c;
  bool ok = false;

  bool begin(const FeatCfg &cfg) {
    end();
    c = cfg;
    if (c.nfft < 16 || c.nfft > 2048 || (c.nfft & (c.nfft - 1)) || c.win > c.nfft || c.win < 2 ||
        c.hop < 1 || c.mels < 1 || c.mels > 128 || c.mfcc < 0 || c.mfcc > c.mels) return false;
    nb = c.nfft / 2 + 1;
    window = alloc(c.win); re = alloc(c.nfft); im = alloc(c.nfft); pw = alloc(nb);
    melw = alloc((size_t)c.mels * nb); melv = alloc(c.mels);
    twCos = alloc(c.nfft / 2); twSin = alloc(c.nfft / 2);
    bitrev = (int *)malloc(sizeof(int) * c.nfft);
    melLo = (int *)malloc(sizeof(int) * c.mels);
    melHi = (int *)malloc(sizeof(int) * c.mels);

    if (c.mfcc) dct = alloc((size_t)c.mfcc * c.mels);
    if (!window || !re || !im || !pw || !melw || !melv || !twCos || !twSin ||
        !bitrev || !melLo || !melHi || (c.mfcc && !dct)) { end(); return false; }
    for (int n = 0; n < c.win; n++) window[n] = 0.5f - 0.5f * cosf(2.0f * (float)M_PI * n / (c.win - 1));
    // Precompute bit-reversal indices and radix-2 twiddle factors once
    int logN = 0;
    while ((1 << logN) < c.nfft) logN++;
    for (int i = 0; i < c.nfft; i++) {
      int r = 0;
      for (int b = 0; b < logN; b++) if (i & (1 << b)) r |= 1 << (logN - 1 - b);
      bitrev[i] = r;
    }
    for (int k = 0; k < c.nfft / 2; k++) {
      double a = -2.0 * M_PI * k / c.nfft;
      twCos[k] = (float)cos(a);
      twSin[k] = (float)sin(a);
    }
    // HTK mel filterbank + sparse bin ranges [melLo[m], melHi[m])
    auto hz2mel = [](double f) { return 2595.0 * log10(1.0 + f / 700.0); };
    auto mel2hz = [](double m) { return 700.0 * (pow(10.0, m / 2595.0) - 1.0); };
    double m0 = hz2mel(20.0), m1 = hz2mel(c.fs / 2.0);
    double *edge = (double *)malloc(sizeof(double) * (c.mels + 2));
    for (int i = 0; i < c.mels + 2; i++) edge[i] = mel2hz(m0 + (m1 - m0) * i / (c.mels + 1));
    for (int m = 0; m < c.mels; m++) {
      int loIdx = nb, hiIdx = 0;
      for (int k = 0; k < nb; k++) {
        double f = (double)k * c.fs / c.nfft, lo = edge[m], ce = edge[m + 1], hi = edge[m + 2], w = 0;
        if (f > lo && f <= ce) w = (f - lo) / (ce - lo);
        else if (f > ce && f < hi) w = (hi - f) / (hi - ce);
        melw[(size_t)m * nb + k] = (float)w;
        if (w > 0.0) {
          if (k < loIdx) loIdx = k;
          hiIdx = k + 1;
        }
      }
      melLo[m] = loIdx;
      melHi[m] = hiIdx;
    }
    free(edge);
    for (int q = 0; q < c.mfcc; q++)
      for (int m = 0; m < c.mels; m++)
        dct[(size_t)q * c.mels + m] = (float)((q == 0 ? sqrt(1.0 / c.mels) : sqrt(2.0 / c.mels)) *
                                              cos(M_PI * q * (2 * m + 1) / (2.0 * c.mels)));
    ok = true;
    return true;
  }

  int outSize() const { return c.mfcc ? c.mfcc : c.mels; }

  // frame: c.win float samples (already dequantised). out: outSize() floats.
  void compute(const float *frame, float *out) {
    // Load windowed & zero-padded samples directly in bit-reversed order
    for (int n = 0; n < c.nfft; n++) { re[n] = 0.0f; im[n] = 0.0f; }
    for (int n = 0; n < c.win; n++) re[bitrev[n]] = frame[n] * window[n];
    fftRadix2();
    const float invN = 1.0f / (float)c.nfft;
    for (int k = 0; k < nb; k++) pw[k] = (re[k] * re[k] + im[k] * im[k]) * invN;
    for (int m = 0; m < c.mels; m++) {
      const float *w = melw + (size_t)m * nb; float s = 0;
      const int k0 = melLo[m], k1 = melHi[m];
      for (int k = k0; k < k1; k++) s += w[k] * pw[k];
      melv[m] = 10.0f * log10f(s > 1e-10f ? s : 1e-10f);
    }
    if (!c.mfcc) { memcpy(out, melv, sizeof(float) * c.mels); return; }
    for (int q = 0; q < c.mfcc; q++) {
      const float *d = dct + (size_t)q * c.mels; float s = 0;
      for (int m = 0; m < c.mels; m++) s += d[m] * melv[m];
      out[q] = s;
    }
  }

  void end() {
    float **ps[] = {&window, &re, &im, &pw, &melw, &melv, &dct, &twCos, &twSin};
    for (auto p : ps) { free(*p); *p = nullptr; }
    int **ips[] = {&bitrev, &melLo, &melHi};
    for (auto p : ips) { free(*p); *p = nullptr; }
    ok = false;
  }
  ~FeaturePipeline() { end(); }

 private:
  int nb = 0;
  float *window = nullptr, *re = nullptr, *im = nullptr, *pw = nullptr, *melw = nullptr,
        *melv = nullptr, *dct = nullptr, *twCos = nullptr, *twSin = nullptr;
  int *bitrev = nullptr, *melLo = nullptr, *melHi = nullptr;

  static float *alloc(size_t n) { return (float *)malloc(sizeof(float) * n); }

  // Iterative in-place radix-2 Cooley-Tukey FFT using precomputed twiddle tables.
  void fftRadix2() {
    const int N = c.nfft;
    for (int len = 2; len <= N; len <<= 1) {
      const int half = len >> 1;
      const int step = N / len;
      for (int i = 0; i < N; i += len) {
        for (int j = 0; j < half; j++) {
          const int tw = j * step;
          const float wr = twCos[tw];
          const float wi = twSin[tw];
          const int p = i + j;
          const int q = p + half;
          const float tr = wr * re[q] - wi * im[q];
          const float ti = wr * im[q] + wi * re[q];
          const float ur = re[p];
          const float ui = im[p];
          re[p] = ur + tr;
          im[p] = ui + ti;
          re[q] = ur - tr;
          im[q] = ui - ti;
        }
      }
    }
  }
};
