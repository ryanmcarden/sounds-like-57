#include "PluginProcessor.h"
#include "PluginEditor.h"

namespace
{
// Global (cross-session, cross-instance) "last used correction file" --
// separate from getStateInformation/setStateInformation, which only restore
// state for a DAW session that was saved *with the plugin already inserted*.
// This covers the case that doesn't: a freshly-inserted new plugin instance,
// in a new session or a new track, with no prior session state to restore
// from at all. Plain text file (just the path) rather than JUCE's
// PropertiesFile/ValueTree machinery -- simplest thing that works, smaller
// surface area to get subtly wrong in code that can't be compiled here.
juce::File getLastUsedFile()
{
    return juce::File::getSpecialLocation(juce::File::userApplicationDataDirectory)
        .getChildFile("RyanStudio")
        .getChildFile("57-room-correction")
        .getChildFile("last_correction_path.txt");
}

void saveLastUsedPath(const juce::String& path)
{
    auto file = getLastUsedFile();
    file.getParentDirectory().createDirectory();
    file.replaceWithText(path);
}

juce::String loadLastUsedPath()
{
    auto file = getLastUsedFile();
    return file.existsAsFile() ? file.loadFileAsString().trim() : juce::String();
}
}

RoomCorrectionProcessor::RoomCorrectionProcessor()
    : juce::AudioProcessor(BusesProperties()
          .withInput("Input", juce::AudioChannelSet::stereo(), true)
          .withOutput("Output", juce::AudioChannelSet::stereo(), true))
{
    // Auto-load whatever correction was last used, anywhere -- a session's
    // own saved state (setStateInformation, called later by the host if
    // this instance is being restored rather than freshly inserted) still
    // takes priority and will override this with the session-specific file.
    auto lastPath = loadLastUsedPath();
    if (lastPath.isNotEmpty())
    {
        juce::String error;
        loadStereoCorrectionFile(juce::File(lastPath), error);
    }
}

void RoomCorrectionProcessor::prepareToPlay(double sampleRate, int /*samplesPerBlock*/)
{
    cascadeLeft.prepare(sampleRate);
    cascadeRight.prepare(sampleRate);
    preAnalyzerL.prepare(sampleRate);
    preAnalyzerR.prepare(sampleRate);
    postAnalyzerL.prepare(sampleRate);
    postAnalyzerR.prepare(sampleRate);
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

    // Pre-EQ spectra: per channel, before any processing.
    if (numChannels >= 1)
    {
        auto* dataL = buffer.getReadPointer(0);
        for (int n = 0; n < numSamples; ++n)
            preAnalyzerL.pushSample(dataL[n]);
    }
    if (numChannels >= 2)
    {
        auto* dataR = buffer.getReadPointer(1);
        for (int n = 0; n < numSamples; ++n)
            preAnalyzerR.pushSample(dataR[n]);
    }

    if (!isBypassed())
    {
        if (numChannels >= 1)
            cascadeLeft.process(buffer.getWritePointer(0), numSamples);
        if (numChannels >= 2)
            cascadeRight.process(buffer.getWritePointer(1), numSamples);
    }

    // Post-EQ spectra: per channel, final output (== pre if bypassed, which
    // correctly shows each channel's pre/post pair overlapping while bypassed).
    if (numChannels >= 1)
    {
        auto* dataL = buffer.getReadPointer(0);
        for (int n = 0; n < numSamples; ++n)
            postAnalyzerL.pushSample(dataL[n]);
    }
    if (numChannels >= 2)
    {
        auto* dataR = buffer.getReadPointer(1);
        for (int n = 0; n < numSamples; ++n)
            postAnalyzerR.pushSample(dataR[n]);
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
    saveLastUsedPath(loadedFilePath);
    return true;
}

// JUCE's standard plugin entry point.
juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new RoomCorrectionProcessor();
}
