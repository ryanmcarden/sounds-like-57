"""Exponential (log) sine sweep generation for swept-sine room/speaker measurement.

Uses an exponential sweep because it spends equal time per octave, which keeps
signal-to-noise ratio roughly even across the audible band (unlike a linear sweep,
which buries the low end in noise) and lets harmonic distortion products separate
cleanly from the linear impulse response after deconvolution.
"""

from dataclasses import dataclass

import numpy as np


@dataclass
class Sweep:
    signal: np.ndarray  # mono float64 in [-1, 1], the sweep itself (no silence)
    fs: int
    f1: float
    f2: float
    duration: float

    @property
    def n_samples(self) -> int:
        return len(self.signal)


def generate_sweep(
    f1: float = 20.0,
    f2: float = 20_000.0,
    duration: float = 6.0,
    fs: int = 48_000,
    fade_ms: float = 20.0,
    amplitude: float = 0.5,
) -> Sweep:
    """Generate an exponential sine sweep from f1 to f2 Hz over `duration` seconds.

    amplitude defaults to 0.5 (not 1.0) to leave headroom for room gain and avoid
    clipping the power amp/speakers on playback.
    """
    if not (0 < f1 < f2):
        raise ValueError(f"require 0 < f1 < f2, got f1={f1}, f2={f2}")
    if fs <= 2 * f2:
        raise ValueError(f"sample rate {fs} too low for f2={f2} (Nyquist violation)")

    n = int(round(duration * fs))
    t = np.arange(n) / fs
    T = n / fs

    R = np.log(f2 / f1)
    K = T * 2 * np.pi * f1 / R
    L = T / R
    sweep = np.sin(K * (np.exp(t / L) - 1.0))

    _apply_fade(sweep, fs, fade_ms)
    sweep *= amplitude

    return Sweep(signal=sweep, fs=fs, f1=f1, f2=f2, duration=T)


def _apply_fade(signal: np.ndarray, fs: int, fade_ms: float) -> None:
    """In-place Hann fade-in/out to avoid clicks/spectral splatter at the edges."""
    n_fade = int(round(fade_ms / 1000.0 * fs))
    if n_fade <= 0 or 2 * n_fade >= len(signal):
        return
    window = np.hanning(2 * n_fade)
    signal[:n_fade] *= window[:n_fade]
    signal[-n_fade:] *= window[n_fade:]
