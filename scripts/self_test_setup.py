"""Validate the Setup save/recall layer:
  1. Round-trip fidelity -- build a Setup, save it, load it back, and check
     nothing was lost or corrupted (freqs, correction curve, confidence
     labels, biquad coefficients).
  2. The mic cross-calibration workflow the plan calls for actually works end
     to end: two synthetic "Setups" differing only in mic (same true source,
     different simulated mic coloration) should, when diffed via
     diff_measured(), recover the known deviation between the two mics --
     this is the same operation you'd run for real with the AT4050 vs WA84.

Uses temporary on-disk measurement/setup directories (cleaned up after),
since roomcal.io/roomcal.setup are file-based by design.
"""

import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roomcal.analysis import FrequencyResponse
from roomcal.io import save_measurement
from roomcal.setup import ChainComponents, build_setup, diff_measured, list_setups, load_setup, save_setup

FS = 48_000


def bump(freqs: np.ndarray, center_hz: float, amplitude_db: float, width_octaves: float) -> np.ndarray:
    with np.errstate(divide="ignore"):
        log_ratio = np.where(freqs > 0, np.log2(np.maximum(freqs, 1e-9) / center_hz), 0.0)
    return amplitude_db * np.exp(-0.5 * (log_ratio / width_octaves) ** 2)


def make_fake_position(freqs: np.ndarray, mic_deviation_db: np.ndarray) -> FrequencyResponse:
    """A synthetic room+speaker response (shared "true" shape) plus a
    mic-specific coloration term -- standing in for what two different
    physical mics would each capture of the same real playback."""
    true_room_shape = bump(freqs, 80, 3, 0.3) + bump(freqs, 4000, -2, 0.5)
    return FrequencyResponse(freqs=freqs, mag_db=true_room_shape + mic_deviation_db)


def run() -> bool:
    n_fft = 1 << 14
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / FS)

    # Mic A: treated as the (hypothetically) accurate reference -- no deviation.
    # Mic B: a known coloration, shaped so it's near-zero across the 200-2000 Hz
    # normalization reference band (so normalize_to_band doesn't wash it out)
    # but real outside it -- a low shelf and a high-frequency droop.
    mic_b_deviation = bump(freqs, 60, 3.0, 0.4) + bump(freqs, 12000, -2.5, 0.6)

    tmp = Path(tempfile.mkdtemp(prefix="roomcal_setup_selftest_"))
    measurements_dir = tmp / "measurements"
    setups_dir = tmp / "setups"

    try:
        pos_a = make_fake_position(freqs, np.zeros_like(freqs))
        pos_b = make_fake_position(freqs, mic_b_deviation)
        save_measurement(measurements_dir / "posA", pos_a, np.zeros(10), FS, {"label": "posA"})
        save_measurement(measurements_dir / "posB", pos_b, np.zeros(10), FS, {"label": "posB"})

        chain_a = ChainComponents(
            mic="AT4050-omni", mic_calibration_confidence="model-chart-only",
            preamp="Apollo8-ch1", power_amp="unknown-amp", speakers="mains",
        )
        chain_b = ChainComponents(
            mic="WA84-omni", mic_calibration_confidence="model-chart-only",
            preamp="Apollo8-ch1", power_amp="unknown-amp", speakers="mains",
        )

        setup_a, measured_a, correction_a, bands_a = build_setup("setupA", chain_a, measurements_dir, ["posA"], fs=FS)
        setup_b, measured_b, correction_b, bands_b = build_setup("setupB", chain_b, measurements_dir, ["posB"], fs=FS)

        save_setup(setups_dir, setup_a, measured_a, correction_a, bands_a)
        save_setup(setups_dir, setup_b, measured_b, correction_b, bands_b)

        checks = []

        checks.append(("list_setups finds both", set(list_setups(setups_dir)) == {"setupA", "setupB"}))

        loaded_setup_a, loaded_measured_a, loaded_correction_a, loaded_bands_a = load_setup(setups_dir, "setupA")
        checks.append(("round-trip: setup metadata", loaded_setup_a.chain == chain_a and loaded_setup_a.position_labels == ["posA"]))
        checks.append(("round-trip: measured curve", np.allclose(loaded_measured_a.mag_db, measured_a.mag_db)))
        checks.append(("round-trip: correction curve", np.allclose(loaded_correction_a.correction_db, correction_a.correction_db)))
        checks.append(("round-trip: confidence labels", np.array_equal(loaded_correction_a.confidence, correction_a.confidence)))
        checks.append(("round-trip: band count", len(loaded_bands_a) == len(bands_a)))
        if bands_a:
            checks.append(("round-trip: band coefficients", all(
                np.allclose(lb.b, ob.b) and np.allclose(lb.a, ob.a)
                for lb, ob in zip(loaded_bands_a, bands_a)
            )))

        # Mic cross-calibration check: diff should recover the known mic_b_deviation
        # shape (build_setup smooths to 1/12 octave and normalizes first, so expect
        # a close-but-not-exact match, not bit-identical recovery).
        diff = diff_measured(setups_dir, "setupA", "setupB")
        # diff = measured_a - measured_b ~= -mic_b_deviation (mic A has zero deviation
        # by construction, both share the same underlying true_room_shape which cancels)
        recovered = -diff.mag_db
        band_mask = (diff.freqs >= 40) & (diff.freqs <= 18_000)
        error = recovered[band_mask] - mic_b_deviation[band_mask]
        max_err = float(np.max(np.abs(error)))
        rms_err = float(np.sqrt(np.mean(error**2)))
        print(f"mic-diff recovery: max_err={max_err:.3f} dB, rms_err={rms_err:.3f} dB")
        checks.append(("mic cross-calibration diff recovers known deviation", max_err < 2.5 and rms_err < 0.6))

        passed = all(ok for _, ok in checks)
        for name, ok in checks:
            print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        print("OVERALL:", "PASS" if passed else "FAIL")
        return passed
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(0 if run() else 1)
