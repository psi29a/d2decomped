// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: mpq dcc
// Parse real DCC sprites and verify structure + decoded pixels. The GargoyleTrap's NU directions need
// more cells than game.exe's cell table holds before its frame records (0x94d8a8..0x969020, 0x14 bytes a
// cell): game.exe zeroes the records and draws nothing (bugs.md 152), and so do these frames.
#include <dcc.hpp>
#include <mpq.hpp>

#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <set>

namespace fs = std::filesystem;

int main() try {
    const char* env = std::getenv("D2_MPQ_DIR");
    const fs::path dir = env ? fs::path(env)
        : fs::path(std::getenv("HOME") ? std::getenv("HOME") : "")
            / "Workspace/private/diablo2";
    const auto d2char = dir / "d2char.mpq";
    if (!fs::exists(d2char)) {
        std::printf("SKIP: %s not found\n", d2char.string().c_str());
        return D2D_TEST_SKIPPED;
    }

    d2d::mpq::Archive archive(d2char);

    // Small light overlay — a good bit-decoder canary (~2 KB compressed).
    {
        const auto raw = archive.read(R"(data\global\CHARS\SO\S1\SOS1LITBLHTH.dcc)");
        d2d::dcc::Sprite sprite(raw);
        std::printf("SOS1LITBL: dirs=%u frames=%d\n",
                    unsigned(sprite.directions()), sprite.frames_per_direction());
        assert(sprite.directions() > 0);
        assert(sprite.frames_per_direction() > 0);
        std::set<std::uint64_t> pictures;                          // each frame has a number of its own (picture.hpp)
        for (const auto& frame : sprite.frames()) pictures.insert(frame.picture.number);
        assert(pictures.size() == sprite.frames().size());
        for (const auto& frame : sprite.frames()) {
            assert(frame.width > 0 && frame.height > 0);
            assert(frame.pixels.size() == std::size_t(frame.width) * frame.height);
        }
        // At least one frame has non-transparent pixels.
        bool any = false;
        for (const auto& frame : sprite.frames()) {
            if (std::any_of(frame.pixels.begin(), frame.pixels.end(),
                            [](auto pixel){ return pixel != 0; })) { any = true; break; }
        }
        assert(any);
    }

    // Bigger sprite — a Barbarian head equipped with a helm.
    // Exercises equal-cells + raw-pixel paths across all directions.
    {
        const auto raw = archive.read(R"(data\global\CHARS\BA\HD\BAHDHLMTWHTH.dcc)");
        d2d::dcc::Sprite sprite(raw);
        std::printf("BAHDHLMTW: dirs=%u frames=%d\n",
                    unsigned(sprite.directions()), sprite.frames_per_direction());
        assert(sprite.directions() > 0 && sprite.frames_per_direction() > 0);
        std::size_t total_painted = 0;
        for (const auto& frame : sprite.frames()) {
            assert(frame.pixels.size() == std::size_t(frame.width) * frame.height);
            total_painted += std::size_t(std::count_if(
                frame.pixels.begin(), frame.pixels.end(),
                [](auto pixel){ return pixel != 0; }));
        }
        std::printf("BAHDHLMTW: total painted pixels = %zu\n", total_painted);
        assert(total_painted > 100);
    }

    if (const auto d2data = dir / "d2data.mpq"; fs::exists(d2data)) {
        const d2d::mpq::Archive data(d2data);
        const d2d::dcc::Sprite trap(data.read(R"(data\global\monsters\GT\TR\GTTRLITNUHTH.dcc)"));
        assert(trap.directions() > 0);
        for (const auto& frame : trap.frames()) assert(frame.width == 0 && frame.height == 0 && frame.pixels.empty());
        std::printf("GTTRLITNU: %u directions, every frame empty\n", unsigned(trap.directions()));
    }

    std::printf("OK\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
