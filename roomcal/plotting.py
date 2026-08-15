"""Plotting helpers for frequency response curves."""

from __future__ import annotations

import matplotlib.pyplot as plt

from .analysis import FrequencyResponse


def plot_responses(
    curves: dict[str, FrequencyResponse],
    title: str = "Frequency Response",
    f_low: float = 20.0,
    f_high: float = 20_000.0,
    out_path: str | None = None,
) -> None:
    fig, ax = plt.subplots(figsize=(10, 5))
    for label, response in curves.items():
        ax.semilogx(response.freqs, response.mag_db, label=label)

    ax.set_xlim(f_low, f_high)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Magnitude (dB)")
    ax.set_title(title)
    ax.grid(True, which="both", alpha=0.3)
    ax.axhline(0, color="gray", linewidth=0.8, linestyle="--")
    ax.legend()
    fig.tight_layout()

    if out_path:
        fig.savefig(out_path, dpi=150)
        plt.close(fig)
    else:
        plt.show()
