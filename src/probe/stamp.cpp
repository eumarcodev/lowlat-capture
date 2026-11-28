#include "stamp.h"

namespace lowlat::stamp {

uint16_t check16(uint32_t value)
{
    uint16_t crc = 0xFFFF;
    for (int byte = 2; byte >= 0; --byte) {
        crc ^= uint16_t(uint16_t((value >> (byte * 8)) & 0xFF) << 8);
        for (int i = 0; i < 8; ++i) {
            crc = (crc & 0x8000) ? uint16_t((crc << 1) ^ 0x1021) : uint16_t(crc << 1);
        }
    }
    return crc;
}

void layoutBand(uint32_t value, int width, int height, Band band,
                std::vector<Rect>& white, std::vector<Rect>& black)
{
    const int top = int(band.top * height + 0.5);
    const int bottom = int(band.bottom * height + 0.5);
    auto slotRect = [&](int slot) {
        return Rect{int(int64_t(slot) * width / kSlots), top,
                    int(int64_t(slot + 1) * width / kSlots), bottom};
    };
    auto put = [&](int slot, bool on) { (on ? white : black).push_back(slotRect(slot)); };

    put(0, true);
    put(1, false);
    value &= kValueMask;
    for (int i = 0; i < kDataBits; ++i) {
        put(kFirstDataSlot + i, (value >> (kDataBits - 1 - i)) & 1u);
    }
    const uint16_t check = check16(value);
    for (int i = 0; i < kCheckBits; ++i) {
        put(kFirstCheckSlot + i, (check >> (kCheckBits - 1 - i)) & 1u);
    }
    put(kTrailerSlot, true);
    put(kTrailerSlot + 1, false);
}

void layout(uint32_t value, int width, int height,
            std::vector<Rect>& white, std::vector<Rect>& black)
{
    layoutBand(value, width, height, kTopBand, white, black);
    layoutBand(value, width, height, kBottomBand, white, black);
}

void layoutDigits(uint64_t value, int digits, int left, int top, int digitWidth,
                  std::vector<Rect>& lit)
{
    // Segment bits: a b c d e f g (a = top, then clockwise, g = middle).
    static constexpr uint8_t kSegments[10] = {
        0b1111110, 0b0110000, 0b1101101, 0b1111001, 0b0110011,
        0b1011011, 0b1011111, 0b1110000, 0b1111111, 0b1111011,
    };
    const int w = digitWidth;
    const int h = digitWidth * 2;
    const int t = (digitWidth / 6) > 1 ? digitWidth / 6 : 1;
    const int gap = digitWidth / 3;

    for (int d = digits - 1; d >= 0; --d) {
        const int digit = int(value % 10);
        value /= 10;
        const int x = left + d * (w + gap);
        const int y = top;
        const uint8_t s = kSegments[digit];
        if (s & 0b1000000) lit.push_back({x, y, x + w, y + t});                          // a
        if (s & 0b0100000) lit.push_back({x + w - t, y, x + w, y + h / 2});              // b
        if (s & 0b0010000) lit.push_back({x + w - t, y + h / 2, x + w, y + h});          // c
        if (s & 0b0001000) lit.push_back({x, y + h - t, x + w, y + h});                  // d
        if (s & 0b0000100) lit.push_back({x, y + h / 2, x + t, y + h});                  // e
        if (s & 0b0000010) lit.push_back({x, y, x + t, y + h / 2});                      // f
        if (s & 0b0000001) lit.push_back({x, y + h / 2 - t / 2, x + w, y + h / 2 + t - t / 2}); // g
    }
}

} // namespace lowlat::stamp
