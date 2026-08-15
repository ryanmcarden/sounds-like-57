cmake_minimum_required(VERSION 3.22)
project(RoomCorrection VERSION 0.1.0)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_OSX_DEPLOYMENT_TARGET "11.0" CACHE STRING "Minimum macOS version")

include(FetchContent)
# Pinned to the newest JUCE 8.x point release, not the newer JUCE 9.x line --
# 9.0 shipped after this code was written (no visibility into its API from
# here), so 8.x is the version this CorrectionCascade/Processor/Editor code
# actually matches. Bumping to 9.x later should be a deliberate upgrade, not
# an accidental one from an unpinned tag.
FetchContent_Declare(
    JUCE
    GIT_REPOSITORY https://github.com/juce-framework/JUCE.git
    GIT_TAG 8.0.15
    GIT_SHALLOW TRUE
)
FetchContent_MakeAvailable(JUCE)

# AU format only for MVP -- both Luna and Logic host AU, neither needs VST3/AAX
# (see plan: Logic never supports VST3). Standalone is included too so the
# plugin can be sanity-checked on its own, without a DAW in the loop, as a
# first build/verification step.
juce_add_plugin(RoomCorrection
    COMPANY_NAME "RyanStudio"
    BUNDLE_ID "com.ryanstudio.roomcorrection"
    PLUGIN_MANUFACTURER_CODE Ryca
    PLUGIN_CODE Rceq
    FORMATS AU Standalone
    PRODUCT_NAME "Room Correction (Monitor Only)"
    IS_SYNTH FALSE
    NEEDS_MIDI_INPUT FALSE
    NEEDS_MIDI_OUTPUT FALSE
    IS_MIDI_EFFECT FALSE
    EDITOR_WANTS_KEYBOARD_FOCUS FALSE
    COPY_PLUGIN_AFTER_BUILD TRUE
)

target_sources(RoomCorrection PRIVATE
    Source/PluginProcessor.cpp
    Source/PluginEditor.cpp
)

target_compile_definitions(RoomCorrection PUBLIC
    JUCE_WEB_BROWSER=0
    JUCE_USE_CURL=0
    JUCE_DISPLAY_SPLASH_SCREEN=0
)

target_link_libraries(RoomCorrection PRIVATE
    juce::juce_audio_utils
    juce::juce_dsp
    juce::juce_recommended_config_flags
    juce::juce_recommended_lto_flags
    juce::juce_recommended_warning_flags
)

# Build:
#   cmake -B build -G Xcode
#   cmake --build build --config Release
# Or open build/RoomCorrection.xcodeproj directly in Xcode.
#
# First-build note: this was written without a macOS/Xcode toolchain to test
# against, so treat initial build errors (JUCE API drift between versions,
# CMake syntax) as expected first-pass issues, not a sign the DSP design is
# wrong -- the coefficient math in CorrectionCascade.h mirrors
# roomcal/correction.py's already-self-tested formulas line for line, which
# is the part most worth double-checking carefully if something sounds wrong
# once it's running.
