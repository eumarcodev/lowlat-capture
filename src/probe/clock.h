// QueryPerformanceCounter helpers. Every timestamp in lowlat-probe is QPC time
// expressed in 100 ns units ("hns"), the unit Media Foundation and DXGI use.
#pragma once

#include <windows.h>

#include <cstdint>

namespace lowlat {

inline int64_t qpcFrequency()
{
    static const int64_t f = [] {
        LARGE_INTEGER x;
        QueryPerformanceFrequency(&x);
        return x.QuadPart;
    }();
    return f;
}

// Converts raw QPC ticks to 100 ns units without overflow.
inline int64_t qpcToHns(int64_t ticks)
{
    const int64_t f = qpcFrequency();
    return (ticks / f) * 10'000'000 + (ticks % f) * 10'000'000 / f;
}

inline int64_t nowHns()
{
    LARGE_INTEGER x;
    QueryPerformanceCounter(&x);
    return qpcToHns(x.QuadPart);
}

inline double hnsToMs(int64_t hns) { return double(hns) / 10'000.0; }

} // namespace lowlat
