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
    cascadeLeft.prepare(sampleRate);
    cascadeRight.prepare(sampleRate);
}

void RoomCorrectionProcessor::releaseResources()
{
    cascadeLeft.reset();
    cascadeRight.reset();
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
    {
        if (buffer.getNumChannels() >= 1)
            cascadeLeft.process(buffer.getWritePointer(0), buffer.getNumSamples());
        if (buffer.getNumChannels() >= 2)
            cascadeRight.process(buffer.getWritePointer(1), buffer.getNumSamples());
    }
}

juce::AudioProcessorEditor* RoomCorrectionProcessor::createEditor()
{
    return new RoomCorrectionEditor(*this);
}

void RoomCorrectionProcessor::getStateInformation(juce::MemoryBlock& destData)
{
    juce::ValueTree state("RoomCorrectionState");
    state.setProperty("loadedFilePathLeft", loadedFilePathLeft, nullptr);
    state.setProperty("loadedFilePathRight", loadedFilePathRight, nullptr);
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

        juce::String error;
        auto pathLeft = state.getProperty("loadedFilePathLeft", "").toString();
        if (pathLeft.isNotEmpty())
            loadCorrectionFile(Channel::Left, juce::File(pathLeft), error);

        auto pathRight = state.getProperty("loadedFilePathRight", "").toString();
        if (pathRight.isNotEmpty())
            loadCorrectionFile(Channel::Right, juce::File(pathRight), error);
    }
}

bool RoomCorrectionProcessor::loadCorrectionFile(Channel channel, const juce::File& jsonFile, juce::String& errorMessage)
{
    if (!jsonFile.existsAsFile())
    {
        errorMessage = "File not found: " + jsonFile.getFullPathName();
        return false;
    }

    auto& cascade = (channel == Channel::Left ? cascadeLeft : cascadeRight);
    auto text = jsonFile.loadFileAsString();
    if (cascade.loadFromJson(text, errorMessage))
    {
        auto summary = jsonFile.getFileNameWithoutExtension() + " (" + juce::String(cascade.getNumBands()) + " bands)";
        if (channel == Channel::Left)
        {
            loadedFilePathLeft = jsonFile.getFullPathName();
            loadedSummaryLeft = summary;
        }
        else
        {
            loadedFilePathRight = jsonFile.getFullPathName();
            loadedSummaryRight = summary;
        }
        return true;
    }
    return false;
}

juce::String RoomCorrectionProcessor::getLoadedDescription(Channel channel) const
{
    return channel == Channel::Left ? loadedSummaryLeft : loadedSummaryRight;
}

// JUCE's standard plugin entry point.
juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new RoomCorrectionProcessor();
}
