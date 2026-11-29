// Game hitches for the generator: a picture shown one refresh longer, and the next one refresh shorter,
// as a console game that misses a refresh and catches up. Used by
// `lowlat-probe gen --hitch-every S [--hitch-pair-ms MS]`.
//
// At 30 fps in a 60 Hz signal that is one picture for 3 refreshes and the next for 1, then 2, 2, 2...
// again on the old grid (the 3-1 pattern). It is what GTA VI on a PS5 showed through the reference card
// on 29 November 2026: a pair of kept frames 50 ms apart, then 33 ms steps. Bursts start every `every`
// refreshes; with `pair` > 0 a second hitch follows `pair` refreshes after the first, because two
// hitches within a second is what made PushFPS hold its pair phase high.
#pragma once

#include <cstdint>

namespace lowlat::hitch {

struct Schedule {
    int64_t every = 0;  // refreshes between the starts of two bursts; 0 = no hitches
    int64_t pair = 0;   // refreshes from a burst's first hitch to its second; 0 = one hitch a burst
};

// The first refresh of a picture at or after `refresh`, for pictures `hold` refreshes long
// (refreshes are counted from 1, pictures start at 1, 1 + hold, ...).
inline int64_t pictureStart(int64_t refresh, int64_t hold)
{
    return (refresh - 1 + hold - 1) / hold * hold + 1;
}

// The burst (1, 2, ...) whose hitch falls on picture start `start`, or 0. Hitches fall on the first picture
// start at or after refresh k*every (and k*every + pair).
inline int64_t burstAt(int64_t start, const Schedule& s, int64_t hold)
{
    if (s.every <= 0 || hold < 2 || start < s.every || (start - 1) % hold != 0) return 0;
    const int64_t k = start / s.every;
    for (int64_t burst = k - 1; burst <= k; ++burst) {
        if (burst < 1) continue;
        const int64_t first = burst * s.every;
        if (pictureStart(first, hold) == start) return burst;
        if (s.pair > 0 && s.pair < s.every && pictureStart(first + s.pair, hold) == start) return burst;
    }
    return 0;
}

// True when refresh `frame` is the first refresh of a picture where a hitch falls.
inline bool isHitch(int64_t frame, const Schedule& s, int64_t hold) { return burstAt(frame, s, hold) != 0; }

// The refresh whose content refresh `frame` shows. Odd bursts are late: the picture before is shown once
// more at the start of the picture (3-1). Even bursts are early: the next picture comes one refresh soon
// (1-3). A capture that keeps every second sample (PushFPS's "60→30") sees only one of the two, whichever
// half of the samples it keeps, so alternating them makes half the bursts visible on either half.
inline int64_t effective(int64_t frame, const Schedule& s, int64_t hold)
{
    if (const int64_t burst = burstAt(frame, s, hold); burst % 2 == 1) return frame - 1;
    if (hold >= 3) return frame;  // the early form is for pictures 2 refreshes long
    if (const int64_t burst = burstAt(frame - 1, s, hold); burst != 0 && burst % 2 == 0) return frame + 1;
    return frame;
}

// The refresh where the picture that starts at refresh `content` is first shown: one refresh late at a late
// hitch, one refresh early after an early one. The generator's clock shows that refresh's time on every
// refresh of the picture, so a picture held one refresh longer is the same picture, pixel for pixel, and a
// capture sees a repeat.
inline int64_t firstShown(int64_t content, const Schedule& s, int64_t hold)
{
    if (const int64_t burst = burstAt(content, s, hold); burst % 2 == 1) return content + 1;
    if (hold == 2 && content >= 3) {
        const int64_t burst = burstAt(content - 2, s, hold);
        if (burst != 0 && burst % 2 == 0) return content - 1;
    }
    return content;
}

}  // namespace lowlat::hitch
