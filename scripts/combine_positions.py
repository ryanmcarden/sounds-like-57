"""Energy-average multiple mic-position measurements into one representative
in-room curve.

Required per the plan: a single-point measurement chases room modes (a few
inches of mic movement can swing 10+ dB at some frequencies), so a correction
should be built from multiple positions across the mix sweet spot, averaged in
the power domain (see roomcal.analysis.energy_average -- dB-averaging would
bias the result toward nulls).

Usage:
    python scripts/record_measurement.py --label pos1 ...
    python scripts/record_measurement.py --label pos2 ...
    python scripts/record_measurement.py --label pos3 ...
    python scripts/combine_positions.py --out-dir measurements/ pos1 pos2 pos3
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roomcal.analysis import energy_average, smooth_fractional_octave
from roomcal.io import load_response
from roomcal.plotting import plot_responses


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("labels", nargs="+", help="measurement labels to combine (must share the same frequency grid)")
    parser.add_argument("--out-dir", type=Path, default=Path("measurements"))
    parser.add_argument("--combined-label", type=str, default="combined")
    args = parser.parse_args()

    responses = [load_response(args.out_dir / label) for label in args.labels]
    combined = energy_average(responses)
    combined_smoothed = smooth_fractional_octave(combined, fraction=12)

    curves = {label: load_response(args.out_dir / label) for label in args.labels}
    curves["combined (energy avg)"] = combined_smoothed

    out_path = args.out_dir / f"{args.combined_label}.png"
    plot_responses(curves, title=f"Combined response: {', '.join(args.labels)}", out_path=str(out_path))
    print(f"Combined {len(args.labels)} positions -> {out_path}")


if __name__ == "__main__":
    main()
