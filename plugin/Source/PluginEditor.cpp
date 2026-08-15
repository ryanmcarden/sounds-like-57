#include "PluginEditor.h"

RoomCorrectionEditor::RoomCorrectionEditor(RoomCorrectionProcessor& p)
    : juce::AudioProcessorEditor(&p), processorRef(p)
{
    setSize(420, 200);

    warningLabel.setText("MONITOR PATH ONLY -- never insert on a bus that gets printed/bounced",
                          juce::dontSendNotification);
    warningLabel.setColour(juce::Label::textColourId, juce::Colours::orange);
    warningLabel.setJustificationType(juce::Justification::centred);
    addAndMakeVisible(warningLabel);

    addAndMakeVisible(loadButton);
    loadButton.addListener(this);

    bypassButton.setToggleState(processorRef.isBypassed(), juce::dontSendNotification);
    bypassButton.addListener(this);
    addAndMakeVisible(bypassButton);

    statusLabel.setJustificationType(juce::Justification::centred);
    addAndMakeVisible(statusLabel);
    refreshStatusLabel();
}

RoomCorrectionEditor::~RoomCorrectionEditor() = default;

void RoomCorrectionEditor::paint(juce::Graphics& g)
{
    g.fillAll(getLookAndFeel().findColour(juce::ResizableWindow::backgroundColourId));
}

void RoomCorrectionEditor::resized()
{
    auto area = getLocalBounds().reduced(10);
    warningLabel.setBounds(area.removeFromTop(24));
    area.removeFromTop(10);
    loadButton.setBounds(area.removeFromTop(30));
    area.removeFromTop(10);
    bypassButton.setBounds(area.removeFromTop(30));
    area.removeFromTop(10);
    statusLabel.setBounds(area.removeFromTop(60));
}

void RoomCorrectionEditor::buttonClicked(juce::Button* b)
{
    if (b == &bypassButton)
    {
        processorRef.setBypassed(bypassButton.getToggleState());
        return;
    }

    if (b == &loadButton)
    {
        fileChooser = std::make_unique<juce::FileChooser>(
            "Load correction (bands.json from manage_setups.py)",
            juce::File(), "*.json");

        auto flags = juce::FileBrowserComponent::openMode | juce::FileBrowserComponent::canSelectFiles;
        fileChooser->launchAsync(flags, [this](const juce::FileChooser& fc)
        {
            auto file = fc.getResult();
            if (file == juce::File())
                return;

            juce::String error;
            if (!processorRef.loadCorrectionFile(file, error))
                statusLabel.setText("Load failed: " + error, juce::dontSendNotification);
            else
                refreshStatusLabel();
        });
    }
}

void RoomCorrectionEditor::refreshStatusLabel()
{
    statusLabel.setText("Loaded: " + processorRef.getLoadedDescription(), juce::dontSendNotification);
}
