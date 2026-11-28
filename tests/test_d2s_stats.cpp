// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s mpq compcode
// A save's character stats after "gf" (d2s::detail::write_stat_list,
// FUN_00569540): game.exe's bytes for random ItemStatCost CSv widths, params
// and signs and random stat lists (tests/d2s_stats_cases.inc, by
// tools/emu/d2s_stats_write.py): an unsigned value held to 0 .. 2^w - 1, a
// signed one to its range, 32 bits and more as the i32 (its sign repeated),
// a stat without CSvBits left out, the list's order kept.
#include <d2s_items.hpp>
#include <d2s_write.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <vector>

namespace {

struct Row { int bits, param, is_signed; };
struct Listed { int stat, param; long long value; };
struct Case { Row rows[24]; Listed entries[16]; int bytes[96]; };

const Case kCases[] = {
#include "d2s_stats_cases.inc"
};

}  // namespace

int main() try {
    using namespace d2d::d2s;
    int checked = 0;
    for (const auto& one : kCases) {
        ItemTables tables;
        tables.stats.resize(24);
        for (std::size_t stat = 0; stat < 24; ++stat) {
            tables.stats[stat].csv_bits = one.rows[stat].bits;
            tables.stats[stat].csv_param = one.rows[stat].param;
            tables.stats[stat].csv_signed = one.rows[stat].is_signed != 0;
        }
        std::vector<detail::StatEntry> entries;
        for (const auto& entry : one.entries) {
            if (entry.stat < 0) break;
            entries.push_back({ entry.stat, entry.param, std::int32_t(std::uint32_t(entry.value)) });
        }
        detail::BitWriter writer;
        writer.write('g', 8); writer.write('f', 8);
        detail::write_stat_list(writer, tables, entries);
        writer.align();
        std::vector<int> want;
        for (const int byte : one.bytes) {
            if (byte < 0) break;
            want.push_back(byte);
        }
        bool same = want.size() == writer.out.size();
        for (std::size_t k = 0; same && k < want.size(); ++k) same = int(writer.out[k]) == want[k];
        if (!same) {
            std::fprintf(stderr, "test_d2s_stats: case %d: %zu bytes, game.exe %zu\n", checked, writer.out.size(), want.size());
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d FUN_00569540 stat lists as game.exe writes them\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_d2s_stats: %s\n", error.what());
    return 1;
}
