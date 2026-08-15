"""Save/load a measured FrequencyResponse plus metadata to a directory.

This is the persistence primitive the Setup profile system (plan step 6) will
build on -- a Setup bundles several of these (one per mic-position capture)
plus which mic-calibration/chain-reference data applied. Keeping it as its own
small module now means record_measurement.py, combine_positions.py, and the
future Setup layer all read/write the same on-disk format instead of each
inventing one.
"""

import json
from pathlib import Path

import numpy as np
import soundfile as sf

from .analysis import FrequencyResponse


def save_measurement(
    out_dir: Path,
    response: FrequencyResponse,
    recorded_audio: np.ndarray,
    fs: int,
    metadata: dict,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    np.savez(out_dir / "response.npz", freqs=response.freqs, mag_db=response.mag_db)
    np.save(out_dir / "recorded.npy", recorded_audio)
    # WAV alongside the .npy so the exact captured audio can be loaded directly
    # into REW (or any other tool) for a cross-check against the same file,
    # rather than needing a second, position-sensitive physical measurement.
    sf.write(out_dir / "recorded.wav", recorded_audio, fs, subtype="FLOAT")
    with open(out_dir / "metadata.json", "w") as f:
        json.dump({**metadata, "fs": fs}, f, indent=2)


def load_response(out_dir: Path) -> FrequencyResponse:
    data = np.load(out_dir / "response.npz")
    return FrequencyResponse(freqs=data["freqs"], mag_db=data["mag_db"])


def load_metadata(out_dir: Path) -> dict:
    with open(out_dir / "metadata.json") as f:
        return json.load(f)
