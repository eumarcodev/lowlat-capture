// Renders stamps into a synthetic YUY2 luma plane and decodes them back.
#include "stamp.h"

#include <cstdint>
#include <cstdio>
#include <vector>

using namespace lowlat::stamp;

namespace {

int failures = 0;

#define CHECK(cond)                                                    \
    do {                                                               \
        if (!(cond)) {                                                 \
            std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
            ++failures;                                                \
        }                                                              \
    } while (0)

struct Image {
    int w, h;
    std::vector<uint8_t> y;  // limited-range luma, like a capture card delivers
    Image(int width, int height) : w(width), h(height), y(size_t(width) * height, 128) {}
    void fill(const std::vector<Rect>& rects, uint8_t v)
    {
        for (const auto& r : rects)
            for (int yy = r.top; yy < r.bottom; ++yy)
                for (int xx = r.left; xx < r.right; ++xx) y[size_t(yy) * w + xx] = v;
    }
    int operator()(int x, int yy) const { return y[size_t(yy) * w + x]; }
};

Image render(uint32_t value, int w, int h)
{
    Image img(w, h);
    std::vector<Rect> white, black;
    layout(value, w, h, white, black);
    img.fill(white, 235);
    img.fill(black, 16);
    return img;
}

} // namespace

int main()
{
    const uint32_t values[] = {0u, 1u, 2u, 0x7FFFFFFFu, 0xFFFFFFFFu, 123456789u, 3600u * 60u};
    const int sizes[][2] = {{1920, 1080}, {1280, 720}, {640, 480}, {3840, 2160}};

    for (auto s : sizes) {
        for (uint32_t v : values) {
            const Image img = render(v, s[0], s[1]);
            const auto top = decodeBand(img, img.w, img.h, kTopBand);
            const auto bottom = decodeBand(img, img.w, img.h, kBottomBand);
            CHECK(top && *top == (v & kValueMask));
            CHECK(bottom && *bottom == (v & kValueMask));
        }
    }

    // Different values in the two bands are reported separately (a torn capture).
    {
        Image img(1920, 1080);
        std::vector<Rect> w1, b1, w2, b2;
        layoutBand(10, 1920, 1080, kTopBand, w1, b1);
        layoutBand(11, 1920, 1080, kBottomBand, w2, b2);
        img.fill(w1, 235);
        img.fill(b1, 16);
        img.fill(w2, 235);
        img.fill(b2, 16);
        CHECK(decodeBand(img, 1920, 1080, kTopBand) == 10u);
        CHECK(decodeBand(img, 1920, 1080, kBottomBand) == 11u);
    }

    // A flipped data bit fails the CRC.
    {
        Image img = render(0x00ABCDEFu, 1920, 1080);
        const double slotW = 1920.0 / kSlots;
        const int slot = kFirstDataSlot + 5;
        for (int yy = int(kTopBand.top * 1080); yy < int(kTopBand.bottom * 1080); ++yy)
            for (int xx = int(slot * slotW); xx < int((slot + 1) * slotW); ++xx) {
                uint8_t& p = img.y[size_t(yy) * 1920 + xx];
                p = (p > 128) ? 16 : 235;
            }
        CHECK(!decodeBand(img, 1920, 1080, kTopBand).has_value());
        CHECK(decodeBand(img, 1920, 1080, kBottomBand) == 0x00ABCDEFu);
    }

    // Random pictures almost never pass the 16-bit check (the CRC-8 version let
    // about 1 in 256 damaged stamps through as a wrong frame number).
    {
        uint32_t seed = 12345;
        int passed = 0;
        for (int n = 0; n < 2000; ++n) {
            Image img(480, 270);
            for (auto& p : img.y) {
                seed = seed * 1664525u + 1013904223u;
                p = (seed >> 24) > 127 ? 235 : 16;
            }
            if (decodeBand(img, img.w, img.h, kTopBand)) ++passed;
        }
        CHECK(passed <= 1);
    }

    // A flat picture (no stamp, e.g. a game) is rejected.
    {
        Image img(1920, 1080);
        CHECK(!decodeBand(img, 1920, 1080, kTopBand).has_value());
    }

    // Seven-segment digits produce segments inside their cell.
    {
        std::vector<Rect> lit;
        layoutDigits(8, 1, 100, 100, 60, lit);
        CHECK(lit.size() == 7);
        for (const auto& r : lit) CHECK(r.left >= 100 && r.right <= 160 && r.top >= 100 && r.bottom <= 220);
    }

    if (failures) {
        std::printf("%d check(s) failed\n", failures);
        return 1;
    }
    std::printf("stamp_test: all checks passed\n");
    return 0;
}
