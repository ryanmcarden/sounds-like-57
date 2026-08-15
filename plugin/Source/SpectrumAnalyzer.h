#pragma once

#include <juce_dsp/juce_dsp.h>
#include <array>
#include <vector>

// Real-time magnitude spectrum, mono-summed input. Two independent instances
// are used (pre-EQ, post-EQ) so the live meter can compare before/after.
//
// Threading: `fifo`/`fftData` are touched ONLY by the audio thread inside
// pushSample() -- the FFT itself runs there too, not deferred to the UI
// thread, specifically to avoid a race where the UI thread could still be
// reading/transforming fftData while the audio thread starts overwriting it
// for the next block. Only the already-computed result (latestMagnitudesDb)
// crosses threads, under a SpinLock: audio-thread side try-locks (skips
// publishing that cycle rather than blocking if the UI thread is mid-read;
// the next full buffer, ~43ms later at 48kHz, tries again), UI-thread side
// blocks briefly (acceptable -- the critical section is just an array copy).
class SpectrumAnalyzer
{
public:
    static constexpr int fftOrder = 11;
    static constexpr int fftSize = 1 << fftOrder;
    static constexpr int numBins = fftSize / 2;

    void prepare(double sampleRateIn) { sampleRate = sampleRateIn; }

    // Audio thread only.
    void pushSample(float sample) noexcept
    {
        fifo[static_cast<size_t>(fifoIndex++)] = sample;
        if (fifoIndex < fftSize)
            return;
        fifoIndex = 0;

        std::fill(fftData.begin(), fftData.end(), 0.0f);
        std::copy(fifo.begin(), fifo.end(), fftData.begin());
        window.multiplyWithWindowingTable(fftData.data(), fftSize);
        fft.performFrequencyOnlyForwardTransform(fftData.data());

        const juce::SpinLock::ScopedTryLockType lock(resultLock);
        if (lock.isLocked())
        {
            for (int i = 0; i < numBins; ++i)
            {
                auto mag = fftData[static_cast<size_t>(i)] / static_cast<float>(fftSize);
                latestMagnitudesDb[static_cast<size_t>(i)] = juce::Decibels::gainToDecibels(mag, -100.0f);
            }
            hasResult = true;
        }
    }

    // UI/message thread only.
    bool getLatestMagnitudesDb(std::vector<float>& freqsHzOut, std::vector<float>& magnitudesDbOut)
    {
        const juce::SpinLock::ScopedLockType lock(resultLock);
        if (!hasResult)
            return false;

        freqsHzOut.resize(numBins);
        magnitudesDbOut.resize(numBins);
        for (int i = 0; i < numBins; ++i)
        {
            freqsHzOut[static_cast<size_t>(i)] = static_cast<float>(i * sampleRate / fftSize);
            magnitudesDbOut[static_cast<size_t>(i)] = latestMagnitudesDb[static_cast<size_t>(i)];
        }
        return true;
    }

private:
    double sampleRate = 44100.0;
    juce::dsp::FFT fft { fftOrder };
    juce::dsp::WindowingFunction<float> window { fftSize, juce::dsp::WindowingFunction<float>::hann };

    std::array<float, fftSize> fifo {};
    std::array<float, 2 * fftSize> fftData {}; // JUCE FFT scratch requirement: 2x fftSize
    int fifoIndex = 0;

    std::array<float, numBins> latestMagnitudesDb {};
    bool hasResult = false;
    juce::SpinLock resultLock;
};
