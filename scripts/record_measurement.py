"""Play a sweep through a chosen output device, record it via a chosen input
device (mic + preamp), and run it through the measurement pipeline.

This is the real-hardware counterpart to self_test.py -- self_test.py proved
the deconvolution/analysis math is correct against a known filter; this script
is what actually talks to the Apollo 8 + AT4050/WA84. It cannot be exercised
in this sandbox (no audio hardware here), so treat the first real run as a
verification step in its own right: sanity-check the plot looks physically
reasonable (smooth-ish curve, no flat-lined clipping, noise floor well below
the signal) before trusting any measurement it produces.

Usage:
    python scripts/record_measurement.py --list-devices
    python scripts/record_measurement.py --output-device 5 --input-device 5 \\
        --input-channel 1 --label "AT4050_omni_mainpos" --out-dir measurements/
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import sounddevice as sd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from roomcal.analysis import magnitude_response, normalize_to_band, smooth_fractional_octave
from roomcal.deconvolve import deconvolve, trim_impulse_response
from roomcal.io import save_measurement
from roomcal.plotting import plot_responses
from roomcal.sweep import generate_sweep


def list_devices() -> None:
    print(sd.query_devices())


def play_and_record(
    sweep_signal: np.ndarray,
    fs: int,
    output_device: int,
    input_device: int,
    input_channel: int,
    output_channel: int,
    tail_s: float,
) -> np.ndarray:
    """Play the sweep and record simultaneously. Blocks until done.

    Records for len(sweep_signal) + tail_s*fs samples so the room's decay
    after the sweep ends is captured too -- required for deconvolve() to
    recover the reverb tail, not just the direct arrival.

    output_channel matters on a multi-output interface like the Apollo 8 (32
    channels) -- without an explicit mapping, playback defaults to the
    device's first channel, which may not be the one actually patched to the
    Big Knob/monitor path.
    """
    tail_samples = int(round(tail_s * fs))
    play_buffer = np.concatenate([sweep_signal, np.zeros(tail_samples)]).astype(np.float32)

    recorded = sd.playrec(
        play_buffer,
        samplerate=fs,
        input_mapping=[input_channel],  # channels= is silently ignored when mapping is given
        output_mapping=[output_channel],
        device=(input_device, output_device),
        blocking=True,
    )
    sd.wait()
    return recorded.reshape(-1)


def check_capture_quality(recorded: np.ndarray, sweep_n_samples: int) -> None:
    """Cheap sanity checks before trusting a capture -- catches the most
    common real-world failure modes (wrong device, clipping, no signal)."""
    peak = float(np.max(np.abs(recorded)))
    sweep_region = recorded[: sweep_n_samples]
    tail_region = recorded[sweep_n_samples:]
    sweep_rms = float(np.sqrt(np.mean(sweep_region**2))) if len(sweep_region) else 0.0
    noise_rms = float(np.sqrt(np.mean(tail_region**2))) if len(tail_region) else 1e-12

    if peak < 1e-4:
        print("WARNING: captured signal is near-silent -- check input device/channel and gain.")
    if peak >= 0.999:
        print("WARNING: capture appears clipped (peak >= 0.999) -- reduce input gain or sweep amplitude.")
    snr_db = 20 * np.log10(max(sweep_rms, 1e-12) / max(noise_rms, 1e-12))
    print(f"capture peak: {peak:.3f}, estimated SNR: {snr_db:.1f} dB")
    if snr_db < 20:
        print("WARNING: SNR looks low for a reliable measurement (<20 dB) -- "
              "check mic gain, background noise, or move mic closer.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list-devices", action="store_true")
    parser.add_argument("--output-device", type=int, help="sounddevice output device index")
    parser.add_argument("--input-device", type=int, help="sounddevice input device index")
    parser.add_argument("--input-channel", type=int, default=1, help="1-based input channel on the input device")
    parser.add_argument("--output-channel", type=int, default=1, help="1-based output channel on the output device")
    parser.add_argument("--fs", type=int, default=48_000)
    parser.add_argument("--f1", type=float, default=15.0, help="sweep start freq (Hz); kept below 20 Hz as a guard band")
    parser.add_argument("--f2", type=float, default=22_000.0, help="sweep end freq (Hz); kept below fs/2 as a guard band")
    parser.add_argument("--duration", type=float, default=6.0, help="sweep duration (s)")
    parser.add_argument("--tail", type=float, default=2.0, help="silence recorded after the sweep, for room decay (s)")
    parser.add_argument("--amplitude", type=float, default=0.5, help="sweep playback amplitude, 0-1 (leave headroom)")
    parser.add_argument("--label", type=str, default="measurement", help="name for this capture, e.g. mic+position")
    parser.add_argument("--out-dir", type=Path, default=Path("measurements"))
    parser.add_argument("--full-decay-window", type=float, default=1.5,
                         help="seconds of IR after the peak to analyze -- long enough for room-mode "
                              "decay (unlike the short quasi-anechoic window a speaker-only measurement would use)")
    args = parser.parse_args()

    if args.list_devices:
        list_devices()
        return
    if args.output_device is None or args.input_device is None:
        parser.error("--output-device and --input-device are required (use --list-devices to find indices)")

    sweep = generate_sweep(f1=args.f1, f2=args.f2, duration=args.duration, fs=args.fs, amplitude=args.amplitude)

    print(f"Playing {sweep.duration:.1f}s sweep ({args.f1:.0f}-{args.f2:.0f} Hz) out channel {args.output_channel} "
          f"+ {args.tail:.1f}s tail, recording from device {args.input_device} channel {args.input_channel}...")
    recorded = play_and_record(
        sweep.signal, args.fs, args.output_device, args.input_device,
        args.input_channel, args.output_channel, args.tail
    )
    check_capture_quality(recorded, sweep.n_samples)

    impulse = deconvolve(recorded, sweep)
    trimmed = trim_impulse_response(impulse, pre_peak_s=0.005, post_peak_s=args.full_decay_window)
    response = magnitude_response(trimmed)
    response_norm = normalize_to_band(response)
    response_smoothed = smooth_fractional_octave(response_norm, fraction=12)

    out_dir = args.out_dir / args.label
    save_measurement(
        out_dir,
        response_norm,
        recorded,
        args.fs,
        metadata={
            "label": args.label,
            "f1": args.f1,
            "f2": args.f2,
            "duration": args.duration,
            "input_device": args.input_device,
            "output_device": args.output_device,
            "input_channel": args.input_channel,
            "output_channel": args.output_channel,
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
