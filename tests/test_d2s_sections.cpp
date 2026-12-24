// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s
// A save's quests, waypoints and skills (d2s::write_save; FUN_00569320,
// FUN_005693e0, FUN_005696f0): game.exe's bytes (tests/d2s_sections_cases.inc,
// by tools/emu/d2s_sections_write.py) for random quest flags, waypoint records
// and base levels. Written over a template whose section bytes are junk:
// "Woo!" 6 0x12a, "WS" 1 0x50, each record's first word 0x102 and its slot's
// last 8 bytes zero whatever the template held; a record's bytes 7..15 are the
// template's; a skill byte at most MaxLvl.
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <d2s_write.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <vector>

namespace {

constexpr std::size_t kBlockAt = 0x14F, kBlockSize = 0x17A, kWaypointsAt = 0x279, kTemplateSize = 0x2FD;

struct Case { int max_level; int levels[30]; int block[kBlockSize]; int skills[32]; };

const Case kCases[] = {
#include "d2s_sections_cases.inc"
};

}  // namespace

int main() try {
    using namespace d2d::d2s;
    int checked = 0;
    for (const auto& one : kCases) {
        ItemTables tables;
        tables.max_level = one.max_level;
        std::vector<std::byte> original(kTemplateSize, std::byte{ 0xA5 });
        std::memcpy(original.data(), &kMagic, 4);
        Header header;
        header.name = "Sections";
        for (std::size_t difficulty = 0; difficulty < 3; ++difficulty) {
            for (std::size_t at = 0; at < 96; ++at) header.quests[difficulty][at] = std::uint8_t(one.block[10 + difficulty * 96 + at]);
            const std::size_t record = kWaypointsAt + 8 + difficulty * 24 - kBlockAt;
            for (std::size_t at = 0; at < 5; ++at) header.waypoints[difficulty][at] = std::uint8_t(one.block[record + 2 + at]);
            for (std::size_t at = 7; at < 16; ++at) original[kBlockAt + record + at] = std::byte(one.block[record + at]);
        }
        Stats stats;
        for (std::size_t skill = 0; skill < 30; ++skill) stats.skills[skill] = std::uint8_t(one.levels[skill]);
        const auto out = write_save(original, header, stats, {}, tables);
        bool same = out.size() > kTemplateSize + 4 + 32;
        for (std::size_t at = 0; same && at < kBlockSize; ++at) same = int(out[kBlockAt + at]) == one.block[at];
        std::size_t skills_at = kTemplateSize;
        while (skills_at + 1 < out.size() && !(out[skills_at] == std::byte{ 'i' } && out[skills_at + 1] == std::byte{ 'f' })) ++skills_at;
        for (std::size_t at = 0; same && at < 32; ++at) same = skills_at + at < out.size() && int(out[skills_at + at]) == one.skills[at];
        if (!same) {
            std::fprintf(stderr, "test_d2s_sections: case %d differs from game.exe\n", checked);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d quest, waypoint and skill sections as game.exe writes them\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_d2s_sections: %s\n", error.what());
    return 1;
}
