#pragma once

#include <juce_audio_processors/juce_audio_processors.h>
#include "PluginProcessor.h"
#include "ResponseCurveDisplay.h"
#include "SpectrumMeterDisplay.h"

class RoomCorrectionEditor : public juce::AudioProcessorEditor,
                              private juce::Button::Listener,
                              private juce::Timer
{
public:
    explicit RoomCorrectionEditor(RoomCorrectionProcessor&);
    ~RoomCorrectionEditor() override;

    void paint(juce::Graphics&) override;
    void resized() override;

private:
    void buttonClicked(juce::Button*) override;
    void timerCallback() override;
    void refreshStatusLabel();
    void refreshCurve();

    RoomCorrectionProcessor& processorRef;

    juce::TextButton loadButton { "Load Stereo Correction..." };
    juce::ToggleButton bypassButton { "Bypass" };
    juce::Label statusLabel;
    juce::Label warningLabel;
    ResponseCurveDisplay curveDisplay;
    SpectrumMeterDisplay spectrumDisplay;

    // Persisted across timerCallback() ticks: the 4 spectra (pre-L, pre-R,
    // post-L, post-R) update on independent cycles (each SpectrumAnalyzer
    // publishes roughly every ~43ms at 48kHz, not necessarily in lockstep),
    // so a tick where only some have fresh data still needs the others'
    // last known curves to draw a complete picture rather than blanking them.
    std::vector<float> currentFreqs, currentPreDbL, currentPreDbR, currentPostDbL, currentPostDbR;

    std::unique_ptr<juce::FileChooser> fileChooser;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(RoomCorrectionEditor)
};
