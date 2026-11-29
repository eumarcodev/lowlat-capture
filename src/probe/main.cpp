// lowlat-probe: measure capture-card latency with a loopback through the card.
#include "capture.h"
#include "clock.h"
#include "generator.h"
#include "report.h"

#include <windows.h>
#include <objbase.h>

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

#include "stamp.h"

using namespace lowlat;

namespace {

constexpr char kVersion[] = "0.4.0";

void usage()
{
    std::printf(
        "lowlat-probe %s - capture latency measurement\n\n"
        "  lowlat-probe list\n"
        "      Display outputs (index for --output) and capture devices with their formats.\n\n"
        "  lowlat-probe run --output N [options]\n"
        "      Loopback test: draws numbered frames on display output N, which must be cabled to the\n"
        "      capture card's HDMI input, captures them and reports display -> app latency.\n\n"
        "  lowlat-probe capture [options]\n"
        "      Capture only (any source, e.g. the PS5): frame rate, frame intervals, driver -> app delay.\n\n"
        "  lowlat-probe gen --output N [--seconds S] [--content-fps N] [--motion PX]\n"
        "                  [--hitch-every S [--hitch-pair-ms MS]]\n"
        "      Generator only (does not open the card): numbered frames and a ms clock on output N,\n"
        "      so another app can show the card during the phone test. Esc closes it.\n\n"
        "  lowlat-probe counter [--output N] [--seconds S]\n"
        "      Millisecond counter in the top-left quarter of a display, for the phone (slow-motion)\n"
        "      test. Esc closes it.\n\n"
        "Options:\n"
        "  --device TEXT       capture device name contains TEXT     (default \"USB3 Video\")\n"
        "  --backend mf|dshow  Media Foundation or DirectShow         (default mf)\n"
        "  --format F          yuy2 | mjpeg | nv12                    (default yuy2)\n"
        "  --size WxH          capture size                           (default 1920x1080)\n"
        "  --fps N             capture frame rate                     (default 60)\n"
        "  --gen-size WxH      generator mode on the output           (default 1920x1080)\n"
        "  --gen-hz N          generator refresh rate                 (default 60)\n"
        "  --content-fps N     gen: new content N times a second, each frame held for gen-hz/N\n"
        "                      refreshes, as a game at 30 fps in a 60 Hz signal (default gen-hz)\n"
        "  --motion PX         gen: a scene panning PX pixels a second with an object moving over it,\n"
        "                      under the stamps and clock, for frame generation quality tests\n"
        "                      (default: the plain grey picture)\n"
        "  --hitch-every S     gen: every S seconds the game misses a refresh: one picture is shown a\n"
        "                      refresh longer and the next a refresh shorter (3-1 at 30 fps in 60 Hz)\n"
        "  --hitch-pair-ms MS  gen: a second hitch MS ms after each one, as two hitches in a second\n"
        "  --windowed          borderless window instead of exclusive fullscreen\n"
        "  --force             allow exclusive fullscreen on the primary display\n"
        "  --bottom            counter: small window (30%%) in the bottom-left corner instead of the top-left quarter\n"
        "  --seconds S         measured duration                      (default 180)\n"
        "  --warmup S          seconds discarded at the start         (default 2)\n"
        "  --label TEXT        added to the result file names\n"
        "  --out DIR           result folder                          (default results)\n"
        "  --snapshot FILE     save the first frame with an unreadable top stamp (PGM, mf only)\n"
        "  --live FILE         run: every 0.5 s append \"qpc_hns median_ms frames\" of the frames captured\n"
        "                      in that interval, for external control loops\n",
        kVersion);
}

struct Args {
    std::string command;
    int output = -1;
    CaptureOptions cap;
    std::string backend = "mf";
    int genW = 1920, genH = 1080;
    double genHz = 60.0;
    double contentFps = 0;  // 0 = every refresh is new content
    double motion = 0;      // gen: pan speed in px/s; 0 = plain grey picture
    double hitchEvery = 0;  // gen: seconds between hitch bursts; 0 = none
    double hitchPairMs = 0; // gen: a burst's second hitch this many ms after its first; 0 = one
    bool windowed = false;
    bool force = false;
    bool bottom = false;
    double seconds = 180;
    double warmup = 2;
    std::string label;
    std::string out = "results";
    std::string live;
};

std::wstring widen(const std::string& s)
{
    if (s.empty()) return {};
    const int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), int(s.size()), nullptr, 0);
    std::wstring w(size_t(n), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.c_str(), int(s.size()), w.data(), n);
    return w;
}

