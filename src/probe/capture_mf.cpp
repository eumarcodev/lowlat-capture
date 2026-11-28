// Media Foundation backend: IMFSourceReader in synchronous mode on its own
// thread. On Windows 10/11 this path goes through the Windows Camera Frame
// Server unless EnableFrameServerMode is 0.
#include "capture.h"

#include "clock.h"
#include "stamp.h"

#include <mfapi.h>
#include <mferror.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <wrl/client.h>

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cwctype>
#include <thread>
#include <vector>

using Microsoft::WRL::ComPtr;

namespace lowlat {

std::string narrowUtf8(const std::wstring& w)
{
    if (w.empty()) return {};
    const int n = WideCharToMultiByte(CP_UTF8, 0, w.c_str(), int(w.size()), nullptr, 0, nullptr, nullptr);
    std::string s(size_t(n), '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.c_str(), int(w.size()), s.data(), n, nullptr, nullptr);
    return s;
}

bool containsNoCase(const std::wstring& haystack, const std::wstring& needle)
{
    auto lower = [](std::wstring s) {
        for (auto& c : s) c = wchar_t(std::towlower(c));
        return s;
    };
    return lower(haystack).find(lower(needle)) != std::wstring::npos;
}

void decodeStamps(const LumaView& view, CapturedFrame& frame)
{
    frame.top = stamp::decodeBand(view, view.width, view.height, stamp::kTopBand);
    frame.bottom = stamp::decodeBand(view, view.width, view.height, stamp::kBottomBand);
}

bool writePgm(const LumaView& view, const std::string& path)
{
    FILE* f = nullptr;
    if (fopen_s(&f, path.c_str(), "wb") != 0 || !f) return false;
    std::fprintf(f, "P5\n%d %d\n255\n", view.width, view.height);
    std::vector<uint8_t> row(size_t(view.width));
    for (int y = 0; y < view.height; ++y) {
        for (int x = 0; x < view.width; ++x) row[size_t(x)] = uint8_t(view(x, y));
        std::fwrite(row.data(), 1, row.size(), f);
    }
    std::fclose(f);
    return true;
}

namespace {

// System QPC time (100 ns) at which the driver captured the sample. Defined in
// newer SDKs as MFSampleExtension_DeviceReferenceSystemTime; declared here so
// the build does not depend on the SDK version. If the GUID is not present the
// lookup simply fails and the device time is reported as unavailable.
constexpr GUID kDeviceReferenceSystemTime = {0x6523775a, 0xba2d, 0x405f, {0xb2, 0xc5, 0x01, 0xff, 0x88, 0xe2, 0xe8, 0xf6}};

std::string fourcc(const GUID& subtype)
{
    if (subtype == MFVideoFormat_YUY2) return "YUY2";
    if (subtype == MFVideoFormat_MJPG) return "MJPG";
    if (subtype == MFVideoFormat_NV12) return "NV12";
    if (subtype == MFVideoFormat_UYVY) return "UYVY";
    if (subtype == MFVideoFormat_RGB32) return "RGB32";
    if (subtype == MFVideoFormat_ARGB32) return "ARGB32";
    char buf[5] = {char(subtype.Data1), char(subtype.Data1 >> 8), char(subtype.Data1 >> 16), char(subtype.Data1 >> 24), 0};
    return buf;
}

GUID subtypeFor(const std::string& format)
{
    if (format == "mjpeg" || format == "mjpg") return MFVideoFormat_MJPG;
    if (format == "nv12") return MFVideoFormat_NV12;
    return MFVideoFormat_YUY2;
}

struct MfRuntime {
    MfRuntime() { ok = SUCCEEDED(MFStartup(MF_VERSION, MFSTARTUP_LITE)); }
    ~MfRuntime()
    {
        if (ok) MFShutdown();
    }
    bool ok = false;
};

std::vector<ComPtr<IMFActivate>> enumerateDevices()
{
    std::vector<ComPtr<IMFActivate>> out;
    ComPtr<IMFAttributes> attr;
    if (FAILED(MFCreateAttributes(&attr, 1))) return out;
    attr->SetGUID(MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE, MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP_GUID);
    IMFActivate** devices = nullptr;
    UINT32 count = 0;
    if (FAILED(MFEnumDeviceSources(attr.Get(), &devices, &count))) return out;
    for (UINT32 i = 0; i < count; ++i) {
        out.emplace_back(devices[i]);
        devices[i]->Release();
    }
    CoTaskMemFree(devices);
    return out;
}

std::wstring friendlyName(IMFActivate* a)
{
    wchar_t* name = nullptr;
    UINT32 len = 0;
    std::wstring s;
    if (SUCCEEDED(a->GetAllocatedString(MF_DEVSOURCE_ATTRIBUTE_FRIENDLY_NAME, &name, &len))) {
        s = name;
        CoTaskMemFree(name);
    }
    return s;
}

class MfBackend final : public CaptureBackend {
public:
    ~MfBackend() override { stop(); }

    bool start(const CaptureOptions& o, FrameSink sink, std::string& err) override
    {
        if (!rt_.ok) {
            err = "MFStartup failed";
            return false;
        }
        options_ = o;
        sink_ = std::move(sink);

        ComPtr<IMFActivate> chosen;
        for (auto& d : enumerateDevices()) {
            if (containsNoCase(friendlyName(d.Get()), o.device)) {
                chosen = d;
                break;
            }
        }
        if (!chosen) {
            err = "no capture device matches \"" + narrowUtf8(o.device) + "\" (see `lowlat-probe list`)";
            return false;
        }
        deviceName_ = friendlyName(chosen.Get());

        ComPtr<IMFMediaSource> source;
        HRESULT hr = chosen->ActivateObject(IID_PPV_ARGS(&source));
        if (FAILED(hr)) {
            err = "could not open the device (is another app using it?)";
            return false;
        }
        source_ = source;

        const GUID wanted = subtypeFor(o.format);
        const bool decode = (wanted == MFVideoFormat_MJPG);

        ComPtr<IMFAttributes> attr;
        MFCreateAttributes(&attr, 3);
        attr->SetUINT32(MF_LOW_LATENCY, TRUE);
        if (decode) attr->SetUINT32(MF_SOURCE_READER_ENABLE_ADVANCED_VIDEO_PROCESSING, TRUE);
        hr = MFCreateSourceReaderFromMediaSource(source.Get(), attr.Get(), &reader_);
        if (FAILED(hr)) {
            err = "MFCreateSourceReaderFromMediaSource failed";
            return false;
        }

        // Pick the native type that matches format, size and frame rate.
        ComPtr<IMFMediaType> native;
        for (DWORD i = 0;; ++i) {
            ComPtr<IMFMediaType> t;
            if (FAILED(reader_->GetNativeMediaType(DWORD(MF_SOURCE_READER_FIRST_VIDEO_STREAM), i, &t))) break;
            GUID sub{};
            UINT32 w = 0, h = 0, num = 0, den = 1;
            t->GetGUID(MF_MT_SUBTYPE, &sub);
            MFGetAttributeSize(t.Get(), MF_MT_FRAME_SIZE, &w, &h);
            MFGetAttributeRatio(t.Get(), MF_MT_FRAME_RATE, &num, &den);
            const double fps = den ? double(num) / den : 0.0;
            if (sub == wanted && int(w) == o.width && int(h) == o.height && std::abs(fps - o.fps) < 0.5) {
                native = t;
                break;
            }
        }
        if (!native) {
            err = "the device has no " + o.format + " " + std::to_string(o.width) + "x" + std::to_string(o.height) + "@" +
                  std::to_string(o.fps) + " mode (see `lowlat-probe list`)";
            return false;
        }
        hr = reader_->SetCurrentMediaType(DWORD(MF_SOURCE_READER_FIRST_VIDEO_STREAM), nullptr, native.Get());
        if (FAILED(hr)) {
            err = "SetCurrentMediaType (native) failed";
            return false;
        }
        if (decode) {
            ComPtr<IMFMediaType> out;
            MFCreateMediaType(&out);
            out->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
            out->SetGUID(MF_MT_SUBTYPE, MFVideoFormat_YUY2);
            MFSetAttributeSize(out.Get(), MF_MT_FRAME_SIZE, UINT32(o.width), UINT32(o.height));
            hr = reader_->SetCurrentMediaType(DWORD(MF_SOURCE_READER_FIRST_VIDEO_STREAM), nullptr, out.Get());
            if (FAILED(hr)) {
                err = "Media Foundation could not decode MJPEG to YUY2";
                return false;
            }
        }

        ComPtr<IMFMediaType> current;
        reader_->GetCurrentMediaType(DWORD(MF_SOURCE_READER_FIRST_VIDEO_STREAM), &current);
        GUID outSub{};
        current->GetGUID(MF_MT_SUBTYPE, &outSub);
        if (outSub == MFVideoFormat_YUY2) layout_ = PixelLayout::Yuy2;
        else if (outSub == MFVideoFormat_UYVY) layout_ = PixelLayout::Uyvy;
        else if (outSub == MFVideoFormat_NV12) layout_ = PixelLayout::Nv12;
        else if (outSub == MFVideoFormat_RGB32 || outSub == MFVideoFormat_ARGB32) layout_ = PixelLayout::Bgra;
        else {
            err = "unsupported output subtype " + fourcc(outSub);
            return false;
        }
        INT32 stride = 0;
        if (FAILED(current->GetUINT32(MF_MT_DEFAULT_STRIDE, reinterpret_cast<UINT32*>(&stride))) || stride == 0) {
            stride = (layout_ == PixelLayout::Nv12) ? o.width : (layout_ == PixelLayout::Bgra ? o.width * 4 : o.width * 2);
        }
        defaultStride_ = stride;

        describe_ = "mf: " + narrowUtf8(deviceName_) + " " + fourcc(wanted) + " " + std::to_string(o.width) + "x" +
                    std::to_string(o.height) + "@" + std::to_string(o.fps) + " -> " + fourcc(outSub);

        stop_ = false;
        thread_ = std::thread(&MfBackend::loop, this);
        return true;
    }

    void stop() override
    {
        stop_ = true;
        if (thread_.joinable()) thread_.join();
        reader_.Reset();
        if (source_) {
            source_->Shutdown();
            source_.Reset();
        }
    }

    std::string describe() const override { return describe_; }

private:
    void loop()
    {
        CoInitializeEx(nullptr, COINIT_MULTITHREADED);
        SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_HIGHEST);
        while (!stop_) {
            DWORD stream = 0, flags = 0;
            LONGLONG ts = 0;
            ComPtr<IMFSample> sample;
            const HRESULT hr = reader_->ReadSample(DWORD(MF_SOURCE_READER_FIRST_VIDEO_STREAM), 0, &stream, &flags, &ts, &sample);
            const int64_t arrival = nowHns();
            if (FAILED(hr)) {
                std::fprintf(stderr, "warning: ReadSample failed 0x%08lX\n", static_cast<unsigned long>(hr));
                break;
            }
            if (flags & MF_SOURCE_READERF_ENDOFSTREAM) break;
            if (!sample) continue;

            CapturedFrame f;
            f.arrivalHns = arrival;
            f.sampleTimeHns = ts;
            UINT64 dev = 0;
            if (SUCCEEDED(sample->GetUINT64(kDeviceReferenceSystemTime, &dev))) f.deviceHns = int64_t(dev);

            if (!options_.decodeStamps && !options_.deliverPixels) {
                sink_(f);
                continue;
            }
            ComPtr<IMFMediaBuffer> buffer;
            if (FAILED(sample->GetBufferByIndex(0, &buffer))) {
                sink_(f);
                continue;
            }
            // With deliverPixels the sink runs while the buffer is locked, so it can read the
            // pixels in place without an extra copy.
            auto handle = [&](const LumaView& view) {
                if (options_.decodeStamps) {
                    decodeStamps(view, f);
                    if (!f.top && f.bottom && !snapshotDone_ && !options_.snapshotPath.empty()) {
                        snapshotDone_ = writePgm(view, options_.snapshotPath);
                    }
                }
                if (options_.deliverPixels) {
                    f.pixels = view.data;
                    f.pitch = view.pitch;
                    f.width = view.width;
                    f.height = view.height;
                    f.layout = int(view.layout);
                    sink_(f);
                }
            };
            ComPtr<IMF2DBuffer> buffer2d;
            BYTE* p = nullptr;
            LONG pitch = 0;
            if (SUCCEEDED(buffer.As(&buffer2d)) && SUCCEEDED(buffer2d->Lock2D(&p, &pitch))) {
                handle({p, int(pitch), options_.width, options_.height, layout_});
                buffer2d->Unlock2D();
            } else {
                DWORD maxLen = 0, len = 0;
                if (SUCCEEDED(buffer->Lock(&p, &maxLen, &len))) {
                    const int pitchBytes = defaultStride_;
                    const uint8_t* origin = pitchBytes < 0 ? p + int64_t(-pitchBytes) * (options_.height - 1) : p;
                    handle({origin, pitchBytes, options_.width, options_.height, layout_});
                    buffer->Unlock();
                }
            }
            if (!options_.deliverPixels) sink_(f);
        }
        CoUninitialize();
    }

    MfRuntime rt_;
    CaptureOptions options_;
    FrameSink sink_;
    ComPtr<IMFMediaSource> source_;
    ComPtr<IMFSourceReader> reader_;
    std::wstring deviceName_;
    std::string describe_;
    PixelLayout layout_ = PixelLayout::Yuy2;
    int defaultStride_ = 0;
    bool snapshotDone_ = false;
    std::thread thread_;
    std::atomic<bool> stop_{false};
};

} // namespace

std::unique_ptr<CaptureBackend> makeMediaFoundationBackend() { return std::make_unique<MfBackend>(); }

void listCaptureDevices()
{
    MfRuntime rt;
    if (!rt.ok) {
        std::printf("  Media Foundation is not available\n");
        return;
    }
    auto devices = enumerateDevices();
    if (devices.empty()) std::printf("  (no capture devices)\n");
    for (auto& d : devices) {
        std::printf("  \"%s\"\n", narrowUtf8(friendlyName(d.Get())).c_str());
        ComPtr<IMFMediaSource> source;
        if (FAILED(d->ActivateObject(IID_PPV_ARGS(&source)))) {
            std::printf("    (could not open; in use?)\n");
            continue;
        }
        ComPtr<IMFSourceReader> reader;
        if (SUCCEEDED(MFCreateSourceReaderFromMediaSource(source.Get(), nullptr, &reader))) {
            // One line per format and size, listing its frame rates in descending order.
            std::vector<std::pair<std::string, std::vector<double>>> rows;
            for (DWORD i = 0;; ++i) {
                ComPtr<IMFMediaType> t;
                if (FAILED(reader->GetNativeMediaType(DWORD(MF_SOURCE_READER_FIRST_VIDEO_STREAM), i, &t))) break;
                GUID sub{};
                UINT32 w = 0, h = 0, num = 0, den = 1;
                t->GetGUID(MF_MT_SUBTYPE, &sub);
                MFGetAttributeSize(t.Get(), MF_MT_FRAME_SIZE, &w, &h);
                MFGetAttributeRatio(t.Get(), MF_MT_FRAME_RATE, &num, &den);
                char key[64];
                std::snprintf(key, sizeof(key), "%-6s %4ux%-4u", fourcc(sub).c_str(), w, h);
                auto it = std::find_if(rows.begin(), rows.end(), [&](const auto& r) { return r.first == key; });
                if (it == rows.end()) it = rows.insert(rows.end(), {key, {}});
                const double fps = den ? double(num) / den : 0.0;
                if (std::find(it->second.begin(), it->second.end(), fps) == it->second.end()) it->second.push_back(fps);
            }
            for (auto& [key, rates] : rows) {
                std::sort(rates.rbegin(), rates.rend());
                std::string line = "    " + key + " @";
                for (double r : rates) {
                    char b[16];
                    std::snprintf(b, sizeof(b), " %g", r);
                    line += b;
                }
                std::printf("%s fps\n", line.c_str());
            }
        }
        reader.Reset();
        source->Shutdown();
    }
}

} // namespace lowlat
