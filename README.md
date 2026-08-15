# sounds-like-57

A sweep-based room/speaker measurement pipeline and real-time correction plugin for calibrating a mixing room's monitor path to as-flat-as-physically-possible, using a common (non-lab-reference) measurement microphone.

**Goal:** measure the in-room frequency response at the mix position and generate a correction EQ so the monitor chain reads flat for mixing/mastering translation — not consumer "make it sound nice" EQ. This is the same category of tool as Sonarworks SoundID Reference, IK Multimedia ARC, Genelec GLM, or Dirac Live, built from scratch for full control, no subscription, and to work with mics already on hand rather than requiring a specific calibrated measurement mic.

This room's chain: UA Apollo 8 (DUO) → Mackie Big Knob → Sanyo Plus P55 power amp → Yamaha NS-10T monitors, hosted in UA Luna (macOS).

## How it works

```
sweep played + mic recorded  →  deconvolve  →  multi-position energy average
        (record_measurement.py / guided_capture.py)     (manage_setups.py create)
                                                                   ↓
                                                     correction curve (gain-capped,
                                                     no boost in modal region)
                                                                   ↓
                                                  biquad filter bank fitted to it
                                                                   ↓
                                    Setup saved (measured curve + correction + bands)
                                                                   ↓
                              export-stereo combines left+right Setups into one file
                                                                   ↓
                             loaded into the JUCE plugin, inserted on a monitor-only
                                    bus (never on anything that gets bounced/printed)
```

Every stage was validated with a synthetic self-test *before* being trusted on real hardware — see `scripts/self_test*.py`.

## Project structure

- **`roomcal/`** — the core Python library:
  - `sweep.py` — exponential (log) sine sweep generation
  - `deconvolve.py` — frequency-domain deconvolution (Farina-equivalent) to recover an impulse response
  - `analysis.py` — magnitude response, fractional-octave smoothing, band normalization, multi-position energy averaging
  - `correction.py` — correction-curve computation (gain caps, no-boost-below-transition-frequency policy) and biquad filter-bank fitting
  - `setup.py` — the "Setup" persistence layer: bundles mic/preamp/amp/speaker identity with measured positions, the correction curve, and the fitted bands; supports save/load/list/diff
  - `capture.py` — shared play-and-record logic (sounddevice/PortAudio)
  - `io.py` — measurement save/load (response + raw audio as `.npy`/`.wav` + metadata)
  - `plotting.py` — matplotlib helpers
- **`scripts/`** — CLI entry points (see below)
- **`plugin/`** — JUCE (C++) AU plugin, CMake-based, builds Standalone + AU
- **`measurements/`**, **`setups/`** — local, gitignored; your actual captured data lives here

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/record_measurement.py --list-devices
```
That last command is the real installation test — confirms Python/PortAudio can see your audio interface.

## Workflow

**1. Capture multiple mic positions per speaker**, one speaker at a time (never both speakers together — see "Why single-speaker measurement" below):
```bash
python scripts/record_measurement.py \
  --output-device <N> --input-device <N> \
  --input-channel <mic input#> --output-channel <speaker output#> \
  --duration 12 --label left_center --out-dir measurements/
```
Move the mic a few inches between captures (not exact — the point is sampling the small area your head actually occupies, not hitting a precise geometric target) and repeat with a new `--label` each time. Or use `guided_capture.py` to walk through a whole position sequence and build the Setup automatically in one command:
```bash
python scripts/guided_capture.py mains_left \
  --output-device <N> --input-device <N> --input-channel <N> --output-channel 1 \
  --positions center micleft micright \
  --mic AT4050-omni --mic-confidence model-chart-only \
  --preamp Apollo8-ch1 --power-amp "Sanyo Plus P55" --speakers "Yamaha NS-10T"
```

**2. Build a Setup from the captures** (if not using `guided_capture.py`, which does this automatically):
```bash
python scripts/manage_setups.py create mains_left \
  --mic AT4050-omni --mic-confidence model-chart-only \
  --preamp Apollo8-ch1 --power-amp "Sanyo Plus P55" --speakers "Yamaha NS-10T" \
  --positions left_center left_micleft left_micright
```
Repeat for the right speaker → `mains_right`.

**3. Combine into one stereo correction file** for the plugin:
```bash
python scripts/manage_setups.py export-stereo setups/mains_stereo.json --left mains_left --right mains_right
```

**4. Load `mains_stereo.json` into the plugin** via "Load Stereo Correction..." — see Plugin section below.

**5. Verify it actually works** (don't just trust the computed curve): play a sweep through the *corrected* monitor path and re-measure, then compare against the original uncorrected measurement:
```bash
python scripts/generate_sweep_wav.py sweep_test.wav --duration 12
# import into a DAW track routed through the corrected monitor bus, record the mic
# response on a second track, bounce that track alone, then:
python scripts/analyze_capture.py corrected_left_center.wav \
  --label corrected_left_center --f1 15 --f2 22000 --duration 12 --out-dir measurements/
