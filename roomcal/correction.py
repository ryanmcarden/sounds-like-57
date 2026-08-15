"""Compute a correction curve from a measured response, and fit it to a bank
of fixed-frequency (1/6-octave by default) peaking biquads for real-time
application.

Encodes the plan's expectation-setting requirements directly, not as an
afterthought:
  - No correction below `correction_floor` (room response there is modal, not
    tonal -- EQ does more harm than good).
  - Between `correction_floor` and `transition_freq`, cuts only. A boost there
    would be trying to fill in a suspected room-mode null, which physically
    can't work (see plan) -- it would just burn headroom/add distortion.
  - Above `transition_freq`, normal +/- correction, still gain-capped.
  - Every band carries a confidence label so a caller (UI, log, whatever)
    can surface it instead of presenting one precision level.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import sosfreqz

from .analysis import FrequencyResponse

def _generate_band_centers(band_fraction: float, f_min: float = 20.0, f_max: float = 20_000.0) -> np.ndarray:
    """Center frequencies spaced at 1/band_fraction-octave intervals.

    Deliberately generated rather than using the standard ISO preferred-number
    series (20, 25, 31.5, 40, ... for 1/3 octave) -- band *spacing* must track
    band *width* (set by band_fraction) or bands either leave gaps between
    them or overlap more than intended. Using ISO's fixed 1/3-octave list at a
    finer band_fraction was exactly this bug during development: it kept
    1/3-octave spacing while narrowing each band's Q, leaving gaps that a
    self-test (comparing the fitted cascade's actual response back against the
    intended correction curve) caught as ~1-2 dB scalloping/ripple error in
    broad correction regions.
    """
    n = int(np.floor(band_fraction * np.log2(f_max / f_min))) + 1
    return f_min * 2.0 ** (np.arange(n) / band_fraction)


CONFIDENCE_RELIABLE = "reliable"
CONFIDENCE_LIMITED_CUTS_ONLY = "limited-cuts-only"
CONFIDENCE_NOT_CORRECTED = "not-corrected"


@dataclass
class CorrectionConfig:
    transition_freq: float = 300.0  # Hz; room response above this is treated as tonal/correctable
    correction_floor: float = 40.0  # Hz; below this, no correction is applied at all
    max_boost_db: float = 6.0
    max_cut_db: float = 9.0

    def confidence_at(self, freq: float) -> str:
        if freq < self.correction_floor:
            return CONFIDENCE_NOT_CORRECTED
        if freq < self.transition_freq:
            return CONFIDENCE_LIMITED_CUTS_ONLY
        return CONFIDENCE_RELIABLE

    def clamp(self, freq: float, raw_correction_db: float) -> float:
        conf = self.confidence_at(freq)
        if conf == CONFIDENCE_NOT_CORRECTED:
            return 0.0
        if conf == CONFIDENCE_LIMITED_CUTS_ONLY:
            return float(np.clip(raw_correction_db, -self.max_cut_db, 0.0))
        return float(np.clip(raw_correction_db, -self.max_cut_db, self.max_boost_db))


@dataclass
class CorrectionCurve:
    freqs: np.ndarray
    correction_db: np.ndarray  # dB to ADD to flatten (positive = boost)
    confidence: np.ndarray  # per-bin label, one of CONFIDENCE_*


def compute_correction(measured: FrequencyResponse, config: CorrectionConfig = CorrectionConfig()) -> CorrectionCurve:
    """target (flat, 0 dB) - measured = raw correction, then banded/clamped.

    `measured` should already be smoothed (roomcal.analysis.smooth_fractional_octave)
    and normalized (roomcal.analysis.normalize_to_band) -- this function doesn't
    smooth on its own, so an unsmoothed curve will produce a correction that
    chases narrow-Q artifacts, which is exactly what the smoothing step upstream
    exists to prevent.
    """
    raw = -measured.mag_db
    correction = np.empty_like(raw)
    confidence = np.empty(measured.freqs.shape, dtype="<U20")
    for i, (f, r) in enumerate(zip(measured.freqs, raw)):
        correction[i] = config.clamp(f, r)
        confidence[i] = config.confidence_at(f)
    return CorrectionCurve(freqs=measured.freqs, correction_db=correction, confidence=confidence)


@dataclass
class BiquadBand:
    freq: float
    gain_db: float
    q: float
    confidence: str
    b: np.ndarray  # [b0, b1, b2], normalized (a0 divided out)
    a: np.ndarray  # [1, a1, a2]


def _octave_bandwidth_to_q(bw_octaves: float) -> float:
    p = 2.0**bw_octaves
    return np.sqrt(p) / (p - 1)


def _peaking_biquad(freq: float, gain_db: float, q: float, fs: int) -> tuple[np.ndarray, np.ndarray]:
    """RBJ audio-EQ-cookbook peaking filter coefficients."""
    A = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * freq / fs
    alpha = np.sin(w0) / (2 * q)
    cos_w0 = np.cos(w0)

    b0 = 1 + alpha * A
    b1 = -2 * cos_w0
    b2 = 1 - alpha * A
    a0 = 1 + alpha / A
    a1 = -2 * cos_w0
    a2 = 1 - alpha / A

    b = np.array([b0, b1, b2]) / a0
    a = np.array([1.0, a1 / a0, a2 / a0])
    return b, a


def _sos_from_bands(bands: list[BiquadBand]) -> np.ndarray:
    if not bands:
        return np.zeros((0, 6))
    return np.array([[b.b[0], b.b[1], b.b[2], b.a[0], b.a[1], b.a[2]] for b in bands])


def cascade_response(bands: list[BiquadBand], freqs: np.ndarray, fs: int) -> np.ndarray:
    """Actual magnitude response (dB) of the bands applied in series -- use
    this to check what the filter bank really does, not just what it was
    asked to do (adjacent bands' skirts overlap, see fit_graphic_eq)."""
    sos = _sos_from_bands(bands)
    if len(sos) == 0:
        return np.zeros_like(freqs)
    _, h = sosfreqz(sos, worN=freqs, fs=fs)
    return 20 * np.log10(np.maximum(np.abs(h), 1e-12))


def fit_graphic_eq(
    curve: CorrectionCurve,
    config: CorrectionConfig,
    fs: int,
    band_fraction: float = 6,
    min_gain_db: float = 0.1,
    n_refine_iters: int = 6,
    damping: float = 0.9,
) -> list[BiquadBand]:
    """Fit the correction curve to a bank of fixed, evenly log-spaced peaking bands.

    A one-shot "sample the target at each center frequency" fit is not
    accurate: cascaded adjacent bands' skirts overlap, so a run of several
    same-direction bands (e.g. a broad presence dip spanning multiple bands)
    achieves *more* cut/boost than any single band's gain suggests. This
    iteratively measures the cascade's actual response and nudges each band's
    gain by the residual error, re-clamping to the confidence-based caps each
    time so a refinement step can't quietly punch through the no-boost-in-nulls
    rule.
    """
    centers_all = _generate_band_centers(band_fraction)
    valid = (centers_all >= curve.freqs[1]) & (centers_all < fs / 2 * 0.99)
    centers = centers_all[valid]
    bw = 1.0 / band_fraction
    q = _octave_bandwidth_to_q(bw)

    target_at_centers = np.interp(centers, curve.freqs, curve.correction_db)
    gains = np.array([config.clamp(f, g) for f, g in zip(centers, target_at_centers)])

    def build(gains: np.ndarray) -> list[BiquadBand]:
        bands = []
        for f0, g in zip(centers, gains):
            if abs(g) < min_gain_db:
                continue
            b, a = _peaking_biquad(f0, g, q, fs)
            bands.append(BiquadBand(freq=f0, gain_db=g, q=q, confidence=config.confidence_at(f0), b=b, a=a))
        return bands

    bands = build(gains)
    for _ in range(n_refine_iters):
        achieved = cascade_response(bands, curve.freqs, fs)
        achieved_at_centers = np.interp(centers, curve.freqs, achieved)
        error = target_at_centers - achieved_at_centers
        gains = gains + damping * error
        gains = np.array([config.clamp(f, g) for f, g in zip(centers, gains)])
        bands = build(gains)

    return bands
