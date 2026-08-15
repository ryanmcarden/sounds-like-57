#pragma once

#include <juce_gui_basics/juce_gui_basics.h>
#include <algorithm>
#include <cmath>
#include <vector>

// Live pre/post-EQ spectrum display, per channel (4 curves: pre-L, pre-R,
// post-L, post-R), updated from the editor's Timer pulling fresh FFT data
// out of the processor's 4 independent SpectrumAnalyzer instances.
class SpectrumMeterDisplay : public juce::Component
{
public:
    void setSpectra(const std::vector<float>& freqsHzIn, const std::vector<float>& preLIn,
                     const std::vector<float>& preRIn, const std::vector<float>& postLIn,
                     const std::vector<float>& postRIn)
    {
        freqsHz = freqsHzIn;
        preL = preLIn;
        preR = preRIn;
        postL = postLIn;
        postR = postRIn;
        ++updateCount;
        repaint();
    }

    void paint(juce::Graphics& g) override
    {
        auto bounds = getLocalBounds().toFloat();
        g.setColour(juce::Colours::black);
        g.fillRect(bounds);

        constexpr float minFreq = 20.0f, maxFreq = 20000.0f;
        constexpr float minDb = -80.0f, maxDb = 0.0f;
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
        for (float db : { -60.0f, -40.0f, -20.0f })
            g.drawHorizontalLine(juce::roundToInt(yForDb(db)), bounds.getX(), bounds.getRight());

        // Axis labels -- frequency along the bottom, dB along the left edge.
        g.setFont(10.0f);
        g.setColour(juce::Colours::grey);
        struct FreqLabel { float hz; const char* text; };
        for (auto fl : { FreqLabel{20, "20"}, FreqLabel{50, "50"}, FreqLabel{100, "100"}, FreqLabel{200, "200"},
                          FreqLabel{500, "500"}, FreqLabel{1000, "1k"}, FreqLabel{2000, "2k"}, FreqLabel{5000, "5k"},
                          FreqLabel{10000, "10k"}, FreqLabel{20000, "20k"} })
        {
            float x = xForFreq(fl.hz);
            g.drawText(fl.text, juce::Rectangle<float>(x - 15.0f, bounds.getBottom() - 30.0f, 30.0f, 12.0f),
                       juce::Justification::centred);
        }
        for (float db : { 0.0f, -20.0f, -40.0f, -60.0f, -80.0f })
        {
            float y = yForDb(db);
            g.drawText(juce::String(static_cast<int>(db)), juce::Rectangle<float>(bounds.getX() + 2.0f, y - 7.0f, 28.0f, 14.0f),
                       juce::Justification::centredLeft);
        }

        // Diagnostic X kept as a lightweight ongoing "this component is
        // definitely rendering" sanity check -- it's what identified an
        // earlier Path-rendering bug (see drawCurve below).
        g.setColour(juce::Colours::deepskyblue);
        g.drawLine(bounds.getX(), bounds.getY(), bounds.getRight(), bounds.getBottom(), 3.0f);
        g.drawLine(bounds.getX(), bounds.getBottom(), bounds.getRight(), bounds.getY(), 3.0f);

        if (freqsHz.empty())
        {
            g.setColour(juce::Colours::grey);
            g.drawText("No signal", bounds, juce::Justification::centred);
            return;
        }

        // Drawn as individual line segments (g.drawLine), not a juce::Path --
        // deliberately: a Path built from ~1000 points via
        // startNewSubPath/lineTo and stroked with strokePath was silently
        // rendering nothing in this environment, while individual drawLine
        // segments (the same primitive the diagnostic X above uses) work.
        auto drawCurve = [&](const std::vector<float>& db, juce::Colour colour) {
            if (db.size() != freqsHz.size())
                return;
            g.setColour(colour);
            bool havePrev = false;
            float prevX = 0.0f, prevY = 0.0f;
            for (size_t i = 0; i < freqsHz.size(); ++i)
            {
                if (freqsHz[i] < minFreq)
                    continue;
                float x = xForFreq(freqsHz[i]);
                float rawDb = db[i];
                float y = std::isfinite(rawDb) ? yForDb(rawDb) : yForDb(minDb);
                if (!std::isfinite(x) || !std::isfinite(y))
                    continue;
                if (havePrev)
                    g.drawLine(prevX, prevY, x, y, 1.5f);
                prevX = x;
                prevY = y;
                havePrev = true;
            }
        };

        drawCurve(preL, juce::Colours::orange);
        drawCurve(preR, juce::Colours::yellow);
        drawCurve(postL, juce::Colours::lime);
        drawCurve(postR, juce::Colours::cyan);

        // Legend -- shifted right of x=32 so it doesn't sit on top of the
        // "0" dB axis label, which lives right at the left edge.
        g.setFont(11.0f);
        struct Legend { const char* text; juce::Colour colour; };
        float legendX = bounds.getX() + 34.0f;
        for (auto l : { Legend{"Pre-L", juce::Colours::orange}, Legend{"Pre-R", juce::Colours::yellow},
                        Legend{"Post-L", juce::Colours::lime}, Legend{"Post-R", juce::Colours::cyan} })
        {
            g.setColour(l.colour);
            g.drawText(l.text, juce::Rectangle<float>(legendX, bounds.getY() + 2, 42, 14), juce::Justification::centredLeft);
            legendX += 44.0f;
        }

        // Plain-number diagnostic: max level of each curve and how many times
        // setSpectra() has been called -- an unambiguous "is data actually
        // updating" answer independent of how easy the curve lines are to
        // read in a screenshot.
        auto maxOf = [](const std::vector<float>& v) { return v.empty() ? -999.0f : *std::max_element(v.begin(), v.end()); };
        juce::String diag = "L:" + juce::String(maxOf(preL), 0) + "/" + juce::String(maxOf(postL), 0)
                             + "dB R:" + juce::String(maxOf(preR), 0) + "/" + juce::String(maxOf(postR), 0)
                             + "dB n=" + juce::String(updateCount);
        g.setColour(juce::Colours::white);
        g.drawText(diag, juce::Rectangle<float>(bounds.getX() + 4, bounds.getBottom() - 16, bounds.getWidth() - 8, 14),
                   juce::Justification::centredLeft);
    }

private:
    std::vector<float> freqsHz, preL, preR, postL, postR;
    int updateCount = 0;
};
