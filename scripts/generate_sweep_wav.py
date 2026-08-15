"""Generate a sweep WAV file for playback through a DAW track (e.g. import
into Luna on a track routed through the correction plugin), instead of
playing it directly via sounddevice like record_measurement.py does.

This is the "play" half of testing whether the plugin's correction actually
works: play this file through the corrected monitor path, record the mic
response on a separate DAW track, export that recording, then analyze it
with scripts/analyze_capture.py using the same parameters printed below.

Usage:
    python scripts/generate_sweep_wav.py sweep_test.wav --duration 12
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roomcal.sweep import generate_sweep


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fs", type=int, default=48_000)
    parser.add_argument("--f1", type=float, default=15.0)
    parser.add_argument("--f2", type=float, default=22_000.0)
    parser.add_argument("--duration", type=float, default=12.0)
    parser.add_argument("--tail", type=float, default=2.0, help="silence appended after the sweep, for room decay")
    parser.add_argument("--amplitude", type=float, default=0.5)
    args = parser.parse_args()

    sweep = generate_sweep(f1=args.f1, f2=args.f2, duration=args.duration, fs=args.fs, amplitude=args.amplitude)
    tail_samples = int(round(args.tail * args.fs))
    full = np.concatenate([sweep.signal, np.zeros(tail_samples)])

    args.output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(args.output, full, args.fs, subtype="FLOAT")
    print(f"Wrote {sweep.duration:.1f}s sweep ({args.f1:.0f}-{args.f2:.0f} Hz) + {args.tail:.1f}s tail to {args.output}")
    print(f"For analyze_capture.py, use: --f1 {args.f1} --f2 {args.f2} --duration {args.duration} --fs {args.fs}")


if __name__ == "__main__":
    main()
