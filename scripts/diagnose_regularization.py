"""Diagnostic: re-run deconvolution on an already-captured real measurement
at several regularization values, to check whether high-frequency
jaggedness (seen in real captures, absent in the clean synthetic self-test)
is deconvolution noise amplification -- dividing by near-zero reference
spectrum energy at frequencies where the log sweep has little energy --
rather than genuine room/speaker content.

Deliberately plots the UNSMOOTHED response: smoothing would mask exactly
the effect we're trying to see.

Usage:
    python scripts/diagnose_regularization.py measurements/rew_check2
"""

import argparse
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roomcal.analysis import magnitude_response, normalize_to_band
from roomcal.deconvolve import deconvolve, trim_impulse_response
from roomcal.io import load_metadata
from roomcal.plotting import plot_responses
from roomcal.sweep import generate_sweep


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("measurement_dir", type=Path, help="e.g. measurements/rew_check2")
    parser.add_argument("--full-decay-window", type=float, default=1.5)
    parser.add_argument(
        "--regularizations", type=float, nargs="+",
        default=[1e-6, 1e-5, 1e-4, 1e-3, 1e-2],
    )
    args = parser.parse_args()

    meta = load_metadata(args.measurement_dir)
    recorded = np.load(args.measurement_dir / "recorded.npy")

    sweep = generate_sweep(f1=meta["f1"], f2=meta["f2"], duration=meta["duration"], fs=meta["fs"])

    curves = {}
    for reg in args.regularizations:
        impulse = deconvolve(recorded, sweep, regularization=reg)
        trimmed = trim_impulse_response(impulse, pre_peak_s=0.005, post_peak_s=args.full_decay_window)
        response = magnitude_response(trimmed)
        response_norm = normalize_to_band(response)
        curves[f"reg={reg:.0e}"] = response_norm

    out_path = args.measurement_dir / "regularization_sweep.png"
    plot_responses(curves, title=f"Regularization sweep (unsmoothed): {args.measurement_dir.name}", out_path=str(out_path))
    print(f"Saved comparison plot to {out_path}")


if __name__ == "__main__":
    main()
