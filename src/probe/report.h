// Joins generator and capture timestamps, prints a summary and writes CSV/JSON.
#pragma once

#include "capture.h"
#include "generator.h"

#include <cstdint>
#include <filesystem>
#include <string>
#include <vector>

namespace lowlat {

struct RunMeta {
    std::string kind;  // "run" or "capture"
    std::string label;
    std::string capture;     // backend description
    std::string generator;   // mode text
    std::string genMethod;   // how display times were obtained
    std::string osBuild;
    std::string frameServer;
    std::string startedAt;   // local time, ISO 8601
    double seconds = 0;
    double warmupSeconds = 0;
};

struct Stats {
    size_t count = 0;
    double min = 0, p5 = 0, p50 = 0, p95 = 0, p99 = 0, max = 0, mean = 0, stdev = 0;
};

Stats computeStats(std::vector<double> values);

// Loopback run: latency = capture arrival - generator display time.
// Returns the process exit code (0 = enough matched frames).
int reportRun(const RunMeta& meta, const std::vector<DisplayRecord>& display, const std::vector<CapturedFrame>& frames,
              int64_t warmupEndHns, const std::filesystem::path& outDir);

// Capture only (any signal, e.g. the PS5): frame intervals and driver-to-app delay.
int reportCaptureOnly(const RunMeta& meta, const std::vector<CapturedFrame>& frames, int64_t warmupEndHns,
                      const std::filesystem::path& outDir);

} // namespace lowlat
