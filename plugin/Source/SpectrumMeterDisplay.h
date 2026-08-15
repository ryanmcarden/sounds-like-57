#pragma once

#include <juce_gui_basics/juce_gui_basics.h>
#include <algorithm>
#include <cmath>
#include <vector>

// Live pre/post-EQ spectrum display, updated from the editor's Timer pulling
// fresh FFT data out of the processor's two SpectrumAnalyzer instances.
// Deliberately mono-summed (L+R averaged) for both pre and post, not four
// separate per-channel traces -- the correction curve display above this
// already shows L/R separately; this meter is about seeing the EQ's live
// effect, not re-showing the per-channel correction shape.
class SpectrumMeterDisplay : public juce::Component
{
public:
    void setSpectra(const std::vector<float>& freqsHzIn, const std::vector<float>& preDbIn, const std::vector<float>& postDbIn)
    {
        freqsHz = freqsHzIn;
        preDb = preDbIn;
        postDb = postDbIn;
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

        // TEMPORARY diagnostic: draws unconditionally, regardless of data
        // state. If this bright magenta X doesn't show up either, the bug is
        // something more fundamental about this component's rendering (size,
        // z-order, visibility), not the curve-from-data logic below -- a
        // completely different category of fix.
        g.setColour(juce::Colours::magenta);
        g.drawLine(bounds.getX(), bounds.getY(), bounds.getRight(), bounds.getBottom(), 3.0f);
        g.drawLine(bounds.getX(), bounds.getBottom(), bounds.getRight(), bounds.getY(), 3.0f);

        if (freqsHz.empty() || (preDb.empty() && postDb.empty()))
        {
            g.setColour(juce::Colours::grey);
            g.drawText("No signal", bounds, juce::Justification::centred);
            return;
        }

        // Drawn as individual line segments (g.drawLine), not a juce::Path --
        // deliberately, since a Path built from ~1000 points via
        // startNewSubPath/lineTo and stroked with strokePath was silently
        // rendering nothing (confirmed by a clean synthetic sine-shaped
        // curve, guaranteed finite/sane data, going through the identical
        // code and still not appearing), while individual drawLine segments
        // are the same primitive already confirmed working via the magenta
        // test X above. Whatever the Path-specific issue was, this sidesteps
        // it entirely rather than continuing to chase it.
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

        drawCurve(preDb, juce::Colours::white);
        drawCurve(postDb, juce::Colours::lime);

        // TEMPORARY diagnostic: a clean, synthetic curve run through the
        // exact same drawCurve mechanism as pre/post, to confirm whether
        // the mechanism itself works for well-behaved data. If this red
        // curve shows up but pre/post still don't, the bug is specifically
        // in the real FFT data (a bad value the max-readout doesn't catch);
        // if this doesn't show up either, the bug is in drawCurve itself.
        {
            std::vector<float> fakeDb(freqsHz.size());
            for (size_t i = 0; i < freqsHz.size(); ++i)
                fakeDb[i] = -40.0f + 30.0f * std::sin(static_cast<float>(i) * 0.02f);
            drawCurve(fakeDb, juce::Colours::red);
        }

        g.setFont(12.0f);
        g.setColour(juce::Colours::white);
        g.drawText("Pre", juce::Rectangle<float>(bounds.getX() + 4, bounds.getY() + 2, 30, 14), juce::Justification::centredLeft);
        g.setColour(juce::Colours::lime);
        g.drawText("Post", juce::Rectangle<float>(bounds.getX() + 38, bounds.getY() + 2, 36, 14), juce::Justification::centredLeft);

        // Plain-number diagnostic: max level of each curve and how many times
        // setSpectra() has been called. Curve lines can be genuinely hard to
        // read in a screenshot (thin, near a floor/border) -- this gives an
        // unambiguous "is data actually updating" answer independent of that.
        float preMax = preDb.empty() ? -999.0f : *std::max_element(preDb.begin(), preDb.end());
        float postMax = postDb.empty() ? -999.0f : *std::max_element(postDb.begin(), postDb.end());
        juce::String diag = "Pre:" + juce::String(preMax, 1) + "dB Post:" + juce::String(postMax, 1)
                             + "dB n=" + juce::String(updateCount)
                             + " sizes(f/pre/post)=" + juce::String(freqsHz.size()) + "/"
                             + juce::String(preDb.size()) + "/" + juce::String(postDb.size());
        g.setColour(juce::Colours::yellow);
        g.drawText(diag, juce::Rectangle<float>(bounds.getX() + 4, bounds.getBottom() - 16, bounds.getWidth() - 8, 14),
                   juce::Justification::centredLeft);
    }

private:
    std::vector<float> freqsHz, preDb, postDb;
    int updateCount = 0;
};