bool parseSize(const std::string& s, int& w, int& h) { return std::sscanf(s.c_str(), "%dx%d", &w, &h) == 2 && w > 0 && h > 0; }

bool parseArgs(int argc, char** argv, Args& a)
{
    if (argc < 2) return false;
    a.command = argv[1];
    for (int i = 2; i < argc; ++i) {
        const std::string k = argv[i];
        auto next = [&]() -> std::string {
            if (i + 1 >= argc) {
                std::fprintf(stderr, "error: %s needs a value\n", k.c_str());
                std::exit(2);
            }
            return argv[++i];
        };
        if (k == "--output") a.output = std::stoi(next());
        else if (k == "--device") a.cap.device = widen(next());
        else if (k == "--backend") a.backend = next();
        else if (k == "--format") a.cap.format = next();
        else if (k == "--size") {
            if (!parseSize(next(), a.cap.width, a.cap.height)) return false;
        } else if (k == "--fps") a.cap.fps = std::stoi(next());
        else if (k == "--gen-size") {
            if (!parseSize(next(), a.genW, a.genH)) return false;
        } else if (k == "--gen-hz") a.genHz = std::stod(next());
        else if (k == "--content-fps") a.contentFps = std::stod(next());
        else if (k == "--motion") a.motion = std::stod(next());
        else if (k == "--hitch-every") a.hitchEvery = std::stod(next());
        else if (k == "--hitch-pair-ms") a.hitchPairMs = std::stod(next());
        else if (k == "--windowed") a.windowed = true;
        else if (k == "--force") a.force = true;
        else if (k == "--bottom") a.bottom = true;
        else if (k == "--seconds") a.seconds = std::stod(next());
        else if (k == "--warmup") a.warmup = std::stod(next());
        else if (k == "--label") a.label = next();
        else if (k == "--out") a.out = next();
        else if (k == "--snapshot") a.cap.snapshotPath = next();
        else if (k == "--live") a.live = next();
        else if (k == "-h" || k == "--help") return false;
        else {
            std::fprintf(stderr, "error: unknown option %s\n", k.c_str());
            return false;
        }
    }
    return true;
}

std::string regString(HKEY root, const wchar_t* path, const wchar_t* name)
{
    wchar_t buf[256];
    DWORD size = sizeof(buf);
    if (RegGetValueW(root, path, name, RRF_RT_REG_SZ, nullptr, buf, &size) == ERROR_SUCCESS) return narrowUtf8(buf);
    return {};
}

std::string osBuild()
{
    const wchar_t* path = L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion";
    std::string build = regString(HKEY_LOCAL_MACHINE, path, L"CurrentBuild");
    DWORD ubr = 0, size = sizeof(ubr);
    if (RegGetValueW(HKEY_LOCAL_MACHINE, path, L"UBR", RRF_RT_REG_DWORD, nullptr, &ubr, &size) == ERROR_SUCCESS) {
        build += "." + std::to_string(ubr);
    }
    return build.empty() ? "unknown" : build;
}

std::string frameServerMode()
{
    DWORD v = 0, size = sizeof(v);
    const LSTATUS s = RegGetValueW(HKEY_LOCAL_MACHINE, L"SOFTWARE\\Microsoft\\Windows Media Foundation\\Platform",
                                   L"EnableFrameServerMode", RRF_RT_REG_DWORD, nullptr, &v, &size);
    if (s != ERROR_SUCCESS) return "default (not set)";
    return std::to_string(v);
}

std::string localIsoTime()
{
    const std::time_t t = std::time(nullptr);
    std::tm tm{};
    localtime_s(&tm, &t);
    char buf[32];
    std::strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%S", &tm);
    return buf;
}

std::unique_ptr<CaptureBackend> makeBackend(const std::string& name)
{
    if (name == "mf") return makeMediaFoundationBackend();
    if (name == "dshow") return makeDirectShowBackend();
    return nullptr;
}

int cmdList()
{
    std::printf("Display outputs:\n");
    for (const auto& o : enumerateOutputs()) {
        const bool primary = o.desktop.left == 0 && o.desktop.top == 0;
        std::printf("  [%d] %s  %dx%d@%d  at (%ld,%ld)%s  - %s\n", o.index, narrowUtf8(o.device).c_str(), o.currentWidth,
                    o.currentHeight, o.currentHz, o.desktop.left, o.desktop.top, primary ? "  PRIMARY" : "",
                    narrowUtf8(o.adapter).c_str());
    }
    std::printf("\nCapture devices (Media Foundation):\n");
    listCaptureDevices();
    std::printf("\nWindows %s, frame server mode: %s\n", osBuild().c_str(), frameServerMode().c_str());
    return 0;
}

