// Machine-readable frame stamp.
//
// A stamp is a row of 48 equal-width blocks across the picture. Block 0 is
// white and block 1 black (reference levels), blocks 2..33 carry a 32-bit
// value (MSB first, white = 1), blocks 34..41 a CRC-8 of that value, then a
// white and a black block. The same stamp is drawn in a band near the top and
// a band near the bottom of the picture, so a capture shows whether the top and
// bottom of one captured picture come from the same source frame.
//
// All geometry is relative to the picture size, so a stamp survives scaling
// (for example a 2160p source downscaled to 1080p by the capture card).
#pragma once

#include <cstdint>
#include <optional>
#include <vector>

namespace lowlat::stamp {

constexpr int kSlots = 48;
constexpr int kDataBits = 32;
constexpr int kCheckBits = 8;
constexpr int kFirstDataSlot = 2;
constexpr int kFirstCheckSlot = kFirstDataSlot + kDataBits;  // 34
constexpr int kTrailerSlot = kFirstCheckSlot + kCheckBits;   // 42

struct Band {
    double top;     // fraction of picture height
    double bottom;  // fraction of picture height
};

inline constexpr Band kTopBand{0.02, 0.07};
inline constexpr Band kBottomBand{0.93, 0.98};

struct Rect {
    int left, top, right, bottom;
};

uint8_t crc8(uint32_t value);

// Appends the white and black rectangles of one band for `value`.
void layoutBand(uint32_t value, int width, int height, Band band,
                std::vector<Rect>& white, std::vector<Rect>& black);

// Appends both bands.
void layout(uint32_t value, int width, int height,
            std::vector<Rect>& white, std::vector<Rect>& black);

// Seven-segment digits (most significant first) for a human-readable counter.
// Appends the lit segments to `lit`.
void layoutDigits(uint64_t value, int digits, int left, int top, int digitWidth,
                  std::vector<Rect>& lit);

// Reads one band. `luma(x, y)` returns the 0..255 luma at a pixel. Returns the
// value only if the reference blocks have enough contrast and the CRC matches.
template <typename LumaFn>
std::optional<uint32_t> decodeBand(const LumaFn& luma, int width, int height, Band band)
{
    const double slotW = double(width) / kSlots;
    const double y0 = band.top * height;
    const double y1 = band.bottom * height;

    // Average a 5x5 grid inside the middle half of a block.
    auto sample = [&](int slot) {
        int sum = 0;
        for (int gy = 0; gy < 5; ++gy) {
            for (int gx = 0; gx < 5; ++gx) {
                const double fx = slot * slotW + slotW * (0.25 + 0.125 * gx);
                const double fy = y0 + (y1 - y0) * (0.25 + 0.125 * gy);
                sum += luma(int(fx), int(fy));
            }
        }
        return sum / 25;
    };

    const int white = sample(0);
    const int black = sample(1);
    if (white - black < 60) {
        return std::nullopt;
    }
    const int threshold = (white + black) / 2;
    auto bit = [&](int slot) { return sample(slot) > threshold ? 1u : 0u; };

    uint32_t value = 0;
    for (int i = 0; i < kDataBits; ++i) {
        value = (value << 1) | bit(kFirstDataSlot + i);
    }
    uint32_t check = 0;
    for (int i = 0; i < kCheckBits; ++i) {
        check = (check << 1) | bit(kFirstCheckSlot + i);
    }
    if (check != crc8(value)) {
        return std::nullopt;
    }
    return value;
}

} // namespace lowlat::stamp
