// lowlat-view: show the capture card on screen with as little delay as possible.
// Media Foundation YUY2 capture -> D3D11 dynamic texture -> YUY2 to RGB pixel shader ->
// flip-model swap chain, presented on the capture thread as soon as each frame arrives.
#include "capture.h"
#include "clock.h"
#include "renderer.h"
#include "stamp.h"

#include <windows.h>
#include <objbase.h>

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <mutex>
#include <string>
#include <vector>

using namespace lowlat;

namespace {

constexpr char kVersion[] = "0.1.0";

void usage()
{
    std::printf(
        "lowlat-view %s - low-latency viewer for a UVC capture card\n\n"
        "  lowlat-view outputs\n"
        "      Display outputs (index for --output).\n\n"
        "  lowlat-view [options]\n"
        "      Shows the card full screen (borderless, flip model) on the primary display. Esc closes it.\n\n"
        "Options:\n"
        "  --device TEXT        capture device name contains TEXT   (default \"USB3 Video\")\n"
        "  --format yuy2|mjpeg  capture format (mjpeg is decoded to YUY2 by Media Foundation) (default yuy2)\n"
        "  --size WxH           capture size                         (default 1920x1080)\n"
        "  --fps N              capture frame rate                   (default 60)\n"
        "  --output N           display output                       (default: primary)\n"
        "  --present MODE       tearing: Present(0, ALLOW_TEARING), shown at once, or with VRR as the\n"
        "                       display allows; vsync: Present(1, 0)  (default tearing)\n"
        "  --range limited|full YUV range of the card's output       (default limited)\n"
        "  --matrix 709|601     YUV matrix                           (default 709)\n"
        "  --no-clock           do not draw the native ms clock (phone test)\n"
        "  --window-scale F     window F of the output, centered (DWM-composed, for comparison)\n"
        "  --seconds S          close after S seconds                (default: until Esc)\n"
        "  --csv FILE           per-frame timings (QPC, 100 ns)\n",
        kVersion);
}

struct Args {
    bool listOutputs = false;
    CaptureOptions cap;
    RenderOptions render;
    double seconds = 0;
    std::string csv;
};

bool parseSize(const std::string& s, int& w, int& h) { return std::sscanf(s.c_str(), "%dx%d", &w, &h) == 2 && w > 0 && h > 0; }

std::wstring widen(const std::string& s)
{
    if (s.empty()) return {};
    const int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), int(s.size()), nullptr, 0);
    std::wstring w(size_t(n), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.c_str(), int(s.size()), w.data(), n);
    return w;
}

bool parseArgs(int argc, char** argv, Args& a)
{
    for (int i = 1; i < argc; ++i) {
        const std::string k = argv[i];
        auto next = [&]() -> std::string {
            if (i + 1 >= argc) {
                std::fprintf(stderr, "missing value for %s\n", k.c_str());
                std::exit(2);
            }
            return argv[++i];
        };
        if (k == "outputs" || k == "list") a.listOutputs = true;
        else if (k == "--device") a.cap.device = widen(next());
        else if (k == "--format") a.cap.format = next();
        else if (k == "--size") {
            if (!parseSize(next(), a.cap.width, a.cap.height)) return false;
        }
        else if (k == "--fps") a.cap.fps = std::atoi(next().c_str());
        else if (k == "--output") a.render.output = std::atoi(next().c_str());
        else if (k == "--present") {
            const std::string v = next();
            if (v == "tearing") a.render.present = PresentMode::Tearing;
            else if (v == "vsync") a.render.present = PresentMode::Vsync;
            else return false;
        }
        else if (k == "--range") {
            const std::string v = next();
            if (v != "limited" && v != "full") return false;
            a.render.limitedRange = v == "limited";
        }
        else if (k == "--matrix") {
            const std::string v = next();
            if (v != "709" && v != "601") return false;
            a.render.bt709 = v == "709";
        }
        else if (k == "--no-clock") a.render.clock = false;
        else if (k == "--window-scale") a.render.windowScale = std::clamp(std::atof(next().c_str()), 0.1, 1.0);
        else if (k == "--seconds") a.seconds = std::atof(next().c_str());
        else if (k == "--csv") a.csv = next();
        else if (k == "-h" || k == "--help") {
            usage();
            std::exit(0);
        }
        else {
            std::fprintf(stderr, "unknown argument %s\n", k.c_str());
            return false;
        }
    }
    if (a.cap.format != "yuy2" && a.cap.format != "mjpeg" && a.cap.format != "mjpg") {
        std::fprintf(stderr, "the viewer shows YUY2 only (--format yuy2 or mjpeg)\n");
        return false;
    }
    return true;
}

