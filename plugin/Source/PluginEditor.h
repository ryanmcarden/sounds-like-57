#pragma once

#include <juce_audio_processors/juce_audio_processors.h>
#include "PluginProcessor.h"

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
    void refreshStatusLabel();

    RoomCorrectionProcessor& processorRef;

    juce::TextButton loadButton { "Load Correction..." };
    juce::ToggleButton bypassButton { "Bypass" };
    juce::Label statusLabel;
    juce::Label warningLabel;

    std::unique_ptr<juce::FileChooser> fileChooser;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR(RoomCorrectionEditor)
};
