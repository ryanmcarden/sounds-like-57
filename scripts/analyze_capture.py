"""Analyze an already-captured WAV file against known sweep parameters --
no live audio device access needed, unlike record_measurement.py.

This is the "record" half of testing whether the plugin's correction
actually works: after playing generate_sweep_wav.py's output through the
corrected monitor path in Luna (with a second DAW track recording the mic
response) and exporting/bouncing that recording, run this script on the
result. It saves a position-capture-compatible measurement (same format as
record_measurement.py), so it can be wrapped into a Setup via
`manage_setups.py create` and compared against the original uncorrected
measurement with `manage_setups.py compare` -- if the correction is working,
the new curve should measure flatter, particularly above 300 Hz where
boosts/cuts are actually active.

Usage:
    python scripts/analyze_capture.py captured.wav --label corrected_test \\
        --f1 15 --f2 22000 --duration 12 --out-dir measurements/
"""

import argparse
import sys
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roomcal.analysis import magnitude_response, normalize_to_band, smooth_fractional_octave
from roomcal.capture import check_capture_quality
from roomcal.deconvolve import deconvolve, trim_impulse_response
from roomcal.io import save_measurement
from roomcal.plotting import plot_responses
from roomcal.sweep import generate_sweep


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("wav_path", type=Path, help="captured WAV to analyze (first channel used if multi-channel)")
    parser.add_argument("--label", type=str, required=True)
    parser.add_argument("--fs", type=int, default=48_000)
    parser.add_argument("--f1", type=float, default=15.0)
    parser.add_argument("--f2", type=float, default=22_000.0)
    parser.add_argument("--duration", type=float, default=12.0)
    parser.add_argument("--amplitude", type=float, default=0.5)
    parser.add_argument("--full-decay-window", type=float, default=1.5)
    parser.add_argument("--out-dir", type=Path, default=Path("measurements"))
    args = parser.parse_args()

    recorded, file_fs = sf.read(args.wav_path)
    if recorded.ndim > 1:
        recorded = recorded[:, 0]
    if file_fs != args.fs:
        print(f"WARNING: file sample rate ({file_fs}) doesn't match --fs ({args.fs}) -- "
              f"pass --fs {file_fs} explicitly or re-export at the expected rate.")

    sweep = generate_sweep(f1=args.f1, f2=args.f2, duration=args.duration, fs=args.fs, amplitude=args.amplitude)
    check_capture_quality(recorded, sweep.n_samples)

    impulse = deconvolve(recorded, sweep)
    trimmed = trim_impulse_response(impulse, pre_peak_s=0.005, post_peak_s=args.full_decay_window)
    response = magnitude_response(trimmed)
    response_norm = normalize_to_band(response)
    response_smoothed = smooth_fractional_octave(response_norm, fraction=12)

    out_dir = args.out_dir / args.label
    save_measurement(
        out_dir, response_norm, recorded, args.fs,
        metadata={
            "label": args.label, "f1": args.f1, "f2": args.f2, "duration": args.duration,
            "source_wav": str(args.wav_path),
        },
    )
    plot_responses(
        {"measured (unsmoothed)": response_norm, "measured (1/12 oct)": response_smoothed},
        title=f"Measured response: {args.label}",
        out_path=str(out_dir / "plot.png"),
    )
    print(f"Saved measurement to {out_dir}")


if __name__ == "__main__":
    main()
