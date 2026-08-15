#include "PluginEditor.h"
#include <cmath>
#include <vector>

RoomCorrectionEditor::RoomCorrectionEditor(RoomCorrectionProcessor& p)
    : juce::AudioProcessorEditor(&p), processorRef(p)
{
    setSize(420, 440);

    addAndMakeVisible(curveDisplay);

    warningLabel.setText("MONITOR PATH ONLY -- never insert on a bus that gets printed/bounced",
                          juce::dontSendNotification);
    warningLabel.setColour(juce::Label::textColourId, juce::Colours::orange);
    warningLabel.setJustificationType(juce::Justification::centred);
    addAndMakeVisible(warningLabel);

    addAndMakeVisible(loadLeftButton);
    loadLeftButton.addListener(this);
    addAndMakeVisible(loadRightButton);
    loadRightButton.addListener(this);

    bypassButton.setToggleState(processorRef.isBypassed(), juce::dontSendNotification);
    bypassButton.addListener(this);
    addAndMakeVisible(bypassButton);

    statusLabelLeft.setJustificationType(juce::Justification::centred);
    addAndMakeVisible(statusLabelLeft);
    statusLabelRight.setJustificationType(juce::Justification::centred);
    addAndMakeVisible(statusLabelRight);

    refreshStatusLabels();
    refreshCurve();  // in case a correction was already loaded from saved session state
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
    area.removeFromTop(6);
    curveDisplay.setBounds(area.removeFromTop(200));
    area.removeFromTop(10);

    auto buttonRow = area.removeFromTop(30);
    loadLeftButton.setBounds(buttonRow.removeFromLeft(buttonRow.getWidth() / 2 - 5));
    buttonRow.removeFromLeft(10);
    loadRightButton.setBounds(buttonRow);

    area.removeFromTop(10);
    bypassButton.setBounds(area.removeFromTop(30));
    area.removeFromTop(10);
    statusLabelLeft.setBounds(area.removeFromTop(30));
    statusLabelRight.setBounds(area.removeFromTop(30));
}

void RoomCorrectionEditor::buttonClicked(juce::Button* b)
{
    if (b == &bypassButton)
    {
        processorRef.setBypassed(bypassButton.getToggleState());
        return;
    }

    if (b == &loadLeftButton)
        startLoad(RoomCorrectionProcessor::Channel::Left);
    else if (b == &loadRightButton)
        startLoad(RoomCorrectionProcessor::Channel::Right);
}

void RoomCorrectionEditor::startLoad(RoomCorrectionProcessor::Channel channel)
{
    fileChooser = std::make_unique<juce::FileChooser>(
        "Load correction (bands.json from manage_setups.py)",
        juce::File(), "*.json");

    auto flags = juce::FileBrowserComponent::openMode | juce::FileBrowserComponent::canSelectFiles;
    fileChooser->launchAsync(flags, [this, channel](const juce::FileChooser& fc)
    {
        auto file = fc.getResult();
        if (file == juce::File())
            return;

        juce::String error;
        if (!processorRef.loadCorrectionFile(channel, file, error))
        {
            auto& label = (channel == RoomCorrectionProcessor::Channel::Left) ? statusLabelLeft : statusLabelRight;
            label.setText("Load failed: " + error, juce::dontSendNotification);
        }
        else
        {
            refreshStatusLabels();
            refreshCurve();
        }
    });
}

void RoomCorrectionEditor::refreshStatusLabels()
{
    statusLabelLeft.setText("L: " + processorRef.getLoadedDescription(RoomCorrectionProcessor::Channel::Left),
                             juce::dontSendNotification);
    statusLabelRight.setText("R: " + processorRef.getLoadedDescription(RoomCorrectionProcessor::Channel::Right),
                              juce::dontSendNotification);
}

void RoomCorrectionEditor::refreshCurve()
{
    constexpr int numPoints = 200;
    const float logMin = std::log10(20.0f), logMax = std::log10(20000.0f);

    std::vector<float> freqs(numPoints);
    for (size_t i = 0; i < static_cast<size_t>(numPoints); ++i)
    {
        float t = static_cast<float>(i) / static_cast<float>(numPoints - 1);
        freqs[i] = std::pow(10.0f, logMin + t * (logMax - logMin));
    }

    auto magDbLeft = processorRef.getResponseCurveDb(RoomCorrectionProcessor::Channel::Left, freqs);
    auto magDbRight = processorRef.getResponseCurveDb(RoomCorrectionProcessor::Channel::Right, freqs);
    curveDisplay.setCurves(freqs, magDbLeft, magDbRight);
}
