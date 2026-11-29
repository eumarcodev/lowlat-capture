#include "motion.h"

#include <algorithm>
#include <cmath>

namespace lowlat::motion {
namespace {

uint32_t hash(uint32_t x)
{
    x ^= x >> 16;
    x *= 0x7feb352dU;
    x ^= x >> 15;
    x *= 0x846ca68bU;
    x ^= x >> 16;
    return x;
}

uint32_t hash2(int x, int y, uint32_t seed)
{
    return hash(uint32_t(x) * 0x9E3779B1U ^ hash(uint32_t(y) + seed * 0x85EBCA77U));
}

double unit(uint32_t h) { return (h & 0xFFFFFF) / double(0xFFFFFF); }

double smooth(double t) { return t * t * (3.0 - 2.0 * t); }

// Value noise on a lattice of `cellsX` cells across the width, wrapping in x, so it tiles.
double noise(double x, double y, int cellsX, double cell, uint32_t seed)
{
    const double gx = x / cell;
    const double gy = y / cell;
    const int x0 = int(std::floor(gx));
    const int y0 = int(std::floor(gy));
    const double fx = smooth(gx - x0);
    const double fy = smooth(gy - y0);
    auto at = [&](int ix, int iy) {
        const int wx = ((ix % cellsX) + cellsX) % cellsX;
        return unit(hash2(wx, iy, seed));
    };
    const double a = at(x0, y0), b = at(x0 + 1, y0), c = at(x0, y0 + 1), d = at(x0 + 1, y0 + 1);
    return (a + (b - a) * fx) + ((c + (d - c) * fx) - (a + (b - a) * fx)) * fy;
}

// Fractal noise with octaves whose cell counts divide the width exactly.
double fbm(double x, double y, int width, double baseCell, int octaves, uint32_t seed)
{
    double sum = 0, amp = 0.5, norm = 0;
    double cell = baseCell;
    for (int o = 0; o < octaves; ++o) {
        const int cellsX = std::max(1, int(std::lround(width / cell)));
        const double exact = double(width) / cellsX;
        sum += amp * noise(x, y, cellsX, exact, seed + uint32_t(o) * 101U);
        norm += amp;
        amp *= 0.5;
        cell *= 0.5;
    }
    return sum / norm;
}

uint8_t byte(double v) { return uint8_t(std::clamp(std::lround(v * 255.0), 0L, 255L)); }

void put(Image& img, int x, int y, double r, double g, double b)
{
    uint8_t* p = &img.bgra[(size_t(y) * img.width + x) * 4];
    p[0] = byte(b);
    p[1] = byte(g);
    p[2] = byte(r);
    p[3] = 255;
}

struct Building {
    int left, right;  // columns [left, right)
    int top;          // first row
    double r, g, b;
    int winW, winH, gapX, gapY;
    uint32_t seed;
};

} // namespace

double bounce(double distance, double span)
{
    if (span <= 0) return 0;
    const double period = 2.0 * span;
    double t = std::fmod(distance, period);
    if (t < 0) t += period;
    return t <= span ? t : period - t;
}

Image makeScene(int width, int height, uint32_t seed)
{
    Image img;
    img.width = width;
    img.height = height;
    img.bgra.assign(size_t(width) * height * 4, 0);
    if (width <= 0 || height <= 0) return img;

    const int horizon = int(height * 0.62);  // skyline stands on it; the road is below
    const double s = height / 1080.0;        // sizes are given for a 1080-line picture

    // Skyline: buildings whose widths add up to exactly the picture's width, so it tiles.
    std::vector<Building> buildings;
    {
        int x = 0;
        uint32_t i = 0;
        while (x < width) {
            const uint32_t h = hash(seed * 7919U + i * 2654435761U);
            int w = int((60 + (h % 140)) * s);
            if (width - (x + w) < int(40 * s)) w = width - x;  // last one closes the loop
            Building b;
            b.left = x;
            b.right = x + w;
            b.top = horizon - int((120 + (hash(h) % 380)) * s);
            // Pastel art deco facades in the warm light of a low sun.
            static constexpr double kPastel[6][3] = {{1.00, 0.62, 0.74}, {0.56, 0.90, 0.80}, {1.00, 0.74, 0.56},
                                                     {0.74, 0.62, 0.95}, {0.48, 0.84, 0.92}, {0.98, 0.88, 0.72}};
            const auto& pc = kPastel[hash(h + 1) % 6];
            const double tone = 0.62 + 0.30 * unit(hash(h + 2));
            b.r = std::min(1.0, pc[0] * tone * 1.05);
            b.g = pc[1] * tone * 0.92;
            b.b = pc[2] * tone * 0.90;
            b.winW = std::max(2, int((6 + hash(h + 5) % 8) * s));
            b.winH = std::max(2, int((8 + hash(h + 6) % 10) * s));
            b.gapX = std::max(2, int((5 + hash(h + 7) % 7) * s));
            b.gapY = std::max(2, int((6 + hash(h + 8) % 8) * s));
            b.seed = h;
            buildings.push_back(b);
            x += w;
            ++i;
        }
    }

    std::vector<int> owner(size_t(width), 0);
    for (size_t k = 0; k < buildings.size(); ++k)
        for (int x = buildings[k].left; x < buildings[k].right; ++x) owner[size_t(x)] = int(k);

    const int laneMark = std::max(4, int(width / 24.0));  // dash period across the width
    const int dashCount = std::max(1, int(std::lround(width / double(laneMark))));
    const double dash = double(width) / dashCount;
    const double kerb = double(width) / std::max(1, int(std::lround(width / (64 * s))));

    // Palm trees in silhouette in front of the skyline: a whole number of them across the width, each
    // drawn into a mask with its x wrapped, so they tile too.
    std::vector<uint8_t> palm(size_t(width) * height, 0);
    {
        auto disc = [&](double cx, double cy, double rad) {
            const int y0 = std::max(0, int(cy - rad)), y1 = std::min(height - 1, int(cy + rad));
            for (int yy = y0; yy <= y1; ++yy)
                for (int xx = int(std::floor(cx - rad)); xx <= int(std::ceil(cx + rad)); ++xx) {
                    const double dx = xx - cx, dy = yy - cy;
                    if (dx * dx + dy * dy > rad * rad) continue;
                    const int wx = ((xx % width) + width) % width;
                    palm[size_t(yy) * width + wx] = 1;
                }
        };
        const int count = std::max(1, int(std::lround(width / (420.0 * s))));
        const double spacing = double(width) / count;
        for (int i = 0; i < count; ++i) {
            const uint32_t h = hash(seed * 31U + uint32_t(i) * 977U + 5U);
            const double baseX = spacing * (i + 0.2 + 0.6 * unit(h));
            const double tall = (300 + (h % 200)) * s;
            const double lean = (unit(hash(h + 1)) - 0.5) * 90 * s;
            const double trunk = 7 * s;
            double topX = baseX, topY = horizon;
            for (int k = 0; k <= 120; ++k) {  // trunk, bending as it rises
                const double t = k / 120.0;
                topX = baseX + lean * t * t;
                topY = horizon - tall * t;
                disc(topX, topY, trunk * (1.25 - 0.45 * t));
            }
            const int leaves = 8;
            for (int l = 0; l < leaves; ++l) {  // fronds drooping from the crown
                const double a = (l + 0.3 * unit(hash(h + 10 + l))) * 2 * 3.14159265358979 / leaves;
                const double len = (110 + 50 * unit(hash(h + 20 + l))) * s;
                for (int k = 0; k <= 80; ++k) {
                    const double t = k / 80.0;
                    const double fx = topX + std::cos(a) * len * t;
                    const double fy = topY + std::sin(a) * len * 0.45 * t + len * 0.55 * t * t;
                    disc(fx, fy, std::max(1.0, 9 * s * (1 - t) + 1.5 * s));
                }
            }
        }
    }

    const double sunX = width * 0.11, sunY = horizon - 250 * s, sunR = 95 * s;  // clear of the clock

    for (int y = 0; y < height; ++y) {
        for (int x = 0; x < width; ++x) {
            double r, g, b;
            const Building& bd = buildings[size_t(owner[size_t(x)])];
            if (palm[size_t(y) * width + x]) {
                // Silhouette, dark violet with a little texture.
                const double grain = fbm(x, y, width, 8 * s, 2, seed + 41);
                r = 0.10 + 0.05 * grain;
                g = 0.04 + 0.03 * grain;
                b = 0.14 + 0.06 * grain;
            } else if (y < horizon && y >= bd.top) {
                // Facade with a fine texture, an outline and a grid of windows, some lit.
                const double grain = fbm(x, y, width, 24 * s, 3, seed + 11);
                r = bd.r * (0.75 + 0.5 * grain);
                g = bd.g * (0.75 + 0.5 * grain);
                b = bd.b * (0.75 + 0.5 * grain);
                const int lx = x - bd.left;
                const int ly = y - bd.top;
                const int edge = std::max(1, int(2 * s));
                const int neon = std::max(2, int(5 * s));
                if (lx < edge || bd.right - x <= edge || ly < edge) {
                    r = 0.16;
                    g = 0.08;
                    b = 0.20;
                } else if (ly >= 3 * edge && ly < 3 * edge + neon) {
                    // A neon strip under the roof line, pink or cyan.
                    const bool pink = bd.seed % 2 == 0;
                    r = pink ? 1.00 : 0.20;
                    g = pink ? 0.25 : 0.95;
                    b = pink ? 0.75 : 1.00;
                } else {
                    const int cx = (lx - 2 * edge) % (bd.winW + bd.gapX);
                    const int top = 3 * edge + 2 * neon;
                    const int cy = (ly - top) % (bd.winH + bd.gapY);
                    if (lx > 2 * edge && ly > top && bd.right - x > 2 * edge && cx < bd.winW && cy < bd.winH) {
                        const int wi = (lx - 2 * edge) / (bd.winW + bd.gapX);
                        const int wj = (ly - top) / (bd.winH + bd.gapY);
                        const uint32_t wh = hash2(wi, wj, bd.seed);
                        if (wh % 3 == 0) {
                            // Glass catching the sunset.
                            r = 1.00;
                            g = 0.62 + 0.20 * unit(wh);
                            b = 0.42;
                        } else {
                            // Teal glass.
                            r = 0.10;
                            g = 0.32 + 0.12 * unit(wh);
                            b = 0.40;
                        }
                    }
                }
            } else if (y < horizon) {
                // Sunset sky: indigo at the top through magenta and orange to peach at the horizon,
                // a low sun with a glow, clouds lit pink from below.
                const double t = double(y) / horizon;
                static constexpr double kSky[4][4] = {{0.00, 0.17, 0.10, 0.38},
                                                      {0.45, 0.72, 0.24, 0.55},
                                                      {0.80, 1.00, 0.52, 0.32},
                                                      {1.00, 1.00, 0.78, 0.50}};
                int k = 0;
                while (k < 2 && t > kSky[k + 1][0]) ++k;
                const double f = std::clamp((t - kSky[k][0]) / (kSky[k + 1][0] - kSky[k][0]), 0.0, 1.0);
                r = kSky[k][1] + (kSky[k + 1][1] - kSky[k][1]) * f;
                g = kSky[k][2] + (kSky[k + 1][2] - kSky[k][2]) * f;
                b = kSky[k][3] + (kSky[k + 1][3] - kSky[k][3]) * f;
                const double ds = std::hypot(x - sunX, y - sunY);
                if (ds < sunR) {
                    r = 1.00;
                    g = 0.86 - 0.25 * (y - (sunY - sunR)) / (2 * sunR);
                    b = 0.42;
                } else {
                    const double glow = std::exp(-(ds - sunR) / (160 * s)) * 0.45;
                    r += (1.00 - r) * glow;
                    g += (0.70 - g) * glow;
                    b += (0.45 - b) * glow;
                }
                const double n = fbm(x, y * 2.2, width, 260 * s, 5, seed + 3);
                const double cloud = std::clamp((n - 0.48) * 2.6, 0.0, 1.0);
                const double lit = std::clamp(fbm(x, y * 2.2 + 18 * s, width, 260 * s, 5, seed + 3) - n + 0.5, 0.0, 1.0);
                r = r * (1 - cloud) + (0.55 + 0.45 * lit) * cloud;
                g = g * (1 - cloud) + (0.28 + 0.32 * lit) * cloud;
                b = b * (1 - cloud) + (0.45 + 0.20 * lit) * cloud;
            } else {
                // Road: violet-tinted asphalt with grain, a pink and white kerb, dashed lane marks.
                const double grain = fbm(x, y, width, 6 * s, 3, seed + 29);
                r = 0.20 + 0.16 * grain;
                g = 0.16 + 0.14 * grain;
                b = 0.25 + 0.16 * grain;
                const int ry = y - horizon;
                const int rh = height - horizon;
                if (ry < int(10 * s)) {
                    const bool stripe = std::fmod(double(x), kerb) < kerb / 2;
                    r = stripe ? 0.98 : 1.00;
                    g = stripe ? 0.95 : 0.40;
                    b = stripe ? 0.95 : 0.70;
                } else if (std::abs(ry - rh / 2) < int(5 * s)) {
                    const double phase = std::fmod(double(x), dash) / dash;
                    if (phase < 0.55) r = g = b = 0.95;
                } else if (std::abs(ry - rh * 5 / 6) < int(3 * s)) {
                    r = 1.00;
                    g = 0.80;
                    b = 0.25;
                }
            }
            put(img, x, y, r, g, b);
        }
    }
    return img;
}

Image makeObject(int size)
{
    Image img;
    img.width = img.height = size;
    img.bgra.assign(size_t(size) * size * 4, 0);
    const double c = (size - 1) / 2.0;
    const double radius = size * 0.47;
    const double kPi = 3.14159265358979323846;
    for (int y = 0; y < size; ++y) {
        for (int x = 0; x < size; ++x) {
            const double dx = x - c, dy = y - c;
            const double d = std::sqrt(dx * dx + dy * dy);
            double r = 0.06, g = 0.06, b = 0.08;
            if (d <= radius) {
                const int ring = int(d / (radius / 6.0));
                const double a = std::atan2(dy, dx);
                const bool spoke = int(std::floor((a + kPi) / (kPi / 6.0))) % 2 == 0;
                static constexpr double kRings[6][3] = {{0.95, 0.20, 0.15}, {0.98, 0.85, 0.10}, {0.15, 0.75, 0.30},
                                                        {0.10, 0.55, 0.95}, {0.70, 0.25, 0.90}, {0.95, 0.95, 0.95}};
                const auto& col = kRings[std::min(ring, 5)];
                const double k = spoke ? 1.0 : 0.55;
                r = col[0] * k;
                g = col[1] * k;
                b = col[2] * k;
                if (std::abs(d - radius) < std::max(1.5, size / 64.0)) r = g = b = 0.0;  // outline
            }
            put(img, x, y, r, g, b);
        }
    }
    return img;
}

Placement place(uint64_t index, double contentFps, double pixelsPerSecond, int width, int height, int objectSize)
{
    Placement p;
    if (contentFps <= 0 || width <= 0) return p;
    const double t = double(index) / contentFps;  // seconds of content
    const double pan = pixelsPerSecond * t;
    // The camera turns right: the scene slides left.
    p.panOffset = int(std::fmod(std::floor(pan), double(width)));
    if (p.panOffset < 0) p.panOffset += width;
    // The object moves against the pan, faster, and up and down more slowly, bouncing off the edges.
    const int spanX = std::max(0, width - objectSize);
    const int top = int(height * 0.25);
    const int spanY = std::max(0, int(height * 0.90) - objectSize - top);
    p.objectX = spanX - int(bounce(1.25 * pan, spanX));
    p.objectY = top + int(bounce(0.4 * pan + spanY * 0.5, spanY));
    return p;
}

} // namespace lowlat::motion
