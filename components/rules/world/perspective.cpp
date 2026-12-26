// SPDX-License-Identifier: GPL-3.0-or-later
// perspective.hpp's bodies. A camera 3000 off the player's spot looking down at a fixed tilt, in 20-bit fixed point.
#include "perspective.hpp"

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>

namespace d2d::rules {
namespace {

constexpr int kUnits = 24, kAcross = 0x2d4, kDeeper = 0x376, kHigher = 0x4cc, kDistance = 3000;

struct Turned { std::int64_t across, down, deep; };   // the spot by the camera's axes

Turned turned(int spot_x, int spot_y) {
    const std::int64_t units_x = std::int64_t(spot_x) * kUnits >> 16, units_y = std::int64_t(spot_y) * kUnits >> 16;
    const std::int64_t down = (units_x + units_y) * kAcross;
    return { units_y - units_x, down, down * kDeeper };
}

// 0x880b6c's 0x2000 entries (FUN_0050dcd0), by the depth.
std::int64_t shrink(std::int64_t depth) {
    const int entry = int((depth - 0x1000) & 0x1fff) - 0x1000;
    return 0x2ee000 / (std::clamp(entry, 1 - kDistance, kDistance - 1) - kDistance);
}

}  // namespace

// FUN_0050dd60 (Direct3D's FUN_006b9860 is the same).
Projected project_ground(int spot_x, int spot_y, int height) {
    const auto [across, down, deep] = turned(spot_x, spot_y);
    const std::int64_t high = std::int64_t(height) * kHigher, scale = shrink((deep + (high << 9)) >> 20);
    return { int(across * scale * kAcross >> 20), int(((high * kDeeper - (down << 9)) >> 10) * scale >> 20) - 0x20 };
}

// FUN_0050de10: the feet 16 under the ground's own point, and the size from how high a mark 0x37400 over them stands.
ProjectedUnit project_unit(int spot_x, int spot_y, bool tall) {
    const auto [across, down, deep] = turned(spot_x, spot_y);
    const std::int64_t depth = deep >> 20, scale = shrink(depth), under = (-(down << 9)) >> 10, foot = under * scale >> 20;
    const std::int64_t reach = foot - ((under + 0x37400) * shrink(depth + 0x80) >> 20);
    return { { int(across * scale * kAcross >> 20), int(foot) - 0x10 }, int(reach * (tall ? kHigher : 0x466) >> 10) };
}

// FUN_004f66e0.
bool projected_at_all(int spot_x, int spot_y) {
    constexpr int kFarthest = 0x320000;
    return std::abs(spot_x) <= kFarthest && std::abs(spot_y) <= kFarthest;
}

// FUN_004670a0: not the projection's inverse, a guess at it. Its slope is by the 800-wide screen's half: a wider view
// keeps that, as the camera doesn't change with it.
std::array<int, 2> flat_cursor(int mouse_x, int mouse_y, int width) {
    const int flat_y = mouse_y - mouse_y / 0x28, half = std::min(width, 800) / 2;
    return { (0x28 - flat_y / 4) * (mouse_x - width / 2) / half + mouse_x, flat_y };
}

// project_ground without its rounding, a flat pixel 1/32 of a subtile's x less y and 1/16 of their sum.
Projection plane_projection(double foot, double along, double down) {
    constexpr double kFixed = 1 << 20, kNear = 1024;
    constexpr double kSize = kUnits * kAcross * kNear / kFixed / 16, kHeight = double(kHigher) * kDeeper / 1024 * kNear / kFixed;
    constexpr double kDepthDown = double(kUnits) / 8 * kAcross * kDeeper / kFixed, kDepthUp = double(kHigher) * 512 / kFixed;
    // On the ground y_ground = foot + along x + down y, so high = y_ground - y.
    const std::array<double, 3> ground{ along, down, foot }, high{ along, down - 1, foot };
    Projection out{ kDistance * kSize, 0, 0 };
    for (std::size_t term = 0; term < 3; ++term) {
        out[3 + term] = kDistance * (kSize * ground[term] - kHeight * high[term]);
        out[6 + term] = (term == 2 ? kDistance : 0) - kDepthDown * ground[term] - kDepthUp * high[term];
    }
    return out;
}

}  // namespace d2d::rules
