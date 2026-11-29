// Checks the generator's hitch schedule (hitch.h): a hitch shows one picture a refresh longer and the
// next a refresh shorter (3-1 at 30 fps in 60 Hz), the grid is the same after it, and bursts come where
// they were asked for.
#include "hitch.h"

#include <cstdio>
#include <map>
#include <vector>

using namespace lowlat::hitch;

namespace {

int failures = 0;

#define CHECK(cond)                                                    \
    do {                                                               \
        if (!(cond)) {                                                 \
            std::printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
            ++failures;                                                \
        }                                                              \
    } while (0)

// How many refreshes each picture is shown, in order.
std::vector<int> holds(const Schedule& s, int64_t hold, int64_t refreshes)
{
    std::map<int64_t, int> shown;
    for (int64_t f = 1; f <= refreshes; ++f) ++shown[(effective(f, s, hold) - 1) / hold];
    std::vector<int> out;
    for (const auto& [picture, n] : shown) out.push_back(n);
    return out;
}

void noHitchesIsUnchanged()
{
    for (int64_t f = 1; f < 1000; ++f) CHECK(effective(f, Schedule{}, 2) == f);
    for (int64_t f = 1; f < 1000; ++f) CHECK(effective(f, Schedule{240, 36}, 1) == f);  // 60 fps content
}

void oneHitchIsThreeThenOne()
{
    const auto h = holds(Schedule{240, 0}, 2, 400);
    std::vector<int> odd;
    for (size_t i = 0; i < h.size(); ++i)
        if (h[i] != 2) odd.push_back(int(i));
    CHECK(odd.size() == 2);
    if (odd.size() == 2) {
        CHECK(h[odd[0]] == 3);
        CHECK(h[odd[1]] == 1);
        CHECK(odd[1] == odd[0] + 1);
    }
    // After it the pictures start where they always did.
    for (int64_t f = 260; f < 400; ++f) CHECK(effective(f, Schedule{240, 0}, 2) == f);
}

void pairGivesTwoHitches()
{
    const Schedule s{240, 18};
    int threes = 0, ones = 0;
    for (int n : holds(s, 2, 470)) {
        if (n == 3) ++threes;
        if (n == 1) ++ones;
    }
    CHECK(threes == 2);
    CHECK(ones == 2);
    CHECK(isHitch(241, s, 2));      // first picture start at or after 240
    CHECK(isHitch(259, s, 2));      // 258 -> 259
    CHECK(!isHitch(240, s, 2));
    CHECK(isHitch(481, s, 2));
    CHECK(effective(241, s, 2) == 240);
}

// Even bursts are early (1-3): the picture at the hitch is shown once, the next three times.
void evenBurstsAreEarly()
{
    const Schedule s{240, 0};
    const auto h = holds(s, 2, 700);
    std::vector<int> odd;
    for (size_t i = 0; i + 1 < h.size(); ++i)
        if (h[i] != 2) odd.push_back(int(i));
    CHECK(odd.size() == 4);  // 3-1 at burst 1, 1-3 at burst 2
    if (odd.size() == 4) {
        CHECK(h[odd[0]] == 3 && h[odd[1]] == 1);
        CHECK(h[odd[2]] == 1 && h[odd[3]] == 3);
    }
    CHECK(effective(482, s, 2) == 483);
    // Each refresh of a picture can show the time it was first shown.
    for (int64_t f = 1; f < 700; ++f) {
        const int64_t content = (effective(f, s, 2) - 1) / 2 * 2 + 1;
        const int64_t first = firstShown(content, s, 2);
        CHECK(first <= f);
        CHECK(f - first <= 2);
        if (f > 1) {
            const int64_t before = (effective(f - 1, s, 2) - 1) / 2 * 2 + 1;
            if (before == content) CHECK(firstShown(before, s, 2) == first);
            else CHECK(first == f);  // a new picture starts here
        }
    }
    for (int64_t f = 490; f < 700; ++f) CHECK(effective(f, s, 2) == f);
}

}  // namespace

int main()
{
    noHitchesIsUnchanged();
    oneHitchIsThreeThenOne();
    pairGivesTwoHitches();
    evenBurstsAreEarly();
    if (failures) {
        std::printf("%d failure(s)\n", failures);
        return 1;
    }
    std::printf("hitch_test: ok\n");
    return 0;
}
