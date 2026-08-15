"""Synthetic end-to-end validation of the measurement pipeline, no hardware required.

Convolves the sweep with a *known* FIR filter (standing in for mic + speaker +
room), adds noise, runs it through deconvolution/analysis exactly as a real
capture would be, and checks the recovered curve against the filter's actual
(freqz) response. This is the software-only substitute for "validate against
REW with real hardware" (plan build-order step 2) -- it can't replace a real
in-room check, but it verifies the deconvolution/analysis math itself is
correct before any hardware is involved.
"""

import sys
from pathlib import Path

import numpy as np
from scipy.signal import firwin2, freqz, minimum_phase

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roomcal.analysis import (
    FrequencyResponse,
    magnitude_response,
    normalize_to_band,
    smooth_fractional_octave,
)
from roomcal.deconvolve import deconvolve, trim_impulse_response
from roomcal.plotting import plot_responses
from roomcal.sweep import generate_sweep

FS = 48_000
NUMTAPS = 2049
TEST_BAND = (40.0, 15_000.0)  # avoid edges near DC/Nyquist where both firwin2
                                # design and deconvolution are least reliable
MAX_ABS_ERROR_DB = 1.5
MAX_RMS_ERROR_DB = 0.6


def make_synthetic_chain_filter(fs: int, numtaps: int = NUMTAPS) -> np.ndarray:
    """A stand-in for mic+speaker+room: low-end rolloff, a room-mode peak,
    a room-mode null, a mid-band dip, and a high-end rolloff.

    Built as minimum-phase: real acoustic/electro-acoustic impulse responses
    are causal and front-loaded (energy concentrated near t=0, decaying after),
    not symmetric around a large group delay like a linear-phase FIR -- using
    minimum-phase here is what makes a short pre-peak / longer post-peak trim
    window (see trim_impulse_response call below) a realistic test of how a
    real room capture would be windowed.
    """
    freq_hz = np.array([0, 40, 60, 80, 100, 120, 150, 300, 2000, 8000, 15000, fs / 2])
    gain_db = np.array([-24, -6, 2, 8, 3, -10, -3, 0, 0, -2, -6, -24])
    freq_norm = np.clip(freq_hz / (fs / 2), 0, 1)
    freq_norm[0], freq_norm[-1] = 0.0, 1.0
    gain_linear = 10 ** (gain_db / 20)
    linear_phase_taps = firwin2(numtaps, freq_norm, gain_linear)
    return minimum_phase(linear_phase_taps, method="homomorphic")


def true_response(taps: np.ndarray, fs: int, freqs: np.ndarray) -> np.ndarray:
    w, h = freqz(taps, worN=freqs, fs=fs)
    return 20 * np.log10(np.maximum(np.abs(h), 1e-12))


def run(snr_db: float = 40.0, plot: bool = True) -> bool:
    # A small guard band beyond TEST_BAND is still good practice (the fade-in/out
    # at the sweep's own edges affects more frequency ground near f2 than f1,
    # since an exponential sweep's Hz/sec chirp rate grows with frequency) --
    # kept here even though the dominant error turned out to be the
    # regularization epsilon (see deconvolve.py), not this.
    sweep = generate_sweep(f1=10, f2=22_000, duration=4.0, fs=FS, amplitude=0.5)
    taps = make_synthetic_chain_filter(FS)

    propagation_delay_samples = int(0.003 * FS)  # ~3ms speaker-to-mic delay
    played = np.concatenate([np.zeros(propagation_delay_samples), sweep.signal])
    recorded = np.convolve(played, taps, mode="full")

    rng = np.random.default_rng(seed=0)
    signal_rms = np.sqrt(np.mean(recorded**2))
    noise_rms = signal_rms / (10 ** (snr_db / 20))
    recorded = recorded + rng.normal(0, noise_rms, size=recorded.shape)

    impulse = deconvolve(recorded, sweep, regularization=1e-6)
    trimmed = trim_impulse_response(impulse, pre_peak_s=0.002, post_peak_s=NUMTAPS / FS + 0.02)

    measured = magnitude_response(trimmed, n_fft=1 << 15)
    measured_norm = normalize_to_band(measured)  # unsmoothed: this is the actual
    # deconvolution-correctness check. Smoothing is a downstream design choice
    # (see roomcal.analysis) that trades peak fidelity for not chasing narrow-Q
    # room-mode artifacts -- it would make an unfair, over-forgiving comparison
    # here since it also damps real filter detail, not just noise.
    measured_smoothed_norm = normalize_to_band(smooth_fractional_octave(measured, fraction=12))

    truth = FrequencyResponse(freqs=measured.freqs, mag_db=true_response(taps, FS, measured.freqs))
    truth_norm = normalize_to_band(truth)

    band_mask = (measured.freqs >= TEST_BAND[0]) & (measured.freqs <= TEST_BAND[1])
    error = measured_norm.mag_db[band_mask] - truth_norm.mag_db[band_mask]
    max_err = float(np.max(np.abs(error)))
    rms_err = float(np.sqrt(np.mean(error**2)))

    passed = max_err <= MAX_ABS_ERROR_DB and rms_err <= MAX_RMS_ERROR_DB
    print(f"max |error| in {TEST_BAND[0]:.0f}-{TEST_BAND[1]:.0f} Hz: {max_err:.3f} dB "
          f"(tolerance {MAX_ABS_ERROR_DB} dB)")
    print(f"rms error:  {rms_err:.3f} dB (tolerance {MAX_RMS_ERROR_DB} dB)")
    print("PASS" if passed else "FAIL")

    if plot:
        out_path = Path(__file__).resolve().parent.parent / "scratch_self_test.png"
        plot_responses(
            {
                "true (known filter)": truth_norm,
                "recovered (unsmoothed, used for pass/fail)": measured_norm,
                "recovered (1/12 oct smoothed)": measured_smoothed_norm,
            },
            title=f"Self-test: recovered vs. true response (SNR={snr_db:.0f} dB)",
            out_path=str(out_path),
        )
        print(f"plot written to {out_path}")

    return passed


if __name__ == "__main__":
    ok = run()
    sys.exit(0 if ok else 1)
