"""A Setup bundles the playback-chain identity (mic, preamp, power amp,
speakers) with the position captures measured under it and the resulting
correction -- the persistence unit the plan calls for (build-order step 6),
so switching between mic/amp/speaker combinations, or re-measuring later to
check for drift, is a save/recall operation instead of a re-derivation.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .analysis import FrequencyResponse, energy_average, normalize_to_band, smooth_fractional_octave
from .correction import BiquadBand, CorrectionConfig, CorrectionCurve, compute_correction, fit_graphic_eq
from .io import load_response


@dataclass
class ChainComponents:
    """Each field is a free-text identifier (e.g. "AT4050-omni", "Apollo8-ch1",
    "power-amp-model-x", "mains"). `*_reference` fields record whether a
    published spec was actually found for that link (plan step 2) so a Setup
    doesn't silently conflate "verified flat" with "assumed flat"."""

    mic: str
    mic_calibration_confidence: str  # e.g. "model-chart-only" or "cross-checked-vs-<other mic>"
    preamp: str
    power_amp: str
    speakers: str
    power_amp_reference: str = "unverified-assumed-flat"
    speaker_reference: str = "unverified-assumed-flat"


@dataclass
class Setup:
    name: str
    chain: ChainComponents
    position_labels: list[str]
    created_at: str
    notes: str = ""
    fs: int = 48_000


def _setup_dir(base_dir: Path, name: str) -> Path:
    return base_dir / name


def build_setup(
    name: str,
    chain: ChainComponents,
    measurements_dir: Path,
    position_labels: list[str],
    correction_config: CorrectionConfig = CorrectionConfig(),
    fs: int = 48_000,
    notes: str = "",
) -> tuple[Setup, FrequencyResponse, CorrectionCurve, list[BiquadBand]]:
    """Load the named position captures (from record_measurement.py, one
    subdirectory per label under measurements_dir), energy-average them
    (roomcal.analysis.energy_average -- power domain, not dB domain, so the
    average doesn't get biased toward nulls), and compute the correction
    curve + biquad bank. Returns everything needed to save_setup()."""
    if not position_labels:
        raise ValueError("a Setup needs at least one measured position")

    responses = [load_response(measurements_dir / label) for label in position_labels]
    combined = energy_average(responses)
    combined_smoothed = smooth_fractional_octave(normalize_to_band(combined), fraction=12)

    correction = compute_correction(combined_smoothed, correction_config)
    bands = fit_graphic_eq(correction, correction_config, fs)

    setup = Setup(
        name=name,
        chain=chain,
        position_labels=list(position_labels),
        created_at=datetime.now(timezone.utc).isoformat(),
        notes=notes,
        fs=fs,
    )
    return setup, combined_smoothed, correction, bands


def save_setup(
    base_dir: Path,
    setup: Setup,
    measured: FrequencyResponse,
    correction: CorrectionCurve,
    bands: list[BiquadBand],
) -> Path:
    out_dir = _setup_dir(base_dir, setup.name)
    out_dir.mkdir(parents=True, exist_ok=True)

    with open(out_dir / "setup.json", "w") as f:
        json.dump(asdict(setup), f, indent=2)

    np.savez(out_dir / "measured.npz", freqs=measured.freqs, mag_db=measured.mag_db)
    np.savez(
        out_dir / "correction.npz",
        freqs=correction.freqs,
        correction_db=correction.correction_db,
        confidence=correction.confidence,
    )
    bands_data = [
        {
            "freq": b.freq, "gain_db": b.gain_db, "q": b.q, "confidence": b.confidence,
            "b": b.b.tolist(), "a": b.a.tolist(),
        }
        for b in bands
    ]
    with open(out_dir / "bands.json", "w") as f:
        json.dump(bands_data, f, indent=2)

    return out_dir


def load_setup(base_dir: Path, name: str) -> tuple[Setup, FrequencyResponse, CorrectionCurve, list[BiquadBand]]:
    out_dir = _setup_dir(base_dir, name)

    with open(out_dir / "setup.json") as f:
        setup_data = json.load(f)
    setup = Setup(
        name=setup_data["name"],
        chain=ChainComponents(**setup_data["chain"]),
        position_labels=setup_data["position_labels"],
        created_at=setup_data["created_at"],
        notes=setup_data.get("notes", ""),
        fs=setup_data.get("fs", 48_000),
    )

    m = np.load(out_dir / "measured.npz")
    measured = FrequencyResponse(freqs=m["freqs"], mag_db=m["mag_db"])

    c = np.load(out_dir / "correction.npz")
    correction = CorrectionCurve(freqs=c["freqs"], correction_db=c["correction_db"], confidence=c["confidence"])

    with open(out_dir / "bands.json") as f:
        bands_data = json.load(f)
    bands = [
        BiquadBand(
            freq=bd["freq"], gain_db=bd["gain_db"], q=bd["q"], confidence=bd["confidence"],
            b=np.array(bd["b"]), a=np.array(bd["a"]),
        )
        for bd in bands_data
    ]

    return setup, measured, correction, bands


def save_stereo_correction(base_dir: Path, left_name: str, right_name: str, out_path: Path) -> Path:
    """Combine two Setups' fitted bands into one stereo correction file the
    plugin loads in a single action, instead of two separate files. Each
    side keeps its own independent band list under "left"/"right" keys --
    this is packaging, not a merge of the two corrections into one curve
    (that would defeat the point: left/right speakers measure differently,
    e.g. mains_left vs mains_right showed a +2-3 dB vs +8 dB peak at the
    same frequency, and each channel needs its own correction applied)."""

    def serialize(bands: list[BiquadBand]) -> list[dict]:
        return [
            {
                "freq": b.freq, "gain_db": b.gain_db, "q": b.q, "confidence": b.confidence,
                "b": b.b.tolist(), "a": b.a.tolist(),
            }
            for b in bands
        ]

    _, _, _, bands_left = load_setup(base_dir, left_name)
    _, _, _, bands_right = load_setup(base_dir, right_name)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        json.dump({"left": serialize(bands_left), "right": serialize(bands_right)}, f, indent=2)
    return out_path


def list_setups(base_dir: Path) -> list[str]:
    if not base_dir.exists():
        return []
    return sorted(p.name for p in base_dir.iterdir() if p.is_dir() and (p / "setup.json").exists())


def diff_measured(base_dir: Path, name_a: str, name_b: str) -> FrequencyResponse:
    """measured(a) - measured(b), in dB. This is the mic-to-mic (or any two
    Setups') variance check the plan calls for: run it on two Setups that
    differ only in mic to get an actual number for mic calibration error,
    instead of trusting a published chart at face value."""
    _, measured_a, _, _ = load_setup(base_dir, name_a)
    _, measured_b, _, _ = load_setup(base_dir, name_b)
    mag_b = (
        measured_b.mag_db
        if np.array_equal(measured_a.freqs, measured_b.freqs)
        else np.interp(measured_a.freqs, measured_b.freqs, measured_b.mag_db)
    )
    return FrequencyResponse(freqs=measured_a.freqs, mag_db=measured_a.mag_db - mag_b)
