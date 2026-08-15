"""Walk through a full multi-position capture sequence for one speaker and
build the resulting Setup, in one repeatable command -- instead of manually
running record_measurement.py once per position and manage_setups.py create
by hand each time.

Usage example (matches the left-speaker Setup built manually earlier):
    python scripts/guided_capture.py mains_left \\
        --output-device 3 --input-device 3 --input-channel 1 --output-channel 1 \\
        --positions center micleft micright \\
        --mic AT4050-omni --mic-confidence model-chart-only \\
        --preamp Apollo8-ch1 --power-amp unknown --speakers left

For each position, it prompts you to move the mic and press Enter, captures,
prints the peak/SNR/warnings immediately (same as record_measurement.py), and
after the last position automatically builds and saves the Setup.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roomcal.analysis import magnitude_response, normalize_to_band
from roomcal.capture import check_capture_quality, play_and_record
from roomcal.deconvolve import deconvolve, trim_impulse_response
from roomcal.io import save_measurement
from roomcal.plotting import plot_responses
from roomcal.setup import ChainComponents, build_setup, save_setup
from roomcal.sweep import generate_sweep


def capture_one_position(args: argparse.Namespace, label: str) -> None:
    sweep = generate_sweep(f1=args.f1, f2=args.f2, duration=args.duration, fs=args.fs, amplitude=args.amplitude)

    print(f"\nPosition '{label}': move the mic there now.")
    input("Press Enter when ready to capture...")

    print(f"Playing {sweep.duration:.1f}s sweep out channel {args.output_channel}, "
          f"recording from input channel {args.input_channel}...")
    recorded = play_and_record(
        sweep.signal, args.fs, args.output_device, args.input_device,
        args.input_channel, args.output_channel, args.tail
    )
    check_capture_quality(recorded, sweep.n_samples)

    impulse = deconvolve(recorded, sweep)
    trimmed = trim_impulse_response(impulse, pre_peak_s=0.005, post_peak_s=args.full_decay_window)
    response = magnitude_response(trimmed)
    response_norm = normalize_to_band(response)

    out_dir = args.measurements_dir / label
    save_measurement(
        out_dir, response_norm, recorded, args.fs,
        metadata={
            "label": label, "f1": args.f1, "f2": args.f2, "duration": args.duration,
            "input_device": args.input_device, "output_device": args.output_device,
            "input_channel": args.input_channel, "output_channel": args.output_channel,
        },
    )
    plot_responses({"measured": response_norm}, title=f"Measured response: {label}", out_path=str(out_dir / "plot.png"))
    print(f"Saved to {out_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("setup_name")
    parser.add_argument("--positions", nargs="+", required=True,
                         help="short names for each mic position, e.g. center micleft micright")
    parser.add_argument("--output-device", type=int, required=True)
    parser.add_argument("--input-device", type=int, required=True)
    parser.add_argument("--input-channel", type=int, default=1)
    parser.add_argument("--output-channel", type=int, default=1)
    parser.add_argument("--fs", type=int, default=48_000)
    parser.add_argument("--f1", type=float, default=15.0)
    parser.add_argument("--f2", type=float, default=22_000.0)
    parser.add_argument("--duration", type=float, default=12.0)
    parser.add_argument("--tail", type=float, default=2.0)
    parser.add_argument("--amplitude", type=float, default=0.5)
    parser.add_argument("--full-decay-window", type=float, default=1.5)
    parser.add_argument("--measurements-dir", type=Path, default=Path("measurements"))
    parser.add_argument("--setups-dir", type=Path, default=Path("setups"))

    parser.add_argument("--mic", required=True)
    parser.add_argument("--mic-confidence", required=True)
    parser.add_argument("--preamp", required=True)
    parser.add_argument("--power-amp", required=True)
    parser.add_argument("--speakers", required=True)
    parser.add_argument("--power-amp-reference", default="unverified-assumed-flat")
    parser.add_argument("--speaker-reference", default="unverified-assumed-flat")
    parser.add_argument("--notes", default="")

    args = parser.parse_args()

    position_labels = [f"{args.setup_name}_{p}" for p in args.positions]
    for label in position_labels:
        capture_one_position(args, label)

    chain = ChainComponents(
        mic=args.mic, mic_calibration_confidence=args.mic_confidence, preamp=args.preamp,
        power_amp=args.power_amp, speakers=args.speakers,
        power_amp_reference=args.power_amp_reference, speaker_reference=args.speaker_reference,
    )
    setup, measured, correction, bands = build_setup(
        name=args.setup_name, chain=chain, measurements_dir=args.measurements_dir,
        position_labels=position_labels, notes=args.notes, fs=args.fs,
    )
    out_dir = save_setup(args.setups_dir, setup, measured, correction, bands)
    print(f"\nBuilt Setup '{args.setup_name}' from {len(position_labels)} positions -> {out_dir}")
    print(f"  {len(bands)} bands fitted")


if __name__ == "__main__":
    main()
