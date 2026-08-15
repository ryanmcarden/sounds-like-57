"""Frequency-domain deconvolution to recover an impulse response from a
sine-sweep measurement.

This is the frequency-domain form of the same technique Farina's time-domain
inverse-filter method achieves: H(f) = Y(f) * conj(X(f)) / (|X(f)|^2 + eps),
IR = IFFT(H(f)). Doing it as a direct spectral division/regularization is
easier to verify correct than reconstructing the exact time-domain inverse
sweep with its amplitude envelope, and is numerically equivalent for a
digitally-generated reference sweep (X(f) is known exactly, not measured).
"""

from dataclasses import dataclass

import numpy as np

from .sweep import Sweep


@dataclass
class ImpulseResponse:
    ir: np.ndarray  # linear impulse response, ir[0] ~= direct arrival
    fs: int


def deconvolve(recorded: np.ndarray, sweep: Sweep, regularization: float = 1e-6) -> ImpulseResponse:
    """Deconvolve a recorded sweep capture against the known reference sweep.

    `recorded` should include the sweep plus a trailing silence/tail long enough
    to capture the room's decay (reverb tail) after the sweep ends -- e.g. record
    for sweep.duration + 1-2s. Linear (non-circular) deconvolution is achieved by
    zero-padding both signals to len(recorded) + len(sweep) - 1 before the FFT.

    `regularization` guards only against literal division-by-near-zero at the
    extreme edges of the swept band -- it is not a general noise suppressor.
    Because it's applied as a fixed fraction of max(|X|^2), and an exponential
    sweep's spectrum is far from flat (much less energy per Hz at the high end
    than the low end), too large a value damps high frequencies disproportionately
    relative to low ones -- e.g. 1e-3 here produced a ~6 dB error by 15-18 kHz
    against a known-filter self-test even with a clean (noiseless) signal, while
    1e-6 held to ~0.1 dB. Keep this small; if real captures need more noise
    robustness, prefer averaging multiple sweep repetitions before this step
    over raising this value.
    """
    recorded = np.asarray(recorded).reshape(-1)

    n_linear = len(recorded) + sweep.n_samples - 1
    n_fft = 1 << (n_linear - 1).bit_length()  # next power of 2, for speed

    X = np.fft.rfft(sweep.signal, n=n_fft)
    Y = np.fft.rfft(recorded, n=n_fft)

    power = np.abs(X) ** 2
    eps = regularization * np.max(power)
    H = (Y * np.conj(X)) / (power + eps)

    ir = np.fft.irfft(H, n=n_fft)
    ir = ir[:n_linear]

    return ImpulseResponse(ir=ir, fs=sweep.fs)


def trim_impulse_response(
    impulse: ImpulseResponse,
    pre_peak_s: float = 0.005,
    post_peak_s: float = 0.5,
) -> ImpulseResponse:
    """Window the IR around its main peak (direct arrival) to drop unrelated
    energy before it and limit how much of the reverb tail is analyzed.

    A short post_peak_s (e.g. a few tens of ms) approximates a quasi-anechoic
    window for isolating speaker response from room reflections; a longer one
    (hundreds of ms) captures the full in-room response including room modes.
    Callers should choose based on what they're trying to measure.
    """
    peak_idx = int(np.argmax(np.abs(impulse.ir)))
    pre = int(round(pre_peak_s * impulse.fs))
    post = int(round(post_peak_s * impulse.fs))
    start = max(0, peak_idx - pre)
    end = min(len(impulse.ir), peak_idx + post)
    return ImpulseResponse(ir=impulse.ir[start:end], fs=impulse.fs)