bool isPrimary(int index)
{
    for (const auto& o : enumerateOutputs()) {
        if (o.index == index) return o.desktop.left == 0 && o.desktop.top == 0;
    }
    return false;
}

void waitSeconds(double seconds, const Generator* gen)
{
    const int64_t end = nowHns() + int64_t(seconds * 1e7);
    while (nowHns() < end) {
        if (gen && gen->quitRequested()) break;
        Sleep(50);
    }
}

// Waits until `end` like waitSeconds, and every 0.5 s appends the median display -> app latency of
// the frames captured in that interval to a.live (one line: "qpc_hns median_ms frames").
void liveLoop(const Args& a, const Generator& gen, std::mutex& m, const std::vector<CapturedFrame>& frames,
              int64_t end)
{
    FILE* f = std::fopen(a.live.c_str(), "w");
    if (!f) {
        std::fprintf(stderr, "warning: cannot open --live file %s\n", a.live.c_str());
        waitSeconds(hnsToMs(end - nowHns()) / 1000.0, &gen);
        return;
    }
    size_t next = 0;
    while (nowHns() < end && !gen.quitRequested()) {
        Sleep(500);
        std::vector<CapturedFrame> fresh;
        {
            std::lock_guard lock(m);
            fresh.assign(frames.begin() + std::ptrdiff_t(next), frames.end());
            next = frames.size();
        }
        const auto recs = gen.records();
        std::unordered_map<uint32_t, int64_t> shown;
        const size_t from = recs.size() > 600 ? recs.size() - 600 : 0;
        for (size_t i = from; i < recs.size(); ++i) {
            if (recs[i].displayHns) shown[recs[i].frame & stamp::kValueMask] = recs[i].displayHns;
        }
        std::vector<double> lat;
        for (const auto& c : fresh) {
            if (!c.top) continue;
            if (auto it = shown.find(*c.top); it != shown.end()) {
                const double ms = hnsToMs(c.arrivalHns - it->second);
                if (ms > 0.0 && ms < 1000.0) lat.push_back(ms);
            }
        }
        double med = NAN;
        if (!lat.empty()) {
            std::nth_element(lat.begin(), lat.begin() + std::ptrdiff_t(lat.size() / 2), lat.end());
            med = lat[lat.size() / 2];
        }
        std::fprintf(f, "%lld %.3f %zu\n", static_cast<long long>(nowHns()), med, lat.size());
        std::fflush(f);
    }
    std::fclose(f);
}

int cmdRun(const Args& a, bool withGenerator)
{
    if (withGenerator && a.output < 0) {
        std::fprintf(stderr, "error: run needs --output N (see `lowlat-probe list`)\n");
        return 2;
    }
    if (withGenerator && !a.windowed && !a.force && isPrimary(a.output)) {
        std::fprintf(stderr,
                     "error: output %d is the primary display; exclusive fullscreen would switch its mode. Use the "
                     "output cabled to the capture card, or add --windowed / --force.\n",
                     a.output);
        return 2;
    }
    auto backend = makeBackend(a.backend);
    if (!backend) {
        std::fprintf(stderr, "error: unknown backend %s\n", a.backend.c_str());
        return 2;
    }

    std::mutex m;
    std::vector<CapturedFrame> frames;
    frames.reserve(size_t((a.seconds + a.warmup + 5) * a.cap.fps * 1.2));

    Generator gen;
    RunMeta meta;
    meta.kind = withGenerator ? "run" : "capture";
    meta.label = a.label.empty() ? a.backend + "-" + a.cap.format : a.label;
    meta.osBuild = osBuild();
    meta.frameServer = frameServerMode();
    meta.startedAt = localIsoTime();
    meta.seconds = a.seconds;
    meta.warmupSeconds = a.warmup;

    if (withGenerator) {
        GenOptions g;
        g.output = a.output;
        g.width = a.genW;
        g.height = a.genH;
        g.refreshHz = a.genHz;
        g.exclusive = !a.windowed;
        std::string err;
        if (!gen.start(g, err)) {
            std::fprintf(stderr, "error: generator: %s\n", err.c_str());
            return 1;
        }
        std::printf("generator: %s\n", gen.modeText().c_str());
        Sleep(500);  // let the card lock onto the new signal
    }

    CaptureOptions co = a.cap;
    co.decodeStamps = withGenerator;
    std::string err;
    const bool ok = backend->start(
        co,
        [&](const CapturedFrame& f) {
            std::lock_guard lock(m);
            frames.push_back(f);
        },
        err);
    if (!ok) {
        gen.stop();
        std::fprintf(stderr, "error: capture: %s\n", err.c_str());
        return 1;
    }
    std::printf("capture  : %s\n", backend->describe().c_str());
    std::printf("measuring %.0f s (+%.0f s warm-up)...\n", a.seconds, a.warmup);

    const int64_t warmupEnd = nowHns() + int64_t(a.warmup * 1e7);
    if (withGenerator && !a.live.empty()) {
        liveLoop(a, gen, m, frames, nowHns() + int64_t((a.warmup + a.seconds) * 1e7));
    } else {
        waitSeconds(a.warmup + a.seconds, withGenerator ? &gen : nullptr);
    }

    backend->stop();
    gen.stop();
    meta.capture = backend->describe();

    std::vector<CapturedFrame> copy;
    {
        std::lock_guard lock(m);
        copy = frames;
    }
    if (withGenerator) {
        meta.generator = gen.modeText();
        meta.genMethod = gen.method();
        return reportRun(meta, gen.records(), copy, warmupEnd, a.out);
    }
    return reportCaptureOnly(meta, copy, warmupEnd, a.out);
}

