"""CLI for the Setup save/recall layer: build a Setup from saved position
captures (see record_measurement.py), list/describe saved Setups, and compare
two Setups' measured curves (the mic cross-calibration workflow).

Usage:
    python scripts/record_measurement.py --label posA_AT4050 ...
    python scripts/record_measurement.py --label posA_WA84 ...

    python scripts/manage_setups.py create mains_at4050 \\
        --mic AT4050-omni --mic-confidence model-chart-only \\
        --preamp Apollo8-ch1 --power-amp "unknown-amp" --speakers mains \\
        --positions posA_AT4050

    python scripts/manage_setups.py create mains_wa84 \\
        --mic WA84-omni --mic-confidence model-chart-only \\
        --preamp Apollo8-ch1 --power-amp "unknown-amp" --speakers mains \\
        --positions posA_WA84

    python scripts/manage_setups.py list
    python scripts/manage_setups.py describe mains_at4050
    python scripts/manage_setups.py compare mains_at4050 mains_wa84
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roomcal.analysis import FrequencyResponse
from roomcal.plotting import plot_responses
from roomcal.setup import (
    ChainComponents,
    build_setup,
    diff_measured,
    list_setups,
    load_setup,
    save_setup,
    save_stereo_correction,
)


def cmd_create(args: argparse.Namespace) -> None:
    chain = ChainComponents(
        mic=args.mic,
        mic_calibration_confidence=args.mic_confidence,
        preamp=args.preamp,
        power_amp=args.power_amp,
        speakers=args.speakers,
        power_amp_reference=args.power_amp_reference,
        speaker_reference=args.speaker_reference,
    )
    setup, measured, correction, bands = build_setup(
        name=args.name,
        chain=chain,
        measurements_dir=args.measurements_dir,
        position_labels=args.positions,
        notes=args.notes,
    )
    out_dir = save_setup(args.setups_dir, setup, measured, correction, bands)

    conf_counts = Counter(str(c) for c in correction.confidence)
    print(f"Saved Setup '{args.name}' to {out_dir}")
    print(f"  positions: {', '.join(args.positions)}")
    print(f"  bands fitted: {len(bands)}")
    print(f"  confidence breakdown (freq bins): {dict(conf_counts)}")

    plot_responses(
        {"measured": measured, "correction": FrequencyResponse(freqs=correction.freqs, mag_db=correction.correction_db)},
        title=f"Setup: {args.name}",
        out_path=str(out_dir / "plot.png"),
    )


def cmd_list(args: argparse.Namespace) -> None:
    names = list_setups(args.setups_dir)
    if not names:
        print(f"No Setups found in {args.setups_dir}")
        return
    for name in names:
        setup, _, _, bands = load_setup(args.setups_dir, name)
        print(f"{name:30s} mic={setup.chain.mic:15s} speakers={setup.chain.speakers:10s} "
              f"positions={len(setup.position_labels)} bands={len(bands)} created={setup.created_at}")


def cmd_describe(args: argparse.Namespace) -> None:
    setup, measured, correction, bands = load_setup(args.setups_dir, args.name)
    print(f"Setup: {setup.name}")
    print(f"  created: {setup.created_at}")
    print(f"  notes: {setup.notes or '(none)'}")
    print(f"  chain: {setup.chain}")
    print(f"  positions: {setup.position_labels}")
    print(f"  bands: {len(bands)}")
    conf_counts = Counter(str(c) for c in correction.confidence)
    print(f"  confidence breakdown (freq bins): {dict(conf_counts)}")
    if bands:
        boosts = [b for b in bands if b.gain_db > 0]
        cuts = [b for b in bands if b.gain_db < 0]
        print(f"  boost bands: {len(boosts)} (max +{max((b.gain_db for b in boosts), default=0):.1f} dB)")
        print(f"  cut bands:   {len(cuts)} (max {min((b.gain_db for b in cuts), default=0):.1f} dB)")


def cmd_compare(args: argparse.Namespace) -> None:
    diff = diff_measured(args.setups_dir, args.name_a, args.name_b)
    _, measured_a, _, _ = load_setup(args.setups_dir, args.name_a)
    _, measured_b, _, _ = load_setup(args.setups_dir, args.name_b)

    out_path = args.setups_dir / f"compare_{args.name_a}_vs_{args.name_b}.png"
    plot_responses(
        {args.name_a: measured_a, args.name_b: measured_b, "difference (A - B)": diff},
        title=f"Compare: {args.name_a} vs {args.name_b}",
        out_path=str(out_path),
    )
    band_mask = (diff.freqs >= 40) & (diff.freqs <= 18_000)
    max_diff = float(abs(diff.mag_db[band_mask]).max())
    print(f"Max |difference| in 40-18000 Hz: {max_diff:.2f} dB")
    print(f"Plot written to {out_path}")


def cmd_export_stereo(args: argparse.Namespace) -> None:
    out_path = save_stereo_correction(args.setups_dir, args.left, args.right, args.output)
    print(f"Wrote stereo correction ({args.left} + {args.right}) to {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--measurements-dir", type=Path, default=Path("measurements"))
    parser.add_argument("--setups-dir", type=Path, default=Path("setups"))
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser("create", help="build and save a Setup from position captures")
    p_create.add_argument("name")
    p_create.add_argument("--mic", required=True)
    p_create.add_argument("--mic-confidence", required=True, help='e.g. "model-chart-only" or "cross-checked-vs-WA84"')
    p_create.add_argument("--preamp", required=True)
    p_create.add_argument("--power-amp", required=True)
    p_create.add_argument("--speakers", required=True)
    p_create.add_argument("--power-amp-reference", default="unverified-assumed-flat")
    p_create.add_argument("--speaker-reference", default="unverified-assumed-flat")
    p_create.add_argument("--positions", nargs="+", required=True, help="position capture labels to combine")
    p_create.add_argument("--notes", default="")
    p_create.set_defaults(func=cmd_create)

    p_list = sub.add_parser("list", help="list saved Setups")
    p_list.set_defaults(func=cmd_list)

    p_describe = sub.add_parser("describe", help="show details of one Setup")
    p_describe.add_argument("name")
    p_describe.set_defaults(func=cmd_describe)

    p_compare = sub.add_parser("compare", help="diff two Setups' measured curves (e.g. mic cross-calibration)")
    p_compare.add_argument("name_a")
    p_compare.add_argument("name_b")
    p_compare.set_defaults(func=cmd_compare)

    p_export_stereo = sub.add_parser("export-stereo", help="combine two Setups into one stereo correction file for the plugin")
    p_export_stereo.add_argument("output", type=Path, help="path to write the combined JSON, e.g. setups/mains_stereo.json")
    p_export_stereo.add_argument("--left", required=True, help="Setup name to use for the left channel")
    p_export_stereo.add_argument("--right", required=True, help="Setup name to use for the right channel")
    p_export_stereo.set_defaults(func=cmd_export_stereo)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
