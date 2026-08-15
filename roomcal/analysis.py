"""Turn an impulse response into a smoothed magnitude (frequency) response."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.ndimage import uniform_filter1d

from .deconvolve import ImpulseResponse


@dataclass
class FrequencyResponse:
    freqs: np.ndarray  # Hz, ascending, freqs[0] == 0
    mag_db: np.ndarray  # dB, same length as freqs


def magnitude_response(impulse: ImpulseResponse, n_fft: int | None = None) -> FrequencyResponse:
    # Fixed default rather than max(len(impulse.ir), ...): the trimmed IR's
    # exact length varies by a few samples between captures (peak-position
    # jitter interacting with trim_impulse_response's pre/post window), which
    # otherwise silently produces slightly different freq grids per capture --
    # breaking anything that compares/averages multiple FrequencyResponses
    # (roomcal.analysis.energy_average, roomcal.setup.diff_measured). Fixed at
    # 2**18 (~0.18 Hz resolution @ 48kHz), comfortably above any realistic
    # trimmed IR length (post_peak_s of a few seconds at most).
    n_fft = n_fft or (1 << 18)
    spectrum = np.fft.rfft(impulse.ir, n=n_fft)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / impulse.fs)
    mag_db = 20 * np.log10(np.maximum(np.abs(spectrum), 1e-12))
    return FrequencyResponse(freqs=freqs, mag_db=mag_db)


def smooth_fractional_octave(response: FrequencyResponse, fraction: float = 12.0) -> FrequencyResponse:
    """Smooth in dB over a 1/fraction-octave window (e.g. fraction=12 -> 1/12 octave).

    Room-mode nulls/peaks are narrow-Q artifacts that shouldn't drive a broadband
    EQ correction; smoothing before generating a correction curve is what keeps
    the correction from chasing them (see plan: "must be smoothed before
    generating filters").

    Implemented by resampling onto a uniform log-frequency grid, applying a
    uniform (moving-average) filter of the appropriate width, then interpolating
    back -- avoids an O(n^2) per-bin band average while still approximating a
    constant-Q smoother.
    """
    mask = response.freqs > 0
    f = response.freqs[mask]
    m = response.mag_db[mask]

    log_f = np.log2(f)
    n_points = len(f)
    log_f_uniform = np.linspace(log_f[0], log_f[-1], n_points)
    m_uniform = np.interp(log_f_uniform, log_f, m)

    d_log = log_f_uniform[1] - log_f_uniform[0]
    window_octaves = 1.0 / fraction
    window_samples = max(1, int(round(window_octaves / d_log)))
    smoothed_uniform = uniform_filter1d(m_uniform, size=window_samples, mode="nearest")

    smoothed = np.interp(log_f, log_f_uniform, smoothed_uniform)
    out_mag = np.copy(response.mag_db)
    out_mag[mask] = smoothed
    return FrequencyResponse(freqs=response.freqs, mag_db=out_mag)


def band_average_db(response: FrequencyResponse, f_low: float, f_high: float) -> float:
    """Energy-average magnitude (dB) over [f_low, f_high] -- used e.g. for
    normalizing curves to 0 dB over a reference band before comparison."""
    mask = (response.freqs >= f_low) & (response.freqs <= f_high)
    if not np.any(mask):
        raise ValueError(f"no frequency bins in [{f_low}, {f_high}] Hz")
    linear_power = 10 ** (response.mag_db[mask] / 10)
    return 10 * np.log10(np.mean(linear_power))


def normalize_to_band(response: FrequencyResponse, f_low: float = 200.0, f_high: float = 2000.0) -> FrequencyResponse:
    """Shift the whole curve so its average level over [f_low, f_high] is 0 dB.

    Absolute SPL isn't meaningful for a correction curve -- only relative
    deviation from flat matters -- so curves are normalized to a mid-band
    reference before comparison or correction computation.
    """
    offset = band_average_db(response, f_low, f_high)
    return FrequencyResponse(freqs=response.freqs, mag_db=response.mag_db - offset)


def energy_average(responses: list[FrequencyResponse]) -> FrequencyResponse:
    """Average multiple frequency responses (e.g. from different mic positions)
    in the power domain, not the dB domain -- dB-averaging underweights peaks
    and biases the result toward nulls, which is the wrong direction for a
    spatial average meant to represent the whole listening area."""
    if not responses:
        raise ValueError("no responses to average")
    freqs = responses[0].freqs
    # Interpolate onto the first response's grid rather than requiring exact
    # equality -- captures computed before the magnitude_response n_fft fix
    # (or from any future source with a different grid) can still be combined.
    aligned_mag_db = [
        r.mag_db if np.array_equal(r.freqs, freqs) else np.interp(freqs, r.freqs, r.mag_db)
        for r in responses
    ]
    linear_power = np.mean([10 ** (m / 10) for m in aligned_mag_db], axis=0)
    return FrequencyResponse(freqs=freqs, mag_db=10 * np.log10(np.maximum(linear_power, 1e-24)))
