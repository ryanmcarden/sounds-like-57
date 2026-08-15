#pragma once

#include <juce_gui_basics/juce_gui_basics.h>
#include <cmath>
#include <vector>

// Log-frequency / dB plot of a correction curve. Not real-time -- just
// repainted whenever a new correction is loaded, since the curve only
// changes on load, not per audio block.
class ResponseCurveDisplay : public juce::Component
{
public:
    void setCurves(std::vector<float> freqsHzIn, std::vector<float> magDbLeftIn, std::vector<float> magDbRightIn)
    {
        freqsHz = std::move(freqsHzIn);
        magDbLeft = std::move(magDbLeftIn);
        magDbRight = std::move(magDbRightIn);
        repaint();
    }

    void paint(juce::Graphics& g) override
    {
        auto bounds = getLocalBounds().toFloat();
        g.setColour(juce::Colours::black);
        g.fillRect(bounds);

        constexpr float minFreq = 20.0f, maxFreq = 20000.0f;
        constexpr float minDb = -12.0f, maxDb = 12.0f;
        const float logMin = std::log10(minFreq), logMax = std::log10(maxFreq);

        auto xForFreq = [&](float f) {
            float t = (std::log10(juce::jmax(f, minFreq)) - logMin) / (logMax - logMin);
            return bounds.getX() + t * bounds.getWidth();
        };
        auto yForDb = [&](float db) {
            float t = (juce::jlimit(minDb, maxDb, db) - minDb) / (maxDb - minDb);
            return bounds.getBottom() - t * bounds.getHeight();
        };

        g.setColour(juce::Colours::darkgrey);
        for (float f : { 20.0f, 50.0f, 100.0f, 200.0f, 500.0f, 1000.0f, 2000.0f, 5000.0f, 10000.0f, 20000.0f })
            g.drawVerticalLine(juce::roundToInt(xForFreq(f)), bounds.getY(), bounds.getBottom());
        for (float db : { -12.0f, -6.0f, 6.0f, 12.0f })
            g.drawHorizontalLine(juce::roundToInt(yForDb(db)), bounds.getX(), bounds.getRight());

        g.setColour(juce::Colours::grey);
        g.drawHorizontalLine(juce::roundToInt(yForDb(0.0f)), bounds.getX(), bounds.getRight());

        bool haveLeft = !freqsHz.empty() && freqsHz.size() == magDbLeft.size();
        bool haveRight = !freqsHz.empty() && freqsHz.size() == magDbRight.size();

        if (!haveLeft && !haveRight)
        {
            g.setColour(juce::Colours::grey);
            g.drawText("No correction loaded", bounds, juce::Justification::centred);
            return;
        }

        auto drawCurve = [&](const std::vector<float>& magDb, juce::Colour colour) {
            juce::Path path;
            for (size_t i = 0; i < freqsHz.size(); ++i)
            {
                float x = xForFreq(freqsHz[i]);
                float y = yForDb(magDb[i]);
                if (i == 0)
                    path.startNewSubPath(x, y);
                else
                    path.lineTo(x, y);
            }
            g.setColour(colour);
            g.strokePath(path, juce::PathStrokeType(2.0f));
        };

        if (haveLeft)
            drawCurve(magDbLeft, juce::Colours::orange);
        if (haveRight)
            drawCurve(magDbRight, juce::Colours::cyan);

        // Small legend so orange/cyan are identifiable, not just "two lines".
        // Uses fresh rectangles (not `bounds`, already consumed above) so this
        // can't accidentally mutate layout state used elsewhere in paint().
        g.setFont(12.0f);
        if (haveLeft)
        {
            g.setColour(juce::Colours::orange);
            g.drawText("L", juce::Rectangle<float>(bounds.getX() + 4, bounds.getY() + 2, 16, 14), juce::Justification::centredLeft);
        }
        if (haveRight)
        {
            g.setColour(juce::Colours::cyan);
            g.drawText("R", juce::Rectangle<float>(bounds.getX() + 24, bounds.getY() + 2, 16, 14), juce::Justification::centredLeft);
        }
    }

private:
    std::vector<float> freqsHz, magDbLeft, magDbRight;
};
