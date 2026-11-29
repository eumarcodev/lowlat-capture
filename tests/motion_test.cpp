// Checks the generator's moving content (motion.h): the scene tiles across its width, the pan moves
// as many pixels a second at 30 as at 60 content frames a second, and the object stays in the picture.
#include "motion.h"

#include <cstdio>
#include <cstdlib>

using namespace lowlat::motion;

namespace {

int failures = 0;

#define CHECK(cond)                                                    \
    do {                                                               \
        if (!(cond)) {                                                 \
            std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
            ++failures;                                                \
        }                                                              \
    } while (0)

int luma(const Image& img, int x, int y)
{
    const uint8_t* p = &img.bgra[(size_t(y) * img.width + x) * 4];
    return (p[0] * 29 + p[1] * 150 + p[2] * 77) / 256;
}

// Mean absolute luma step between neighbouring columns a and b.
double step(const Image& img, int a, int b)
{
    double sum = 0;
    for (int y = 0; y < img.height; ++y) sum += std::abs(luma(img, a, y) - luma(img, b, y));
    return sum / img.height;
}

void sceneTiles(int w, int h)
{
    const Image img = makeScene(w, h);
    CHECK(img.width == w && img.height == h);
    CHECK(img.bgra.size() == size_t(w) * h * 4);
    // The seam (last column into the first) is a border between two buildings, as many inside the
    // picture are: no harder a step than the hardest one inside.
    double hardest = 0;
    for (int x = 1; x < w; ++x) {
        const double s = step(img, x - 1, x);
        hardest = s > hardest ? s : hardest;
    }
    const double seam = step(img, w - 1, 0);
    if (seam > hardest * 1.05) std::printf("  %dx%d seam %.2f hardest inside %.2f\n", w, h, seam, hardest);
    CHECK(seam <= hardest * 1.05);
    // It has detail to follow: not one flat colour.
    int lo = 255, hi = 0;
    for (int y = 0; y < h; y += 7)
        for (int x = 0; x < w; x += 7) {
            const int l = luma(img, x, y);
            lo = l < lo ? l : lo;
            hi = l > hi ? l : hi;
        }
    CHECK(hi - lo > 150);
    // Same size and seed, same picture.
    CHECK(makeScene(w, h).bgra == img.bgra);
}

} // namespace

int main()
{
    sceneTiles(1920, 1080);
    sceneTiles(1280, 720);
    sceneTiles(3840, 2160);
    sceneTiles(333, 201);

    CHECK(bounce(0, 10) == 0);
    CHECK(bounce(4, 10) == 4);
    CHECK(bounce(10, 10) == 10);
    CHECK(bounce(14, 10) == 6);
    CHECK(bounce(20, 10) == 0);
    CHECK(bounce(-3, 10) == 3);

    const Image obj = makeObject(216);
    CHECK(obj.width == 216 && obj.height == 216);

    // One second of content: the pan has moved the same distance at 30 and at 60 fps.
    const int w = 1920, h = 1080, os = 216;
    for (const double pps : {240.0, 960.0, 1920.0}) {
        const auto a = place(30, 30, pps, w, h, os);
        const auto b = place(60, 60, pps, w, h, os);
        CHECK(a.panOffset == b.panOffset);
        CHECK(a.objectX == b.objectX && a.objectY == b.objectY);
        CHECK(a.panOffset == int(pps) % w);
        // A frame at 30 fps moves twice what a frame at 60 does.
        const auto a1 = place(1, 30, pps, w, h, os);
        const auto b1 = place(1, 60, pps, w, h, os);
        CHECK(a1.panOffset == int(pps / 30) % w);
        CHECK(b1.panOffset == int(pps / 60) % w);
    }
    // The object never leaves the picture, and the pan offset stays on a column.
    for (uint64_t i = 0; i < 5000; ++i) {
        const auto p = place(i, 30, 960, w, h, os);
        CHECK(p.panOffset >= 0 && p.panOffset < w);
        CHECK(p.objectX >= 0 && p.objectX + os <= w);
        CHECK(p.objectY >= 0 && p.objectY + os <= h);
    }
    // No motion: everything stands.
    CHECK(place(100, 30, 0, w, h, os).panOffset == 0);

    if (failures) {
        std::printf("%d check(s) failed\n", failures);
        return 1;
    }
    std::printf("motion_test: all checks passed\n");
    return 0;
}
