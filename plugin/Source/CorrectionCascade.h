#pragma once

#include <juce_core/juce_core.h>
#include <cmath>
#include <complex>
#include <vector>

// Mirrors roomcal/correction.py's _peaking_biquad() and cascade application
// exactly, rather than using JUCE's built-in IIR::Coefficients::makePeakFilter --
// deliberately, to avoid a second, unverified translation of the gain-convention
// contract between this file and the Python reference that already has a
// passing self-test (scripts/self_test_correction.py) behind it. If the
// numbers here and there ever disagree, trust the Python side and fix this.
struct BiquadCoeffs
{
    float b0 = 1.0f, b1 = 0.0f, b2 = 0.0f;
    float a1 = 0.0f, a2 = 0.0f; // a0 always normalized to 1, matching roomcal.correction

    static BiquadCoeffs peaking(double freqHz, double gainDb, double q, double sampleRate)
    {
        const double A = std::pow(10.0, gainDb / 40.0);
        const double w0 = 2.0 * juce::MathConstants<double>::pi * freqHz / sampleRate;
        const double alpha = std::sin(w0) / (2.0 * q);
        const double cosW0 = std::cos(w0);

        const double b0 = 1.0 + alpha * A;
        const double b1 = -2.0 * cosW0;
        const double b2 = 1.0 - alpha * A;
        const double a0 = 1.0 + alpha / A;
        const double a1 = -2.0 * cosW0;
        const double a2 = 1.0 - alpha / A;

        BiquadCoeffs c;
        c.b0 = static_cast<float>(b0 / a0);
        c.b1 = static_cast<float>(b1 / a0);
        c.b2 = static_cast<float>(b2 / a0);
        c.a1 = static_cast<float>(a1 / a0);
        c.a2 = static_cast<float>(a2 / a0);
        return c;
    }
};

// Analytic magnitude response of a single biquad at a given frequency --
// for UI display only (not used in the real-time audio path).
inline double biquadMagnitudeDb(const BiquadCoeffs& c, double freqHz, double sampleRate)
{
    const double w = 2.0 * juce::MathConstants<double>::pi * freqHz / sampleRate;
    const std::complex<double> z1 = std::polar(1.0, -w);
    const std::complex<double> z2 = std::polar(1.0, -2.0 * w);
    const std::complex<double> num = static_cast<double>(c.b0) + static_cast<double>(c.b1) * z1 + static_cast<double>(c.b2) * z2;
    const std::complex<double> den = 1.0 + static_cast<double>(c.a1) * z1 + static_cast<double>(c.a2) * z2;
    const double mag = std::abs(num / den);
    return 20.0 * std::log10(juce::jmax(mag, 1e-9));
}

// Direct Form II Transposed -- one instance per band, within a single
// channel's CorrectionCascade.
class BiquadState
{
public:
    void setCoeffs(const BiquadCoeffs& c) { coeffs = c; }

    float processSample(float x) noexcept
    {
        const float y = coeffs.b0 * x + z1;
        z1 = coeffs.b1 * x - coeffs.a1 * y + z2;
        z2 = coeffs.b2 * x - coeffs.a2 * y;
        return y;
    }

    void reset() { z1 = 0.0f; z2 = 0.0f; }

private:
    BiquadCoeffs coeffs;
    float z1 = 0.0f, z2 = 0.0f;
};

struct BandSpec
{
    double freqHz = 0.0;
    double gainDb = 0.0;
    double q = 1.0;
    juce::String confidence;
};

// Loads the bands.json format written by roomcal/setup.py's save_setup().
// The gain-cap / no-boost-in-modal-region / correction-floor policy already
// lives entirely on the Python side (roomcal/correction.py) -- by the time a
// band appears in this file, that policy has already been applied to it.
// This class is deliberately just a mechanism: it faithfully applies whatever
// bands it's given and doesn't re-implement or second-guess that policy.
// Handles exactly one audio channel. Left and right speakers measure
// differently (see plan/Setup data -- e.g. mains_left vs mains_right showed
// a +2-3 dB vs +8 dB peak at the same frequency), so the plugin owns two
// independent instances of this rather than one cascade shared across
// channels -- sharing would silently apply one channel's correction to both.
class CorrectionCascade
{
public:
    void prepare(double sampleRateIn)
    {
        sampleRate = sampleRateIn;
        // Not locked: JUCE guarantees prepareToPlay() is never concurrent with
        // processBlock(), unlike loadFromJson() which can be called from the
        // message thread while audio is running.
        rebuildCoefficients();
    }

