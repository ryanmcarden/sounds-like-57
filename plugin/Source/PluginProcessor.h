#pragma once

#include <juce_audio_processors/juce_audio_processors.h>
#include "CorrectionCascade.h"
#include "SpectrumAnalyzer.h"

// A monitor-path-only correction plugin: applies independent left/right
// biquad cascades, loaded from a single combined stereo correction file
// (produced by `scripts/manage_setups.py export-stereo`), to whatever bus
// it's inserted on. It has no way to enforce this itself, so it exists as a
// UI warning (see PluginEditor) plus operator discipline: insert this ONLY
// on a monitor-only signal path, never on a bus that gets printed, bounced,
// or exported -- see the plan's step 5 for why.
//
// Left and right channels use separate CorrectionCascade instances, not a
// shared one, because the two speakers measure differently in practice
// (e.g. mains_left vs mains_right Setups showed a +2-3 dB vs +8 dB peak at
// the same frequency) -- applying one channel's correction to both would be
// silently wrong. The combined file just packages both sides' bands
// together for a single load action; it isn't a merge of the corrections.
class RoomCorrectionProcessor : public juce::AudioProcessor
{
public:
    enum class Channel { Left, Right };

    RoomCorrectionProcessor();
    ~RoomCorrectionProcessor() override = default;

    void prepareToPlay(double sampleRate, int samplesPerBlock) override;
    void releaseResources() override;
    bool isBusesLayoutSupported(const BusesLayout& layouts) const override;
    void processBlock(juce::AudioBuffer<float>&, juce::MidiBuffer&) override;

    juce::AudioProcessorEditor* createEditor() override;
    bool hasEditor() const override { return true; }

    const juce::String getName() const override { return JucePlugin_Name; }
    bool acceptsMidi() const override { return false; }
    bool producesMidi() const override { return false; }
    double getTailLengthSeconds() const override { return 0.0; }

    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram(int) override {}
    const juce::String getProgramName(int) override { return {}; }
    void changeProgramName(int, const juce::String&) override {}

    void getStateInformation(juce::MemoryBlock& destData) override;
    void setStateInformation(const void* data, int sizeInBytes) override;

    // Loads a combined {"left": [...], "right": [...]} file. Succeeds if at
    // least one side parses -- e.g. a mono-only correction (only "left"
    // present) still loads, just leaves the other channel as passthrough.
    bool loadStereoCorrectionFile(const juce::File& jsonFile, juce::String& errorMessage);
    juce::String getLoadedDescription() const { return loadedSummary; }
    std::vector<float> getResponseCurveDb(Channel channel, const std::vector<float>& freqsHz)
    {
        return (channel == Channel::Left ? cascadeLeft : cascadeRight).computeResponseDb(freqsHz);
    }

    void setBypassed(bool shouldBypass) { bypassed.store(shouldBypass, std::memory_order_relaxed); }
    bool isBypassed() const { return bypassed.load(std::memory_order_relaxed); }

    // Live pre/post EQ spectrum meter, per channel (4 independent analyzers:
    // pre-L, pre-R, post-L, post-R). UI-thread only.
    bool getLatestSpectrum(Channel channel, bool post, std::vector<float>& freqsHz, std::vector<float>& magDb)
    {
        auto& analyzer = post
            ? (channel == Channel::Left ? postAnalyzerL : postAnalyzerR)
            : (channel == Channel::Left ? preAnalyzerL : preAnalyzerR);
        return analyzer.getLatestMagnitudesDb(freqsHz, magDb);
    }

private:
    CorrectionCascade cascadeLeft, cascadeRight;
    SpectrumAnalyzer preAnalyzerL, preAnalyzerR, postAnalyzerL, postAnalyzerR;
    std::atomic<bool> bypassed { false };
    juce::String loadedFilePath;
    juce::String loadedSummary { "No correction loaded -- passthrough" };

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(RoomCorrectionProcessor)
};
