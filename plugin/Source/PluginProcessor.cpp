#include "PluginProcessor.h"
#include "PluginEditor.h"

RoomCorrectionProcessor::RoomCorrectionProcessor()
    : juce::AudioProcessor(BusesProperties()
          .withInput("Input", juce::AudioChannelSet::stereo(), true)
          .withOutput("Output", juce::AudioChannelSet::stereo(), true))
{
}

void RoomCorrectionProcessor::prepareToPlay(double sampleRate, int /*samplesPerBlock*/)
{
    cascade.prepare(sampleRate, getTotalNumOutputChannels());
}

void RoomCorrectionProcessor::releaseResources()
{
    cascade.reset();
}

bool RoomCorrectionProcessor::isBusesLayoutSupported(const BusesLayout& layouts) const
{
    return layouts.getMainOutputChannelSet() == juce::AudioChannelSet::stereo()
        && layouts.getMainInputChannelSet() == juce::AudioChannelSet::stereo();
}

void RoomCorrectionProcessor::processBlock(juce::AudioBuffer<float>& buffer, juce::MidiBuffer&)
{
    juce::ScopedNoDenormals noDenormals;

    for (auto ch = getTotalNumInputChannels(); ch < getTotalNumOutputChannels(); ++ch)
        buffer.clear(ch, 0, buffer.getNumSamples());

    if (!isBypassed())
        cascade.process(buffer);
}

juce::AudioProcessorEditor* RoomCorrectionProcessor::createEditor()
{
    return new RoomCorrectionEditor(*this);
}

void RoomCorrectionProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    juce::ValueTree state("RoomCorrectionState");
    state.setProperty("loadedFilePath", loadedFilePath, nullptr);
    state.setProperty("bypassed", isBypassed(), nullptr);
    if (auto xml = state.createXml())
        copyXmlToBinary(*xml, destData);
}

void RoomCorrectionProcessor::setStateInformation(const void* data, int sizeInBytes)
{
    if (auto xml = getXmlFromBinary(data, sizeInBytes))
    {
        auto state = juce::ValueTree::fromXml(*xml);
        setBypassed(static_cast<bool>(state.getProperty("bypassed", false)));

        auto path = state.getProperty("loadedFilePath", "").toString();
        if (path.isNotEmpty())
        {
            juce::String error;
            loadCorrectionFile(juce::File(path), error);
        }
    }
}

bool RoomCorrectionProcessor::loadCorrectionFile(const juce::File& jsonFile, juce::String& errorMessage)
{
    if (!jsonFile.existsAsFile())
    {
        errorMessage = "File not found: " + jsonFile.getFullPathName();
        return false;
    }

    auto text = jsonFile.loadFileAsString();
    if (cascade.loadFromJson(text, errorMessage))
    {
        loadedFilePath = jsonFile.getFullPathName();
        loadedSummary = jsonFile.getFileNameWithoutExtension() + " (" + juce::String(cascade.getNumBands()) + " bands)";
        return true;
    }
    return false;
}

juce::String RoomCorrectionProcessor::getLoadedDescription() const
{
    return loadedSummary;
}

// JUCE's standard plugin entry point.
juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new RoomCorrectionProcessor();
}
