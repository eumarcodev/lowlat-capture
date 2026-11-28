#include "report.h"

#include "clock.h"
#include "stamp.h"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <unordered_map>

namespace lowlat {
namespace {

std::string jsonEscape(const std::string& s)
{
    std::string o;
    for (char c : s) {
        if (c == '"' || c == '\\') {
            o += '\\';
            o += c;
        } else if (static_cast<unsigned char>(c) < 0x20) {
            char buf[8];
            std::snprintf(buf, sizeof(buf), "\\u%04x", c);
            o += buf;
        } else {
            o += c;
        }
    }
    return o;
}

std::string statsJson(const Stats& s)
{
    char buf[320];
    std::snprintf(buf, sizeof(buf),
                  "{\"count\": %zu, \"min\": %.3f, \"p5\": %.3f, \"p50\": %.3f, \"p95\": %.3f, \"p99\": %.3f, "
                  "\"max\": %.3f, \"mean\": %.3f, \"stdev\": %.3f}",
                  s.count, s.min, s.p5, s.p50, s.p95, s.p99, s.max, s.mean, s.stdev);
    return buf;
}

void printStats(const char* name, const Stats& s)
{
    if (s.count == 0) {
        std::printf("  %-26s n/a\n", name);
        return;
    }
    std::printf("  %-24s mean %6.2f  p5 %6.2f  p50 %6.2f  p95 %6.2f  p99 %6.2f  min %6.2f  max %6.2f ms (n=%zu)\n",
                name, s.mean, s.p5, s.p50, s.p95, s.p99, s.min, s.max, s.count);
}

std::string metaJson(const RunMeta& m)
{
    return "  \"kind\": \"" + jsonEscape(m.kind) + "\",\n  \"label\": \"" + jsonEscape(m.label) +
           "\",\n  \"capture\": \"" + jsonEscape(m.capture) + "\",\n  \"generator\": \"" + jsonEscape(m.generator) +
           "\",\n  \"generator_timing\": \"" + jsonEscape(m.genMethod) + "\",\n  \"os_build\": \"" + jsonEscape(m.osBuild) +
           "\",\n  \"frame_server_mode\": \"" + jsonEscape(m.frameServer) + "\",\n  \"started_at\": \"" +
           jsonEscape(m.startedAt) + "\",\n  \"seconds\": " + std::to_string(m.seconds) +
           ",\n  \"warmup_seconds\": " + std::to_string(m.warmupSeconds) + ",\n";
}

std::filesystem::path baseName(const RunMeta& m, const std::filesystem::path& outDir)
{
    std::string stamp = m.startedAt;
    std::replace(stamp.begin(), stamp.end(), ':', '-');
    std::replace(stamp.begin(), stamp.end(), 'T', '_');
    std::string name = stamp + "-" + m.kind;
    if (!m.label.empty()) name += "-" + m.label;
    return outDir / name;
}

} // namespace

Stats computeStats(std::vector<double> v)
{
    Stats s;
    s.count = v.size();
    if (v.empty()) return s;
    std::sort(v.begin(), v.end());
    auto pct = [&](double p) {
        const size_t rank = size_t(std::ceil(p / 100.0 * double(v.size())));
        return v[std::min(v.size() - 1, rank == 0 ? 0 : rank - 1)];
    };
    s.min = v.front();
    s.max = v.back();
    s.p5 = pct(5);
    s.p50 = pct(50);
    s.p95 = pct(95);
    s.p99 = pct(99);
    double sum = 0;
    for (double x : v) sum += x;
    s.mean = sum / double(v.size());
    double var = 0;
    for (double x : v) var += (x - s.mean) * (x - s.mean);
    s.stdev = v.size() > 1 ? std::sqrt(var / double(v.size() - 1)) : 0.0;
    return s;
}

int reportRun(const RunMeta& meta, const std::vector<DisplayRecord>& display, const std::vector<CapturedFrame>& frames,
              int64_t warmupEndHns, const std::filesystem::path& outDir)
{
    // Stamps carry the low 24 bits of the frame number.
    std::unordered_map<uint32_t, int64_t> shown;
    shown.reserve(display.size() * 2);
    for (const auto& d : display) {
        if (d.displayHns) shown[d.frame & stamp::kValueMask] = d.displayHns;
    }
    // A latency outside this window can only come from a misread stamp.
    auto plausible = [](double ms) { return ms > 0.0 && ms < 1000.0; };

    std::filesystem::create_directories(outDir);
    const auto base = baseName(meta, outDir);
    std::ofstream csv(base.string() + ".csv");
    csv << "arrival_hns,device_hns,frame_top,frame_bottom,display_top_hns,latency_ms,device_latency_ms,bottom_latency_ms\n";

    std::vector<double> latency, deviceLatency, bottomLatency, appDelay;
    size_t total = 0, decoded = 0, matched = 0, torn = 0, repeats = 0, drops = 0, rejected = 0;
    std::optional<uint32_t> previous;  // last frame id seen (bottom stamp, else top)
    size_t unreadSince = 0;            // captures without any readable stamp since `previous`
    for (const auto& f : frames) {
        if (f.arrivalHns < warmupEndHns) continue;
        ++total;
        double lat = NAN, devLat = NAN, botLat = NAN;
        int64_t topShown = 0;

        // Repeats and skips: an unreadable capture is not a skipped frame.
        const std::optional<uint32_t> id = f.bottom ? f.bottom : f.top;
        if (!id) {
            ++unreadSince;
        } else {
            if (previous) {
                const int64_t step = int64_t(*id) - int64_t(*previous);
                if (step == 0 && unreadSince == 0) ++repeats;
                else if (step > int64_t(unreadSince) + 1) drops += size_t(step - int64_t(unreadSince) - 1);
            }
            previous = id;
            unreadSince = 0;
        }

        if (f.top) {
            ++decoded;
            if (auto it = shown.find(*f.top); it != shown.end()) {
                const double candidate = hnsToMs(f.arrivalHns - it->second);
                if (plausible(candidate)) {
                    topShown = it->second;
                    ++matched;
                    lat = candidate;
                    latency.push_back(lat);
                    if (f.deviceHns) {
                        devLat = hnsToMs(f.deviceHns - topShown);
                        deviceLatency.push_back(devLat);
                        appDelay.push_back(hnsToMs(f.arrivalHns - f.deviceHns));
                    }
                } else {
                    ++rejected;
                }
            }
        }
        if (f.top && f.bottom && *f.top != *f.bottom) ++torn;
        if (f.bottom) {
            if (auto it = shown.find(*f.bottom); it != shown.end()) {
                const double candidate = hnsToMs(f.arrivalHns - it->second);
                if (plausible(candidate)) {
                    botLat = candidate;
                    bottomLatency.push_back(botLat);
                }
            }
        }
        char line[256];
        std::snprintf(line, sizeof(line), "%lld,%lld,%s,%s,%lld,%.3f,%.3f,%.3f\n", static_cast<long long>(f.arrivalHns),
                      static_cast<long long>(f.deviceHns), f.top ? std::to_string(*f.top).c_str() : "",
                      f.bottom ? std::to_string(*f.bottom).c_str() : "", static_cast<long long>(topShown), lat, devLat, botLat);
        csv << line;
    }

    const Stats sLat = computeStats(latency);
    const Stats sDev = computeStats(deviceLatency);
    const Stats sApp = computeStats(appDelay);
    const Stats sBot = computeStats(bottomLatency);

    std::printf("\n== lowlat-probe run ==\n");
    std::printf("  capture   : %s\n  generator : %s\n  timing    : %s\n  windows   : %s, frame server mode: %s\n",
                meta.capture.c_str(), meta.generator.c_str(), meta.genMethod.c_str(), meta.osBuild.c_str(),
                meta.frameServer.c_str());
    std::printf("  frames    : %zu captured, %zu top stamps read, %zu matched, %zu rejected, %zu repeated, %zu skipped,"
                " %zu torn (top != bottom)\n",
                total, decoded, matched, rejected, repeats, drops, torn);
    if (meta.seconds > 0) {
        std::printf("  slips     : %.1f per minute (repeated + skipped). Each slip can move the latency by up to one\n"
                    "              frame: the card's output clock is not locked to its input. Compare runs by mean.\n",
                    double(repeats + drops) / (meta.seconds / 60.0));
    }
    printStats("display -> app (top)", sLat);
    printStats("display -> app (bottom)", sBot);
    printStats("display -> driver", sDev);
    printStats("driver -> app", sApp);
    std::printf("  files     : %s.csv / .json\n", base.string().c_str());

    std::ofstream json(base.string() + ".json");
    json << "{\n" << metaJson(meta) << "  \"frames\": {\"captured\": " << total << ", \"stamps_read\": " << decoded
         << ", \"matched\": " << matched << ", \"rejected\": " << rejected << ", \"repeated\": " << repeats << ", \"skipped\": " << drops
         << ", \"torn\": " << torn << "},\n"
         << "  \"display_to_app_top_ms\": " << statsJson(sLat) << ",\n"
         << "  \"display_to_app_bottom_ms\": " << statsJson(sBot) << ",\n"
         << "  \"display_to_driver_ms\": " << statsJson(sDev) << ",\n"
         << "  \"driver_to_app_ms\": " << statsJson(sApp) << "\n}\n";

    if (total == 0) {
        std::fprintf(stderr, "error: no frames were captured\n");
        return 3;
    }
    if (matched < total / 2) {
        std::fprintf(stderr,
                     "error: only %zu of %zu frames carried a readable stamp. Is the generator output connected to the "
                     "capture card's HDMI input, and is --output the right display?\n",
                     matched, total);
        return 4;
    }
    return 0;
}

int reportCaptureOnly(const RunMeta& meta, const std::vector<CapturedFrame>& frames, int64_t warmupEndHns,
                      const std::filesystem::path& outDir)
{
    std::filesystem::create_directories(outDir);
    const auto base = baseName(meta, outDir);
    std::ofstream csv(base.string() + ".csv");
    csv << "arrival_hns,device_hns,sample_time_hns,interval_ms,driver_to_app_ms\n";

    std::vector<double> intervals, appDelay;
    int64_t prev = 0;
    size_t total = 0;
    int64_t first = 0, last = 0;
    for (const auto& f : frames) {
        if (f.arrivalHns < warmupEndHns) continue;
        ++total;
        if (!first) first = f.arrivalHns;
        last = f.arrivalHns;
        double interval = NAN, app = NAN;
        if (prev) {
            interval = hnsToMs(f.arrivalHns - prev);
            intervals.push_back(interval);
        }
        prev = f.arrivalHns;
        if (f.deviceHns) {
            app = hnsToMs(f.arrivalHns - f.deviceHns);
            appDelay.push_back(app);
        }
        char line[160];
        std::snprintf(line, sizeof(line), "%lld,%lld,%lld,%.3f,%.3f\n", static_cast<long long>(f.arrivalHns),
                      static_cast<long long>(f.deviceHns), static_cast<long long>(f.sampleTimeHns), interval, app);
        csv << line;
    }
    const Stats sInt = computeStats(intervals);
    const Stats sApp = computeStats(appDelay);
    const double fps = (last > first && total > 1) ? double(total - 1) * 1e7 / double(last - first) : 0.0;

    std::printf("\n== lowlat-probe capture ==\n");
    std::printf("  capture   : %s\n  windows   : %s, frame server mode: %s\n", meta.capture.c_str(), meta.osBuild.c_str(),
                meta.frameServer.c_str());
    std::printf("  frames    : %zu, %.3f fps\n", total, fps);
    printStats("frame interval", sInt);
    printStats("driver -> app", sApp);
    std::printf("  files     : %s.csv / .json\n", base.string().c_str());

    std::ofstream json(base.string() + ".json");
    char fpsText[32];
    std::snprintf(fpsText, sizeof(fpsText), "%.3f", fps);
    json << "{\n" << metaJson(meta) << "  \"frames\": " << total << ",\n  \"fps\": " << fpsText << ",\n"
         << "  \"frame_interval_ms\": " << statsJson(sInt) << ",\n"
         << "  \"driver_to_app_ms\": " << statsJson(sApp) << "\n}\n";
    return total ? 0 : 3;
}

} // namespace lowlat
