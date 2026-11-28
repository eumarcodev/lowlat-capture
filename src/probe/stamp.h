// Machine-readable frame stamp.
//
// A stamp is a row of 48 equal-width blocks across the picture. Block 0 is
// white and block 1 black (reference levels), blocks 2..25 carry a 24-bit
// value (MSB first, white = 1), blocks 26..41 a CRC-16 of that value, then a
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
constexpr int kDataBits = 24;  // frame counter wraps after 2^24 frames (77 hours at 60 Hz)
constexpr int kCheckBits = 16;
constexpr uint32_t kValueMask = (1u << kDataBits) - 1;
constexpr int kFirstDataSlot = 2;
constexpr int kFirstCheckSlot = kFirstDataSlot + kDataBits;  // 26
constexpr int kTrailerSlot = kFirstCheckSlot + kCheckBits;   // 42

struct Band {
    double top;     // fraction of picture height
    double bottom;  // fraction of picture height
};

// The top band sits below the area where GPU and launcher overlays show their
// notifications (for example "AMD Software: press Alt+R", top right, about the
// first 14 % of the height for a few seconds after a fullscreen switch).
inline constexpr Band kTopBand{0.16, 0.21};
inline constexpr Band kBottomBand{0.93, 0.98};

struct Rect {
    int left, top, right, bottom;
};

// CRC-16/CCITT-FALSE of the 24-bit value. 16 bits keep false matches on a
// damaged stamp below 1 in 65,536.
uint16_t check16(uint32_t value);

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

// Where the generator draws its 7-digit millisecond clock in a picture of this size.
struct DigitsBox {
    int left, top, digitWidth;
};
inline DigitsBox clockBox(int width, int height)
{
    const int dw = width / 16;
    return {(width - 9 * dw) / 2, int(height * 0.30), dw};
}
constexpr int kClockDigits = 7;

// Reads digits drawn by layoutDigits (light on dark) by sampling the middle of every
// segment. Returns nothing if any digit is not a clean seven-segment pattern.
template <typename LumaFn>
std::optional<uint64_t> readDigits(const LumaFn& luma, int digits, int left, int top, int digitWidth)
{
    static constexpr uint8_t kSegments[10] = {
        0b1111110, 0b0110000, 0b1101101, 0b1111001, 0b0110011,
        0b1011011, 0b1011111, 0b1110000, 0b1111111, 0b1111011,
    };
    const int w = digitWidth;
    const int h = digitWidth * 2;
    const int t = (digitWidth / 6) > 1 ? digitWidth / 6 : 1;
    const int gap = digitWidth / 3;
    uint64_t value = 0;
    for (int d = 0; d < digits; ++d) {
        const int x = left + d * (w + gap);
        const int y = top;
        // Segment centres in a b c d e f g order.
        const int cx[7] = {x + w / 2, x + w - t / 2 - 1, x + w - t / 2 - 1, x + w / 2, x + t / 2, x + t / 2, x + w / 2};
        const int cy[7] = {y + t / 2, y + h / 4, y + 3 * h / 4, y + h - t / 2 - 1, y + 3 * h / 4, y + h / 4, y + h / 2};
        // The two holes inside the digit are never lit: a bright area is not a digit.
        if (luma(x + w / 2, y + h / 4) >= 128 || luma(x + w / 2, y + 3 * h / 4) >= 128) return std::nullopt;
        uint8_t bits = 0;
        for (int s = 0; s < 7; ++s) bits = uint8_t((bits << 1) | (luma(cx[s], cy[s]) >= 128 ? 1 : 0));
        int digit = -1;
        for (int k = 0; k < 10; ++k)
            if (kSegments[k] == bits) digit = k;
        if (digit < 0) return std::nullopt;
        value = value * 10 + uint64_t(digit);
    }
    return value;
}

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
    if (check != check16(value)) {
        return std::nullopt;
    }
    return value;
}

} // namespace lowlat::stamp
