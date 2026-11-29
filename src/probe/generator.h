// Stamp generator: draws a numbered frame on a chosen display output every
// refresh and records when each frame reached the screen.
#pragma once

#include <windows.h>

#include <atomic>
#include <cstdint>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace lowlat {

struct OutputInfo {
    int index = 0;  // flat index across adapters, used on the command line
    std::wstring adapter;
    std::wstring device;  // \\.\DISPLAYn
    RECT desktop{};
    int currentWidth = 0;
    int currentHeight = 0;
    int currentHz = 0;
};

std::vector<OutputInfo> enumerateOutputs();

struct GenOptions {
    int output = 0;
    int width = 1920;
    int height = 1080;
    double refreshHz = 60.0;  // 59.94 and 29.97 map to the NTSC rationals (60000/1001)
    bool exclusive = true;  // exclusive fullscreen with a mode switch; false = borderless window
    bool stamps = true;     // draw the machine-readable stamps
    bool clock = true;      // draw the predicted display time in ms (for the phone test)
    double windowScale = 1.0;  // borderless window size as a fraction of the output
    bool windowBottom = false;  // place that window in the bottom-left corner instead of top-left
    // Each content frame (stamp, clock, frame number) is drawn for this many refreshes, as a game
    // whose frame rate is a fraction of the signal's. The clock shows the predicted time the content
    // first reached the screen, so the phone test still measures from its first appearance.
    int holdRefreshes = 1;
    // 0 = the plain grey picture (the default). Above 0: a textured scene that pans this many
    // pixels a second (of the generator's picture) under the stamps and clock, with an object
    // moving over it (motion.h). Content frame time, not refreshes, sets the positions.
    double motionPixelsPerSecond = 0;
    // Game hitches (hitch.h, 3-1 catch-up), in refreshes: a burst every hitchEvery refreshes (0 = none), its second
    // hitch hitchPair refreshes after the first (0 = one a burst).
    int64_t hitchEvery = 0;
    int64_t hitchPair = 0;
};

struct DisplayRecord {
    uint32_t frame = 0;      // value drawn in the stamp (DXGI present count)
    int64_t presentHns = 0;  // QPC when Present() returned
    int64_t displayHns = 0;  // QPC of the vblank at which the frame was shown; 0 = unknown
};

class Generator {
public:
    Generator() = default;
    Generator(const Generator&) = delete;
    Generator& operator=(const Generator&) = delete;
    ~Generator();

    // Opens the window and starts drawing. Returns false with `err` on failure.
    bool start(const GenOptions& options, std::string& err);
    void stop();

    // Records with display times resolved (call after stop()).
    std::vector<DisplayRecord> records() const;

    std::string method() const;    // how display times were obtained
    std::string modeText() const;  // e.g. "1920x1080@60.000 exclusive"
    int64_t refreshPeriodHns() const { return periodHns_; }
    uint64_t statsSamples() const { return statsOk_; }
    bool quitRequested() const { return quit_; }  // Esc pressed in the window

private:
    void threadMain(GenOptions options);
    void fail(const std::string& message);

    std::thread thread_;
    std::atomic<bool> stop_{false};
    std::atomic<bool> quit_{false};
    std::atomic<int> state_{0};  // 0 = starting, 1 = running, 2 = failed

    mutable std::mutex mutex_;
    std::string error_;
    std::string method_;
    std::string mode_;
    std::vector<DisplayRecord> records_;
    struct Known {
        uint32_t frame;
        uint32_t refresh;
        int64_t displayHns;
    };
    std::vector<Known> known_;
    std::atomic<int64_t> periodHns_{166'667};
    std::atomic<uint64_t> statsOk_{0};
};

} // namespace lowlat