python scripts/manage_setups.py create corrected_left_center \
  --mic AT4050-omni --mic-confidence model-chart-only \
  --preamp Apollo8-ch1 --power-amp "Sanyo Plus P55" --speakers left \
  --positions corrected_left_center
python scripts/manage_setups.py compare mains_left corrected_left_center
```
The corrected curve should measure noticeably flatter than the original, particularly above ~300 Hz.

**Other useful commands:**
```bash
python scripts/manage_setups.py list                          # list saved Setups
python scripts/manage_setups.py describe mains_left            # chain, bands, confidence breakdown
python scripts/manage_setups.py compare mains_left mains_left_wa84  # mic-to-mic variance check
python scripts/diagnose_regularization.py measurements/<label> # deconvolution diagnostic
```

## Plugin

JUCE 8.0.15 (CMake, not Projucer), AU + Standalone formats only — Luna and Logic both host AU, and Logic never supports VST3, so VST3/AAX were left out of scope.

```bash
cd plugin
cmake -B build          # first run fetches/builds JUCE itself; takes a while
cmake --build build --config Release
```
Installs the AU to `~/Library/Audio/Plug-Ins/Components/` automatically. **After any rebuild, remove and re-add the plugin instance in your DAW** — an already-inserted instance keeps running the old binary in memory.

UI: correction curve (orange=L, cyan=R), a live pre/post EQ spectrum meter (grey=pre, lime=post) below it, "Load Stereo Correction..." button, Bypass toggle, and a persistent warning that this must only be inserted on a monitor-only signal path.

**Critical routing requirement:** insert this plugin on a dedicated monitor-only bus, never on anything that gets bounced/printed/exported. In this room's Luna session: tracks → Master Bus (mix processing, bounces from here) → a separate "MAIN OUT W/ EQ CORRECTION" bus (plugin lives here only) → monitor outs. Verified in Luna's Bounce dialog that Master Bus is the actual bounce source, confirming the correction never gets baked into an export.

## Design decisions worth knowing

- **Why single-speaker measurement, not stereo together:** playing both speakers simultaneously creates L/R acoustic interference (comb filtering) at the mic that has nothing to do with either speaker's actual response and is highly position-sensitive. Each speaker is measured and corrected independently.
- **Why omni mic pattern:** avoids proximity effect and reduces off-axis error as the mic moves between positions, which matters more for this than each mic's exact on-axis flatness.
- **Correction policy (`roomcal/correction.py`):** below 40 Hz, no correction at all. 40–300 Hz (modal/room-mode region), cuts only — a boost there would mean trying to fill a room-mode null by boosting, which doesn't physically work (the reflection creating the null gets boosted right along with the direct sound). Above 300 Hz, both cuts and boosts allowed, capped at +6 dB / −9 dB.
- **Why left and right use independent correction chains, not a shared one:** the two speakers measure differently in practice (this room: a +2-3 dB vs +8 dB peak at the same frequency between channels) — sharing one correction would silently misapply one channel's fix to the other.
- **Biquad math is a direct port, not JUCE's built-in filter:** `plugin/Source/CorrectionCascade.h`'s peaking-filter formula mirrors `roomcal/correction.py`'s already self-tested implementation line-for-line, rather than using `juce::dsp::IIR::Coefficients::makePeakFilter` — deliberately, to avoid a second, unverified gain-convention translation.
- **Plugin coefficients are recomputed at runtime sample rate**, not loaded from the `bands.json` file's precomputed values (those were baked at whatever `fs` the measurement used, commonly 48kHz, which won't generally match the DAW session's rate).

## Status

Full pipeline validated end-to-end on real hardware: measurement → deconvolution → correction generation → plugin, for both channels. Plugin compiles clean, passes Apple's `auval` AU compliance suite, loads real measurement-derived corrections correctly, confirmed running inside Luna on a verified-safe monitor-only bus.

**Still open:**
- Before/after correction accuracy test (`analyze_capture.py` workflow above) — built, not yet run
- AT4050 vs WA84 mic cross-calibration check — WA84 is fixed-cardioid (not the multi-pattern kit), so this won't be as clean as an omni-vs-omni comparison
- Yamaha NS-10T published specs — genuine research gap; sources found were for the more common NS-10M, which has a confirmed-different crossover, so its numbers weren't substituted
