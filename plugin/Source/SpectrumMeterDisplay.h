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

        // Axis labels -- frequency along the bottom, dB along the left edge.
        // Purely cosmetic/readability, drawn after the gridlines they annotate.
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
        // definitely rendering" sanity check -- it's what identified the
        // earlier Path-rendering bug (see drawCurve below).
        g.setColour(juce::Colours::deepskyblue);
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

        drawCurve(preDb, juce::Colours::hotpink);
        drawCurve(postDb, juce::Colours::lime);

        // Synthetic reference curve (clean sine shape, known-good data)
        // through the same drawCurve mechanism as pre/post -- kept as an
        // ongoing sanity check distinguishing "rendering broke" from
        // "real FFT data looks wrong," same role that found the earlier bug.
        {
            std::vector<float> fakeDb(freqsHz.size());
            for (size_t i = 0; i < freqsHz.size(); ++i)
                fakeDb[i] = -40.0f + 30.0f * std::sin(static_cast<float>(i) * 0.02f);
            drawCurve(fakeDb, juce::Colours::orange);
        }

        // Shifted right of x=32 so it doesn't sit on top of the "0" dB axis
        // label, which lives right at the left edge.
        g.setFont(12.0f);
        g.setColour(juce::Colours::hotpink);
        g.drawText("Pre", juce::Rectangle<float>(bounds.getX() + 34, bounds.getY() + 2, 30, 14), juce::Justification::centredLeft);
        g.setColour(juce::Colours::lime);
        g.drawText("Post", juce::Rectangle<float>(bounds.getX() + 68, bounds.getY() + 2, 36, 14), juce::Justification::centredLeft);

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