double percentile(std::vector<double> v, double p)
{
    if (v.empty()) return 0;
    std::sort(v.begin(), v.end());
    const size_t i = std::min(v.size() - 1, size_t(p / 100.0 * double(v.size() - 1) + 0.5));
    return v[i];
}

struct Row {
    int64_t arrival, device, sample, upload, present, clock;
    int64_t capturedMs;  // generator clock read from the captured picture, -1 = unreadable
    double delayMs;      // native clock - captured clock: source display -> this screen row
};

// Native minus captured clock, both in ms modulo 10^7 (the 7 digits drawn).
double clockDelayMs(int64_t nativeHns, int64_t capturedMs)
{
    constexpr double kWrap = 10'000'000.0;
    double d = std::fmod(double(nativeHns) / 10'000.0, kWrap) - double(capturedMs);
    if (d < -kWrap / 2) d += kWrap;
    if (d > kWrap / 2) d -= kWrap;
    return d;
}

struct Stats {
    std::mutex mutex;
    std::vector<Row> window;  // since the last report
    std::vector<Row> all;
    uint64_t presentErrors = 0;
    uint64_t drops = 0;  // gaps in the sample time longer than 1.5 frames
    int64_t lastSample = 0;
};

void report(const char* title, const std::vector<Row>& rows, double seconds, int64_t framePeriod, uint64_t drops)
{
    if (rows.empty()) {
        std::printf("%s: no frames\n", title);
        return;
    }
    std::vector<double> total, upload, drv, delay;
    for (const auto& r : rows) {
        if (r.capturedMs >= 0) delay.push_back(r.delayMs);
        total.push_back(hnsToMs(r.present - r.arrival));
        upload.push_back(hnsToMs(r.upload - r.arrival));
        if (r.device) drv.push_back(hnsToMs(r.arrival - r.device));
    }
    std::printf("%s: %zu frames, %.2f fps, drops %llu | arrival->Present returned p50 %.2f p99 %.2f max %.2f ms"
                " (copy p50 %.2f)",
                title, rows.size(), seconds > 0 ? rows.size() / seconds : 0.0, static_cast<unsigned long long>(drops),
                percentile(total, 50), percentile(total, 99), percentile(total, 100), percentile(upload, 50));
    if (!drv.empty()) std::printf(" | driver->app p50 %.2f ms", percentile(drv, 50));
    (void)framePeriod;
    std::printf("\n");
    if (!delay.empty()) {
        double sum = 0;
        for (double d : delay) sum += d;
        std::printf("    source display -> screen row (captured clock read in %zu/%zu frames): mean %.2f p50 %.2f"
                    " p5 %.2f p95 %.2f max %.2f ms\n",
                    delay.size(), rows.size(), sum / double(delay.size()), percentile(delay, 50), percentile(delay, 5),
                    percentile(delay, 95), percentile(delay, 100));
    }
}

} // namespace

