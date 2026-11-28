// Capture backends: open a capture card through one Windows API path and hand
// every frame, with timestamps, to a callback.
#pragma once

#include <cstdint>
#include <functional>
#include <memory>
#include <optional>
#include <string>

namespace lowlat {

struct CapturedFrame {
    int64_t arrivalHns = 0;  // QPC when the application received the frame
    int64_t deviceHns = 0;   // QPC the driver attached to the frame, 0 = not available
    int64_t sampleTimeHns = 0;
    std::optional<uint32_t> top;     // stamp decoded from the top band
    std::optional<uint32_t> bottom;  // stamp decoded from the bottom band

    // Pixels of the frame, only when CaptureOptions::deliverPixels is set (Media Foundation
    // backend). Valid only for the duration of the sink call: the buffer is locked around it.
    const uint8_t* pixels = nullptr;
    int pitch = 0;  // bytes per row of `pixels` (top row first)
    int width = 0;
    int height = 0;
    int layout = 0;  // PixelLayout value
};

struct CaptureOptions {
    std::wstring device = L"USB3 Video";  // case-insensitive substring of the friendly name
    std::string format = "yuy2";          // yuy2 | mjpeg | nv12
    int width = 1920;
    int height = 1080;
    int fps = 60;
    bool decodeStamps = true;
    bool deliverPixels = false;  // hand the locked frame buffer to the sink (see CapturedFrame::pixels)
    std::string snapshotPath;  // if set: save the luma of the first frame whose top stamp fails (PGM)
};

using FrameSink = std::function<void(const CapturedFrame&)>;

class CaptureBackend {
public:
    virtual ~CaptureBackend() = default;
    virtual bool start(const CaptureOptions& options, FrameSink sink, std::string& err) = 0;
    virtual void stop() = 0;
    // What was actually opened, e.g. "mf: USB3 Video YUY2 1920x1080@60 -> YUY2".
    virtual std::string describe() const = 0;
};

std::unique_ptr<CaptureBackend> makeMediaFoundationBackend();
std::unique_ptr<CaptureBackend> makeDirectShowBackend();

// Prints capture devices and their native formats (Media Foundation view).
void listCaptureDevices();

// Luma accessors for the pixel layouts the backends deliver.
enum class PixelLayout { Yuy2, Uyvy, Nv12, Bgra };

struct LumaView {
    const uint8_t* data = nullptr;
    int pitch = 0;  // bytes per row; negative for bottom-up images
    int width = 0;
    int height = 0;
    PixelLayout layout = PixelLayout::Yuy2;

    int operator()(int x, int y) const
    {
        const uint8_t* row = data + int64_t(y) * pitch;
        switch (layout) {
        case PixelLayout::Yuy2: return row[x * 2];
        case PixelLayout::Uyvy: return row[x * 2 + 1];
        case PixelLayout::Nv12: return row[x];
        case PixelLayout::Bgra: {
            const uint8_t* p = row + x * 4;
            return (p[0] * 29 + p[1] * 150 + p[2] * 77) >> 8;
        }
        }
        return 0;
    }
};

void decodeStamps(const LumaView& view, CapturedFrame& frame);

// Writes the luma plane as a binary PGM image (for diagnosing unreadable stamps).
bool writePgm(const LumaView& view, const std::string& path);

std::string narrowUtf8(const std::wstring& w);
bool containsNoCase(const std::wstring& haystack, const std::wstring& needle);

} // namespace lowlat
