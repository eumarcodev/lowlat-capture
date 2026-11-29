// Moving content for the generator: a textured scene that pans like a camera turn, and an object
// that moves over it on its own path. Used by `lowlat-probe gen --motion PX`, so a frame generation
// method has something to work out motion from (the stamps alone are flat, binary and change every
// frame, which no method can predict).
//
// Everything is a function of the content frame index and the content rate, never of the refresh:
// the same --motion value moves the picture as many pixels a second at --content-fps 30 as at 60,
// so a 30 fps and a 60 fps game can be compared on the same scene.
#pragma once

#include <cstdint>
#include <vector>

namespace lowlat::motion {

// BGRA8 image, rows of width * 4 bytes.
struct Image {
    int width = 0;
    int height = 0;
    std::vector<uint8_t> bgra;
};

// The scene, in sunset colours: an indigo-to-orange sky with a low sun and pink-lit clouds, a skyline
// of pastel art deco buildings with neon strips and glass windows, palm trees in silhouette, a violet
// asphalt road with a pink and white kerb and lane marks. Tileable across
// its width (column width-1 continues into column 0), so a pan can wrap without a seam.
// Deterministic for a given size and seed.
Image makeScene(int width, int height, uint32_t seed = 1);

// The moving object: a disc of coloured rings and spokes on a dark square, side `size`.
Image makeObject(int size);

// Where things are in content frame `index` (0, 1, 2...) at `contentFps` new frames a second, for a
// pan of `pixelsPerSecond` across a picture of `width` x `height`.
struct Placement {
    int panOffset = 0;  // scene column drawn at the picture's left edge, 0..width-1
    int objectX = 0;    // object's top-left corner in the picture
    int objectY = 0;
};
Placement place(uint64_t index, double contentFps, double pixelsPerSecond, int width, int height,
                int objectSize);

// Triangle wave: position on [0, span] after travelling `distance` from 0, bouncing at both ends.
double bounce(double distance, double span);

} // namespace lowlat::motion