int main(int argc, char** argv)
{
    SetConsoleOutputCP(CP_UTF8);
    Args a;
    if (!parseArgs(argc, argv, a)) {
        usage();
        return 2;
    }
    if (a.listOutputs) {
        for (const auto& o : enumerateViewOutputs()) {
            std::wprintf(L"  %d: %s %s  %ldx%ld at (%ld,%ld) %d Hz%s\n", o.index, o.device.c_str(), o.adapter.c_str(),
                         o.desktop.right - o.desktop.left, o.desktop.bottom - o.desktop.top, o.desktop.left,
                         o.desktop.top, o.hz, o.primary ? L"  [primary]" : L"");
        }
        return 0;
    }

    CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);

    a.render.sourceWidth = a.cap.width;
    a.render.sourceHeight = a.cap.height;
    Renderer renderer;
    std::string err;
    if (!renderer.create(a.render, err)) {
        std::fprintf(stderr, "error: %s\n", err.c_str());
        return 1;
    }
    std::printf("view: %s\n", renderer.describe().c_str());

    a.cap.decodeStamps = false;
    a.cap.deliverPixels = true;
    Stats stats;
    const int64_t framePeriod = 10'000'000 / std::max(1, a.cap.fps);
    std::atomic<bool> badLayout{false};
    const DWORD mainThread = GetCurrentThreadId();

    auto backend = makeMediaFoundationBackend();
    const bool started = backend->start(
        a.cap,
        [&](const CapturedFrame& f) {
            if (f.layout != int(PixelLayout::Yuy2)) {
                if (!badLayout.exchange(true)) PostThreadMessageW(mainThread, WM_QUIT, 3, 0);
                return;
            }
            const PresentTiming t = renderer.presentYuy2(f.pixels, f.pitch);
            // Read the generator's clock after Present, so it adds nothing to the path.
            int64_t captured = -1;
            double delay = 0;
            if (t.clockHns) {
                const LumaView view{f.pixels, f.pitch, f.width, f.height, PixelLayout::Yuy2};
                const auto box = stamp::clockBox(f.width, f.height);
                if (const auto v = stamp::readDigits(view, stamp::kClockDigits, box.left, box.top, box.digitWidth)) {
                    captured = int64_t(*v);
                    delay = clockDelayMs(t.clockHns, captured);
                }
            }
            std::lock_guard lock(stats.mutex);
            if (!t.ok) {
                ++stats.presentErrors;
                return;
            }
            if (stats.lastSample && f.sampleTimeHns - stats.lastSample > framePeriod * 3 / 2) {
                stats.drops += uint64_t((f.sampleTimeHns - stats.lastSample + framePeriod / 2) / framePeriod - 1);
            }
            stats.lastSample = f.sampleTimeHns;
            const Row r{f.arrivalHns, f.deviceHns, f.sampleTimeHns, t.uploadDoneHns, t.presentDoneHns, t.clockHns, captured, delay};
            stats.window.push_back(r);
            stats.all.push_back(r);
        },
        err);
    if (!started) {
        std::fprintf(stderr, "error: %s\n", err.c_str());
        return 1;
    }
    std::printf("capture: %s\n", backend->describe().c_str());
    std::printf("Esc closes the viewer.\n");

    const int64_t t0 = nowHns();
    int64_t lastReport = t0;
    uint64_t lastDrops = 0;
    SetTimer(nullptr, 1, 250, nullptr);
    MSG msg;
    int exitCode = 0;
    while (GetMessageW(&msg, nullptr, 0, 0) > 0) {
        if (msg.message == WM_TIMER) {
            const int64_t now = nowHns();
            if (now - lastReport >= 50'000'000) {
                std::vector<Row> rows;
                uint64_t drops;
                {
                    std::lock_guard lock(stats.mutex);
                    rows.swap(stats.window);
                    drops = stats.drops - lastDrops;
                    lastDrops = stats.drops;
                }
                report("5 s", rows, hnsToMs(now - lastReport) / 1000.0, framePeriod, drops);
                lastReport = now;
            }
            if (a.seconds > 0 && now - t0 >= int64_t(a.seconds * 10'000'000)) break;
            continue;
        }
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    if (msg.message == WM_QUIT && msg.wParam == 3) exitCode = 1;
    const int64_t t1 = nowHns();

    backend->stop();
    renderer.destroy();

    if (badLayout) std::fprintf(stderr, "error: the card did not deliver YUY2\n");
    {
        std::lock_guard lock(stats.mutex);
        report("total", stats.all, hnsToMs(t1 - t0) / 1000.0, framePeriod, stats.drops);
        if (stats.presentErrors) std::printf("Present errors: %llu\n", static_cast<unsigned long long>(stats.presentErrors));
        if (!a.csv.empty()) {
            FILE* f = nullptr;
            if (fopen_s(&f, a.csv.c_str(), "w") == 0 && f) {
                std::fprintf(f, "arrival_hns,device_hns,sample_hns,upload_done_hns,present_done_hns,clock_hns,captured_ms,delay_ms\n");
                for (const auto& r : stats.all)
                    std::fprintf(f, "%lld,%lld,%lld,%lld,%lld,%lld,%lld,%.3f\n", r.arrival, r.device, r.sample,
                                 r.upload, r.present, r.clock, r.capturedMs, r.delayMs);
                std::fclose(f);
                std::printf("per-frame timings: %s\n", a.csv.c_str());
            } else {
                std::fprintf(stderr, "could not write %s\n", a.csv.c_str());
            }
        }
    }
    CoUninitialize();
    return exitCode;
}
