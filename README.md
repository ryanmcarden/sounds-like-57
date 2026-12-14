# sounds-like-57

[![self-tests](https://github.com/ryanmcarden/sounds-like-57/actions/workflows/self-tests.yml/badge.svg)](https://github.com/ryanmcarden/sounds-like-57/actions/workflows/self-tests.yml)

**Room measurement and correction for mixing monitors: a Python DSP pipeline plus a JUCE AU plugin.**

It measures the in-room frequency response at the mix position, computes a correction EQ that respects room acoustics, and applies it in real time on a monitor-only bus, so the monitor chain reads as flat as physically possible for mix translation. It is the same category of tool as Sonarworks SoundID Reference, IK Multimedia ARC, Genelec GLM or Dirac Live, built from scratch for full control, with no subscription, and designed to work with microphones already on hand rather than one specific calibrated measurement mic.

It runs daily in my own room: UA Apollo 8 (DUO) → Mackie Big Knob → Sanyo Plus P55 power amp → Yamaha NS-10T monitors, hosted in UA Luna on macOS.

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
                              export-stereo combines left + right Setups into one file
                                                                   ↓
                             loaded into the JUCE plugin, inserted on a monitor-only
                                    bus (never on anything that gets bounced/printed)
```

1. **Measure.** An exponential (log) sine sweep is played through one speaker and recorded at the mix position.
2. **Recover the impulse response.** Frequency-domain deconvolution (Farina-equivalent) turns the recording into the system's impulse response, then its magnitude response.
3. **Average positions.** Captures from several mic positions a few inches apart are energy-averaged, so the correction fits the small area a listener's head occupies rather than one point.
4. **Compute the correction.** The averaged response is smoothed (fractional-octave) and inverted under the policy below, then fitted with a bank of peaking biquads.
5. **Apply it.** The plugin recomputes the biquad coefficients at the session's sample rate and runs an independent filter chain per channel, with a live pre/post spectrum meter for each.

## Design decisions

- **Single-speaker measurement, never both together.** Playing both speakers at once creates left/right interference (comb filtering) at the mic that has nothing to do with either speaker's response and shifts with every position. Each speaker is measured and corrected on its own.
- **Omni mic pattern.** Avoids proximity effect and reduces off-axis error as the mic moves between positions, which matters more here than each mic's exact on-axis flatness.
- **Correction policy (`roomcal/correction.py`).** No correction below 40 Hz. From 40 to 300 Hz (the modal region), cuts only: boosting into a room-mode null does not work, because the reflection creating the null is boosted along with the direct sound. Above 300 Hz, cuts and boosts, capped at +6 dB / −9 dB.
- **Independent left and right chains.** The two speakers measure differently in practice (in this room, a +2–3 dB versus +8 dB peak at the same frequency); a shared curve would misapply one channel's fix to the other.
- **Biquad math ported by hand, not JUCE's built-in filter.** `plugin/Source/CorrectionCascade.h` mirrors the already self-tested Python peaking-filter formula line for line instead of `juce::dsp::IIR::Coefficients::makePeakFilter`, to avoid a second, unverified gain-convention translation.
- **Coefficients recomputed at runtime.** The plugin does not use the precomputed coefficients in `bands.json`, which were baked at the measurement's sample rate (commonly 48 kHz) and would be wrong at any other session rate.
- **Spectrum meter drawn with line segments.** A `juce::Path` built from about 1,000 points silently rendered nothing in this environment, even with clean synthetic data, while the 200-point correction curve's identical approach worked. Per-segment `drawLine` calls sidestepped it; the root cause is not fully identified.

## Validation

Every stage was validated against synthetic data with a known answer before being trusted on real hardware. CI runs these on every push.

| Self-test | What it checks | Result |
| --- | --- | --- |
| `scripts/self_test.py` | Sweep, deconvolution and magnitude response recover a known filter | Max error 0.08 dB, RMS 0.016 dB, 40 Hz–15 kHz (tolerance 1.5 / 0.6 dB) |
| `scripts/self_test_correction.py` | Gain caps, no boosts in the modal region, filter-bank fit to the intended curve | All policy checks pass; fit max error 2.46 dB, RMS 0.47 dB, 40 Hz–18 kHz (tolerance 3.0 / 0.6 dB) |
| `scripts/self_test_setup.py` | Setups save and load without loss; mic cross-calibration recovers a known deviation | All checks pass |

The plugin passes Apple's `auval` AU validation, loads real measurement-derived corrections, and runs inside Luna on a verified monitor-only bus.

## Limitations

- **No individual mic calibration.** The AT4050 has no per-unit calibration file; its accuracy is taken on trust from the manufacturer's published model chart, so absolute accuracy at the frequency extremes is limited. Each Setup records this as `mic_calibration_confidence`, and comparing captures from two different mics (`manage_setups.py compare`) estimates the error.
- **The filter bank approximates the target curve.** In the synthetic test the worst-case fit error is 2.46 dB against a 3 dB tolerance; RMS error is under 0.5 dB.
- **Speaker specs are unresolved.** Published data for the Yamaha NS-10T could not be found; sources cover the NS-10M, which has a different crossover, so its numbers were not substituted.
- **One listening area.** Correction is fitted to the mix position; it does not improve other seats in the room.

## Project structure

- **`roomcal/`**: the core Python library
  - `sweep.py`: exponential sine sweep generation
  - `deconvolve.py`: frequency-domain deconvolution to an impulse response
  - `analysis.py`: magnitude response, fractional-octave smoothing, band normalization, multi-position energy averaging
  - `correction.py`: correction-curve computation and biquad filter-bank fitting
  - `setup.py`: the "Setup" layer, bundling mic, preamp, amp and speaker identity with measured positions, the correction curve and fitted bands (save, load, list, diff)
  - `capture.py`: play-and-record (sounddevice/PortAudio)
  - `io.py`: measurement save and load
  - `plotting.py`: matplotlib helpers
- **`scripts/`**: command-line entry points and self-tests
- **`plugin/`**: JUCE (C++) AU plugin, CMake-based, builds AU and Standalone
- **`measurements/`**, **`setups/`**: local captured data, not committed

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/record_measurement.py --list-devices
```

The last command confirms Python and PortAudio can see your audio interface.

## Workflow

**1. Capture several mic positions per speaker**, one speaker at a time:

```bash
python scripts/record_measurement.py \
  --output-device <N> --input-device <N> \
  --input-channel <mic input#> --output-channel <speaker output#> \
  --duration 12 --label left_center --out-dir measurements/
```

Move the mic a few inches between captures and repeat with a new `--label`. Or walk through a whole position sequence and build the Setup in one command:

```bash
python scripts/guided_capture.py mains_left \
  --output-device <N> --input-device <N> --input-channel <N> --output-channel 1 \
  --positions center micleft micright \
  --mic AT4050-omni --mic-confidence model-chart-only \
  --preamp Apollo8-ch1 --power-amp "Sanyo Plus P55" --speakers "Yamaha NS-10T"
```

**2. Build a Setup from the captures** (`guided_capture.py` does this automatically):

```bash
python scripts/manage_setups.py create mains_left \
  --mic AT4050-omni --mic-confidence model-chart-only \
  --preamp Apollo8-ch1 --power-amp "Sanyo Plus P55" --speakers "Yamaha NS-10T" \
  --positions left_center left_micleft left_micright
```

Repeat for the right speaker as `mains_right`.

**3. Combine into one stereo correction file:**

```bash
python scripts/manage_setups.py export-stereo setups/mains_stereo.json --left mains_left --right mains_right
```

**4. Load `mains_stereo.json` into the plugin** with "Load Stereo Correction...".

**5. Verify the correction by re-measuring through it:**

```bash
python scripts/generate_sweep_wav.py sweep_test.wav --duration 12
# play it on a DAW track routed through the corrected monitor bus, record the mic
# on a second track, bounce that track alone, then:
python scripts/analyze_capture.py corrected_left_center.wav \
  --label corrected_left_center --f1 15 --f2 22000 --duration 12 --out-dir measurements/
python scripts/manage_setups.py create corrected_left_center \
  --mic AT4050-omni --mic-confidence model-chart-only \
  --preamp Apollo8-ch1 --power-amp "Sanyo Plus P55" --speakers left \
  --positions corrected_left_center
python scripts/manage_setups.py compare mains_left corrected_left_center
```

**Other commands:**

```bash
python scripts/manage_setups.py list                                # saved Setups
python scripts/manage_setups.py describe mains_left                 # chain, bands, confidence
python scripts/manage_setups.py compare mains_left mains_left_wa84  # mic-to-mic variance
python scripts/diagnose_regularization.py measurements/<label>      # deconvolution diagnostic
```

## Plugin

JUCE 8.0.15 (CMake), AU and Standalone only: Luna and Logic both host AU, and Logic does not support VST3.

```bash
cd plugin
rm -rf build
cmake -B build           # the first run fetches and builds JUCE; it takes a while
cmake --build build --config Release
```

The AU installs to `~/Library/Audio/Plug-Ins/Components/`.

The UI shows the correction curve per channel, a live four-trace spectrum meter (pre and post EQ for each channel, with labeled axes), a "Load Stereo Correction..." button, a bypass toggle and a persistent warning that the plugin belongs on a monitor-only path. The last-used correction file is loaded automatically by every new instance.

**Critical routing requirement:** insert the plugin only on a dedicated monitor-only bus, never on anything that is bounced, printed or exported. In this room's Luna session: tracks → Master Bus (mix processing; bounces come from here) → a separate monitor bus carrying the plugin → monitor outputs. Luna's Bounce dialog confirms the Master Bus is the bounce source, so the correction never reaches an export.

### Rebuild gotchas

- **Always rebuild from scratch** (`rm -rf build`, then configure). An incremental build once missed a header-only change and left stale code running.
- **Fully quit and reopen the DAW after a rebuild.** Removing and re-adding the plugin in a running session did not reliably load the new binary.
- **Confirm the source is current before building:** `git log -1 --oneline` should show the latest commit, run from a fresh terminal in the repo folder.

## Lessons learned

- **Check the input level before trusting a curve.** One capture came in about 47 dB below the original measurements (peak −55 dBFS against −8 to −10 dBFS) because the sweep never reached the mic. It still produced a plausible-looking frequency response: 60, 120 and 180 Hz mains hum plus hiss, shaped by deconvolution into a smooth rising curve. Checking recorded levels is now part of the workflow, and an automatic low-level warning at capture time is planned.
- **Rebuild from scratch and confirm the source** (see Rebuild gotchas). Both rules came from changes that silently never reached the running plugin.

## Working on this repo with an AI coding agent

[`AGENTS.md`](AGENTS.md) lists the hard constraints for agents: rules that came from real incidents in this project, plus what must be verified before a change counts as done.

## License

MIT. See [LICENSE](LICENSE).

## Status

The full pipeline is validated end to end on real hardware for both channels: measurement, deconvolution, correction generation and the plugin. The plugin compiles cleanly, passes `auval`, loads real corrections and runs in Luna on a verified monitor-only bus, with the live four-channel spectrum meter confirmed against real audio.

**Still open:**

- Acoustic before/after test (the `analyze_capture.py` workflow above): built; the first attempt was discarded because the capture held no sweep (see Lessons learned). Rerun pending, along with a digital plugin-output check against the designed filter bank.
- AT4050 versus WA84 mic cross-calibration check. The WA84 is fixed-cardioid, so this will be less clean than an omni-to-omni comparison.
- Yamaha NS-10T published specs: a genuine research gap (see Limitations).