int cmdCounter(const Args& a, bool generatorOnly)
{
    GenOptions g;
    g.output = a.output < 0 ? 0 : a.output;
    if (generatorOnly) {
        if (a.output < 0) {
            std::fprintf(stderr, "error: gen needs --output N (see `lowlat-probe list`)\n");
            return 2;
        }
        if (!a.windowed && !a.force && isPrimary(a.output)) {
            std::fprintf(stderr, "error: output %d is the primary display; add --windowed or --force\n", a.output);
            return 2;
        }
        g.width = a.genW;
        g.height = a.genH;
        g.refreshHz = a.genHz;
        g.exclusive = !a.windowed;
        if (a.contentFps > 0) {
            const double ratio = a.genHz / a.contentFps;
            const int hold = int(ratio + 0.5);
            if (hold < 1 || std::abs(ratio - hold) > 0.01) {
                std::fprintf(stderr, "error: --content-fps must divide --gen-hz (e.g. 30 at 60 Hz)\n");
                return 2;
            }
            g.holdRefreshes = hold;
        }
        if (a.motion < 0) {
            std::fprintf(stderr, "error: --motion needs a speed of 0 or more pixels a second\n");
            return 2;
        }
        g.motionPixelsPerSecond = a.motion;
        if (a.hitchEvery < 0 || a.hitchPairMs < 0 || (a.hitchPairMs > 0 && a.hitchPairMs >= a.hitchEvery * 1000)) {
            std::fprintf(stderr, "error: --hitch-every needs seconds above 0, and --hitch-pair-ms less than that\n");
            return 2;
        }
        g.hitchEvery = int64_t(a.hitchEvery * a.genHz + 0.5);
        g.hitchPair = a.hitchEvery > 0 ? int64_t(a.hitchPairMs * a.genHz / 1000 + 0.5) : 0;
    } else {
        g.exclusive = false;
        g.stamps = false;
        // Top-left quarter by default; with --bottom a smaller window (30 %) in the bottom-left corner,
        // so it stays clear of a fullscreen app whose picture fills the screen.
        g.windowScale = a.bottom ? 0.3 : 0.5;
        g.windowBottom = a.bottom;
    }
    Generator gen;
    std::string err;
    if (!gen.start(g, err)) {
        std::fprintf(stderr, "error: %s\n", err.c_str());
        return 1;
    }
    std::printf("%s on output %d (%s). Esc closes it.\n", generatorOnly ? "generator" : "counter", g.output,
                gen.modeText().c_str());
    waitSeconds(a.seconds > 0 ? a.seconds : 1e9, &gen);
    gen.stop();
    return 0;
}

} // namespace

int main(int argc, char** argv)
{
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    SetConsoleOutputCP(CP_UTF8);
    CoInitializeEx(nullptr, COINIT_MULTITHREADED);

    Args a;
    if (!parseArgs(argc, argv, a)) {
        usage();
        return 2;
    }
    int rc = 2;
    if (a.command == "list") rc = cmdList();
    else if (a.command == "run") rc = cmdRun(a, true);
    else if (a.command == "capture") rc = cmdRun(a, false);
    else if (a.command == "counter" || a.command == "gen") {
        if (a.seconds == 180) a.seconds = 0;  // default: until Esc
        rc = cmdCounter(a, a.command == "gen");
    } else usage();

    CoUninitialize();
    return rc;
}
