// Low-latency renderer: a borderless window that covers one display output and a
// flip-model swap chain. Each captured YUY2 frame is copied into a dynamic texture,
// converted to RGB in a pixel shader and presented at once, on the capture thread.
#pragma once

#include <windows.h>

#include <atomic>
#include <cstdint>
#include <string>
#include <vector>

namespace lowlat {

struct ViewOutput {
    int index = 0;
    std::wstring adapter;
    std::wstring device;  // \\.\DISPLAYn
    RECT desktop{};
    bool primary = false;
    int hz = 0;
};

std::vector<ViewOutput> enumerateViewOutputs();

enum class PresentMode {
    Tearing,  // Present(0, ALLOW_TEARING): shown at once (or as soon as VRR allows)
    Vsync,    // Present(1, 0): shown at the next vblank
};

struct RenderOptions {
    int output = -1;  // -1 = primary output
    int sourceWidth = 1920;
    int sourceHeight = 1080;
    PresentMode present = PresentMode::Tearing;
    bool limitedRange = true;  // 16-235 luma (typical for HDMI YUV)
    bool bt709 = true;         // false = BT.601
    bool clock = true;         // draw this PC's display-time clock (ms) for the phone test
    double windowScale = 1.0;  // < 1: a window that does not cover the output (composed by DWM)
};

struct PresentTiming {
    int64_t uploadDoneHns = 0;   // texture copy finished
    int64_t presentDoneHns = 0;  // Present() returned
    int64_t clockHns = 0;        // value drawn in the clock (predicted display time)
    bool ok = false;
};

class Renderer {
public:
    Renderer() = default;
    Renderer(const Renderer&) = delete;
    Renderer& operator=(const Renderer&) = delete;
    ~Renderer();

    // Creates the window, device and swap chain on the calling thread.
    bool create(const RenderOptions& options, std::string& err);
    void destroy();

    // Uploads and presents one YUY2 frame. Called from the capture thread only.
    PresentTiming presentYuy2(const uint8_t* pixels, int pitch);

    HWND window() const { return hwnd_; }
    std::string describe() const { return describe_; }
    bool tearingSupported() const { return tearing_; }
    int64_t refreshPeriodHns() const { return periodHns_; }

private:
    struct Impl;
    Impl* impl_ = nullptr;
    HWND hwnd_ = nullptr;
    std::string describe_;
    bool tearing_ = false;
    int64_t periodHns_ = 166'667;
};

} // namespace lowlat
