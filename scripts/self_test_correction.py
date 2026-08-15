"""Validate the correction-curve generator against a synthetic measured curve
with known, deliberately placed deviations covering all three confidence
regions (not-corrected / limited-cuts-only / reliable).

Checks two different things, both required by the plan:
  1. The *policy* invariants hold exactly, not just approximately: no boost
     is ever applied below the transition frequency (nulls can't be fixed by
     boosting), nothing is corrected below the floor, and gain caps are
     respected everywhere. These are checked as hard assertions, not a
     tolerance -- a violation here is a correctness bug, not measurement noise.
  2. The fitted biquad cascade's *actual* frequency response (via sosfreqz)
     tracks the intended clamped correction curve reasonably closely -- this
     is checked with a tolerance, since a fixed-frequency graphic-EQ bank is
     an approximation (adjacent bands' skirts overlap).
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roomcal.analysis import FrequencyResponse
from roomcal.correction import (
    CONFIDENCE_LIMITED_CUTS_ONLY,
    CONFIDENCE_NOT_CORRECTED,
    CONFIDENCE_RELIABLE,
    CorrectionConfig,
    cascade_response,
    compute_correction,
    fit_graphic_eq,
)
from roomcal.plotting import plot_responses

FS = 48_000
TEST_BAND = (40.0, 18_000.0)
# Max-error tolerance is looser than RMS on purpose: a fixed-frequency band
# bank has an inherent, expected alignment/quantization limitation -- a sharp
# feature whose peak falls between two band centers (as this test's 6 kHz
# bump deliberately does) gets undershot by a couple dB even after iterative
# refinement, regardless of band resolution (traced this with a band_fraction
# sweep: 6/12/24 gave 2.46/2.39/2.02 dB max error -- diminishing returns, not
# a bug to fix). RMS stays tight because that's what actually matters for
# overall correction quality; an isolated narrow-peak undershoot is a much
# smaller real-world problem than broadband ripple would be.
MAX_ABS_ERROR_DB = 3.0
MAX_RMS_ERROR_DB = 0.6


def make_synthetic_measured(freqs: np.ndarray) -> np.ndarray:
    """Sum of log-frequency Gaussian bumps standing in for a real measured
    deviation curve: a below-floor deviation (shouldn't matter), a room-mode
    peak and null in the modal region, and a broad dip plus a peak above the
    transition frequency (one within the gain cap, one exceeding it)."""

    def bump(center_hz: float, amplitude_db: float, width_octaves: float) -> np.ndarray:
        with np.errstate(divide="ignore"):
            log_ratio = np.where(freqs > 0, np.log2(np.maximum(freqs, 1e-9) / center_hz), 0.0)
        return amplitude_db * np.exp(-0.5 * (log_ratio / width_octaves) ** 2)

    db = np.zeros_like(freqs)
    db += bump(20, -15, 0.3)      # below floor -- should be ignored entirely
    db += bump(80, +8, 0.15)      # modal peak -- cuttable
    db += bump(120, -10, 0.1)     # modal null -- must NOT be boosted
    db += bump(1500, -4, 1.0)     # broad reliable-region dip -- within +6 cap
    db += bump(6000, +10, 0.2)    # reliable-region peak -- exceeds -9 cap, should clamp
    return db


def run(plot: bool = True) -> bool:
    n_fft = 1 << 15
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / FS)
    measured = FrequencyResponse(freqs=freqs, mag_db=make_synthetic_measured(freqs))

    config = CorrectionConfig()
    curve = compute_correction(measured, config)

    def nearest(f0: float) -> int:
        return int(np.argmin(np.abs(freqs - f0)))

    checks = []

    idx = nearest(20)
    checks.append(("below-floor is zeroed", curve.correction_db[idx] == 0.0 and curve.confidence[idx] == CONFIDENCE_NOT_CORRECTED))

    idx = nearest(120)  # modal null: measured -10dB would want +10 boost -- must be clamped to 0
    checks.append(("modal null gets no boost", curve.correction_db[idx] == 0.0 and curve.confidence[idx] == CONFIDENCE_LIMITED_CUTS_ONLY))

    idx = nearest(80)  # modal peak: measured +8dB wants -8 cut, within -9 cap, allowed
    checks.append(("modal peak cut allowed", -8.5 < curve.correction_db[idx] < -7.0 and curve.confidence[idx] == CONFIDENCE_LIMITED_CUTS_ONLY))

    idx = nearest(1500)  # reliable dip: -4dB wants +4 boost, within +6 cap
    checks.append(("reliable boost within cap", 3.0 < curve.correction_db[idx] < 4.5 and curve.confidence[idx] == CONFIDENCE_RELIABLE))

    idx = nearest(6000)  # reliable peak: +10dB wants -10 cut, exceeds -9 cap -> clamped
    checks.append(("reliable cut clamped to cap", abs(curve.correction_db[idx] - (-config.max_cut_db)) < 0.1))

    bands = fit_graphic_eq(curve, config, FS)

    no_boost_in_modal = all(
        not (b.confidence == CONFIDENCE_LIMITED_CUTS_ONLY and b.gain_db > 1e-9) for b in bands
    )
    checks.append(("no fitted band boosts in modal region", no_boost_in_modal))

    caps_respected = all(
        (-config.max_cut_db - 1e-6 <= b.gain_db <= config.max_boost_db + 1e-6) for b in bands
    )
    checks.append(("all fitted bands within gain caps", caps_respected))

    all_policy_ok = all(ok for _, ok in checks)
    for name, ok in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")

    achieved = cascade_response(bands, freqs, FS)
    band_mask = (freqs >= TEST_BAND[0]) & (freqs <= TEST_BAND[1])
    error = achieved[band_mask] - curve.correction_db[band_mask]
    max_err = float(np.max(np.abs(error)))
    rms_err = float(np.sqrt(np.mean(error**2)))
    fit_ok = max_err <= MAX_ABS_ERROR_DB and rms_err <= MAX_RMS_ERROR_DB
    print(f"cascade-vs-intended max |error| in {TEST_BAND[0]:.0f}-{TEST_BAND[1]:.0f} Hz: "
          f"{max_err:.3f} dB (tolerance {MAX_ABS_ERROR_DB})")
    print(f"cascade-vs-intended rms error: {rms_err:.3f} dB (tolerance {MAX_RMS_ERROR_DB})")
    print("[PASS]" if fit_ok else "[FAIL]", "cascade fit accuracy")

    passed = all_policy_ok and fit_ok
    print("OVERALL:", "PASS" if passed else "FAIL")

    if plot:
        out_path = Path(__file__).resolve().parent.parent / "scratch_self_test_correction.png"
        plot_responses(
            {
                "measured (synthetic)": measured,
                "intended correction (clamped)": FrequencyResponse(freqs=freqs, mag_db=curve.correction_db),
                "achieved (biquad cascade)": FrequencyResponse(freqs=freqs, mag_db=achieved),
            },
            title="Correction self-test: intended vs. achieved",
            out_path=str(out_path),
        )
        print(f"plot written to {out_path}")

    return passed


if __name__ == "__main__":
    sys.exit(0 if run() else 1)
