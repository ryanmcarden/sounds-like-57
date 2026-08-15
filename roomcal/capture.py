"""Play-and-record capture logic, shared between record_measurement.py
(single manual capture) and guided_capture.py (scripted multi-position
sequence) -- kept here instead of duplicated so both consumers stay in sync.
"""

from __future__ import annotations

import numpy as np
import sounddevice as sd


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


def check_capture_quality(recorded: np.ndarray, sweep_n_samples: int) -> str:
    """Cheap sanity checks before trusting a capture -- catches the most
    common real-world failure modes (wrong device, clipping, no signal).
    Returns the summary/warning text instead of only printing it, so callers
    doing a multi-capture sequence can log or collect it per position."""
    peak = float(np.max(np.abs(recorded)))
    sweep_region = recorded[: sweep_n_samples]
    tail_region = recorded[sweep_n_samples:]
    sweep_rms = float(np.sqrt(np.mean(sweep_region**2))) if len(sweep_region) else 0.0
    noise_rms = float(np.sqrt(np.mean(tail_region**2))) if len(tail_region) else 1e-12
    snr_db = 20 * np.log10(max(sweep_rms, 1e-12) / max(noise_rms, 1e-12))

    lines = [f"capture peak: {peak:.3f}, estimated SNR: {snr_db:.1f} dB"]
    if peak < 1e-4:
        lines.append("WARNING: captured signal is near-silent -- check input device/channel and gain.")
    if peak >= 0.999:
        lines.append("WARNING: capture appears clipped (peak >= 0.999) -- reduce input gain or sweep amplitude.")
    if snr_db < 20:
        lines.append("WARNING: SNR looks low for a reliable measurement (<20 dB) -- "
                      "check mic gain, background noise, or move mic closer.")

    text = "\n".join(lines)
    print(text)
    return text