    bool loadFromJson(const juce::String& jsonText, juce::String& errorMessage)
    {
        return loadFromVar(juce::JSON::parse(jsonText), errorMessage);
    }

    // Split out from loadFromJson so a combined stereo file (parsed once at
    // the top level into {"left": [...], "right": [...]}) can feed each
    // side's array in directly without re-serializing back to a string.
    bool loadFromVar(const juce::var& arrayVar, juce::String& errorMessage)
    {
        if (!arrayVar.isArray())
        {
            errorMessage = "Expected a JSON array of bands";
            return false;
        }

        std::vector<BandSpec> newBands;
        if (auto* arr = arrayVar.getArray())
        {
            for (auto& item : *arr)
            {
                if (!item.isObject())
                    continue;
                BandSpec b;
                b.freqHz = static_cast<double>(item.getProperty("freq", 0.0));
                b.gainDb = static_cast<double>(item.getProperty("gain_db", 0.0));
                b.q = static_cast<double>(item.getProperty("q", 1.0));
                b.confidence = item.getProperty("confidence", juce::var("")).toString();
                newBands.push_back(b);
            }
        }

        if (newBands.empty())
        {
            errorMessage = "No bands found in file";
            return false;
        }

        const juce::SpinLock::ScopedLockType lock(bandsLock);
        bands = std::move(newBands);
        rebuildCoefficients();
        return true;
    }

    // Try-lock, not blocking: process() runs on the audio thread and must
    // never wait on the message thread. A failed try-lock (mid-reload) or an
    // empty cascade both fall through as passthrough for that block rather
    // than blocking or applying a half-updated cascade.
    void process(float* data, int numSamples)
    {
        const juce::SpinLock::ScopedTryLockType lock(bandsLock);
        if (!lock.isLocked() || bands.empty())
            return;

        for (int n = 0; n < numSamples; ++n)
        {
            float x = data[n];
            for (auto& state : states)
                x = state.processSample(x);
            data[n] = x;
        }
    }

    void reset()
    {
        for (auto& s : states)
            s.reset();
    }

    int getNumBands() const { return static_cast<int>(bands.size()); }

    // Cascade's magnitude response (dB) at the given frequencies, at the
    // current sample rate -- for the UI curve display. Not real-time; safe
    // to call from the message thread while process() runs on the audio
    // thread since it only reads `bands` under the same lock process() uses.
    std::vector<float> computeResponseDb(const std::vector<float>& freqsHz)
    {
        std::vector<float> result(freqsHz.size(), 0.0f);
        const juce::SpinLock::ScopedLockType lock(bandsLock);
        for (size_t i = 0; i < freqsHz.size(); ++i)
        {
            double totalDb = 0.0;
            for (const auto& b : bands)
            {
                BiquadCoeffs c = BiquadCoeffs::peaking(b.freqHz, b.gainDb, b.q, sampleRate);
                totalDb += biquadMagnitudeDb(c, freqsHz[i], sampleRate);
            }
            result[i] = static_cast<float>(totalDb);
        }
        return result;
    }

private:
    void rebuildCoefficients()
    {
        states.assign(bands.size(), {});
        for (size_t i = 0; i < bands.size(); ++i)
            states[i].setCoeffs(BiquadCoeffs::peaking(bands[i].freqHz, bands[i].gainDb, bands[i].q, sampleRate));
    }

    double sampleRate = 44100.0;
    std::vector<BandSpec> bands;
    std::vector<BiquadState> states; // one per band, this channel only
    juce::SpinLock bandsLock;
};
