#include "PluginEditor.h"
#include <cmath>
#include <vector>

RoomCorrectionEditor::RoomCorrectionEditor(RoomCorrectionProcessor& p)
    : juce::AudioProcessorEditor(&p), processorRef(p)
{
    setSize(420, 540);

    addAndMakeVisible(curveDisplay);
    addAndMakeVisible(spectrumDisplay);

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
    refreshCurve();  // in case a correction was already loaded from saved session state

    startTimerHz(30);
}

RoomCorrectionEditor::~RoomCorrectionEditor()
{
    stopTimer();
}

void RoomCorrectionEditor::paint(juce::Graphics& g)
{
    g.fillAll(getLookAndFeel().findColour(juce::ResizableWindow::backgroundColourId));
}

void RoomCorrectionEditor::resized()
{
    auto area = getLocalBounds().reduced(10);
    warningLabel.setBounds(area.removeFromTop(24));
    area.removeFromTop(6);
    curveDisplay.setBounds(area.removeFromTop(180));
    area.removeFromTop(8);
    spectrumDisplay.setBounds(area.removeFromTop(150));
    area.removeFromTop(10);
    loadButton.setBounds(area.removeFromTop(30));
    area.removeFromTop(10);
    bypassButton.setBounds(area.removeFromTop(30));
    area.removeFromTop(10);
    statusLabel.setBounds(area.removeFromTop(50));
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
            "Load stereo correction (from manage_setups.py export-stereo)",
            juce::File(), "*.json");

        auto flags = juce::FileBrowserComponent::openMode | juce::FileBrowserComponent::canSelectFiles;
        fileChooser->launchAsync(flags, [this](const juce::FileChooser& fc)
        {
            auto file = fc.getResult();
            if (file == juce::File())
                return;

            juce::String error;
            if (!processorRef.loadStereoCorrectionFile(file, error))
                statusLabel.setText("Load failed: " + error, juce::dontSendNotification);
            else
            {
                refreshStatusLabel();
                refreshCurve();
            }
        });
    }
}

void RoomCorrectionEditor::timerCallback()
{
    std::vector<float> freqs, db;

    if (processorRef.getLatestSpectrum(RoomCorrectionProcessor::Channel::Left, false, freqs, db))
    {
        currentFreqs = freqs;
        currentPreDbL = db;
    }
    if (processorRef.getLatestSpectrum(RoomCorrectionProcessor::Channel::Right, false, freqs, db))
    {
        if (currentFreqs.empty())
            currentFreqs = freqs;
        currentPreDbR = db;
    }
    if (processorRef.getLatestSpectrum(RoomCorrectionProcessor::Channel::Left, true, freqs, db))
    {
        if (currentFreqs.empty())
            currentFreqs = freqs;
        currentPostDbL = db;
    }
    if (processorRef.getLatestSpectrum(RoomCorrectionProcessor::Channel::Right, true, freqs, db))
    {
        if (currentFreqs.empty())
            currentFreqs = freqs;
        currentPostDbR = db;
    }

    if (!currentFreqs.empty())
        spectrumDisplay.setSpectra(currentFreqs, currentPreDbL, currentPreDbR, currentPostDbL, currentPostDbR);
}

void RoomCorrectionEditor::refreshStatusLabel()
{
    statusLabel.setText("Loaded: " + processorRef.getLoadedDescription(), juce::dontSendNotification);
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
