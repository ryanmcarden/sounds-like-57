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
    preAnalyzer.prepare(sampleRate);
    postAnalyzer.prepare(sampleRate);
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

    const int numSamples = buffer.getNumSamples();
    const int numChannels = buffer.getNumChannels();

    // Pre-EQ spectrum: mono sum of whatever arrived, before any processing.
    for (int n = 0; n < numSamples; ++n)
    {
        float sum = 0.0f;
        for (int ch = 0; ch < numChannels; ++ch)
            sum += buffer.getSample(ch, n);
        preAnalyzer.pushSample(numChannels > 0 ? sum / static_cast<float>(numChannels) : 0.0f);
    }

    if (!isBypassed())
    {
        if (numChannels >= 1)
            cascadeLeft.process(buffer.getWritePointer(0), numSamples);
        if (numChannels >= 2)
            cascadeRight.process(buffer.getWritePointer(1), numSamples);
    }

    // Post-EQ spectrum: mono sum of the final output (== pre if bypassed,
    // which correctly shows the two curves overlapping while bypassed).
    for (int n = 0; n < numSamples; ++n)
    {
        float sum = 0.0f;
        for (int ch = 0; ch < numChannels; ++ch)
            sum += buffer.getSample(ch, n);
        postAnalyzer.pushSample(numChannels > 0 ? sum / static_cast<float>(numChannels) : 0.0f);
    }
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
            loadStereoCorrectionFile(juce::File(path), error);
        }
    }
}

bool RoomCorrectionProcessor::loadStereoCorrectionFile(const juce::File& jsonFile, juce::String& errorMessage)
{
    if (!jsonFile.existsAsFile())
    {
        errorMessage = "File not found: " + jsonFile.getFullPathName();
        return false;
    }

    auto parsed = juce::JSON::parse(jsonFile.loadFileAsString());
    if (!parsed.isObject())
    {
        errorMessage = "Expected a stereo correction file with \"left\"/\"right\" keys "
                        "(from manage_setups.py export-stereo)";
        return false;
    }

    juce::String leftError, rightError;
    bool leftOk = cascadeLeft.loadFromVar(parsed.getProperty("left", juce::var()), leftError);
    bool rightOk = cascadeRight.loadFromVar(parsed.getProperty("right", juce::var()), rightError);

    if (!leftOk && !rightOk)
    {
        errorMessage = "Left: " + leftError + " | Right: " + rightError;
        return false;
    }

    loadedFilePath = jsonFile.getFullPathName();
    loadedSummary = jsonFile.getFileNameWithoutExtension()
                     + " (L:" + (leftOk ? juce::String(cascadeLeft.getNumBands()) + " bands" : "failed: " + leftError)
                     + ", R:" + (rightOk ? juce::String(cascadeRight.getNumBands()) + " bands" : "failed: " + rightError)
                     + ")";
    return true;
}

// JUCE's standard plugin entry point.
juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new RoomCorrectionProcessor();
}
