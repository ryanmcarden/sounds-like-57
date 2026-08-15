# Agent instructions for sounds-like-57

A sweep-based room/speaker measurement pipeline and real-time correction plugin for calibrating a mixing room's monitor path to as-flat-as-physically-possible, using a common (non-lab-reference) measurement microphone. Full architecture, workflow, and design rationale are in `README.md` — read that for context before making non-trivial changes. This file is the constraints list to read first.

## Hard constraints

These come from real incidents during development, not style preferences.

- **Never insert the plugin, or suggest inserting it, on a bus that gets bounced/printed/exported** (e.g. Master Bus / Stereo Out). It must only go on a dedicated monitor-only bus. This was explicitly verified safe for the current session (Master Bus is confirmed as the actual bounce source in Luna) — don't change that routing assumption without re-verifying.
- **Never substitute one product's specs for a similarly-named one.** The Yamaha NS-10T is not the NS-10M and has a confirmed-different crossover; don't fill in "reasonable" specs for it or any other unresearched component. Say the gap is unresolved instead.
- **Always do a clean rebuild of the plugin** (`rm -rf build && cmake -B build && cmake --build build --config Release`), not an incremental one — an incremental build has already silently missed a header-only change once. See "Rebuild gotchas" in `README.md` under Plugin before touching `plugin/`.
- **`plugin/Source/*.h` files can't be compiled or tested from this environment on non-macOS hosts.** If you're working from Windows/Linux, C++ plugin changes are unverified until built on macOS with the Xcode toolchain — say so explicitly, don't imply they were tested.
- **Don't build correction curves that boost below 300 Hz.** `roomcal/correction.py`'s policy (no correction below 40 Hz, cuts-only 40–300 Hz, cuts+boosts above 300 Hz, capped at +6/−9 dB) is physics-motivated (a boost into a room-mode null doesn't work), not an arbitrary default — don't loosen it without understanding why it's there.
- **Left and right channels are corrected independently, never with a shared curve** — the two speakers in this room measure differently in practice, and this was a real bug caught and fixed once already.
- Every numeric/DSP change to `roomcal/` should be checked against `scripts/self_test*.py` before being trusted; every plugin DSP change should ideally mirror already-validated Python behavior (see `plugin/Source/CorrectionCascade.h`'s comments on why it hand-ports the Python math instead of using JUCE's built-in filter).
- Current validated state vs. open work is in the **Status** section at the bottom of `README.md` — check it before assuming something is or isn't done.

## Verification expectations

- Python changes: run the relevant `scripts/self_test*.py` and report actual pass/fail output, not an assumption.
- Plugin (C++) changes: compile-check is not possible outside macOS+Xcode in this repo's normal dev flow. State clearly that a change is unverified until built and tested on the actual machine.
- Don't claim something "works" based on code review alone when a test or build could confirm it instead.
