#pragma once

#include <juce_audio_processors/juce_audio_processors.h>
#include "PluginProcessor.h"
#include "ResponseCurveDisplay.h"

class RoomCorrectionEditor : public juce::AudioProcessorEditor,
                              private juce::Button::Listener
{
public:
    explicit RoomCorrectionEditor(RoomCorrectionProcessor&);
    ~RoomCorrectionEditor() override;

    void paint(juce::Graphics&) override;
    void resized() override;

private:
    void buttonClicked(juce::Button*) override;
    void startLoad(RoomCorrectionProcessor::Channel channel);
    void refreshStatusLabels();
    void refreshCurve();

    RoomCorrectionProcessor& processorRef;

    juce::TextButton loadLeftButton { "Load Left Correction..." };
    juce::TextButton loadRightButton { "Load Right Correction..." };
    juce::ToggleButton bypassButton { "Bypass" };
    juce::Label statusLabelLeft;
    juce::Label statusLabelRight;
    juce::Label warningLabel;
    ResponseCurveDisplay curveDisplay;

    std::unique_ptr<juce::FileChooser> fileChooser;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(RoomCorrectionEditor)
};
