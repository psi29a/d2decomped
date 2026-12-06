// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: txt
// txt::ColumnAudit (components/txt/txt.hpp): a column read by name that the
// table lacks reads "" and is noted once, with the table's file; a probe
// through col() isn't; an inner audit takes the notes until it ends; with
// no audit nothing is kept.
#include <txt.hpp>

#include <cassert>
#include <cstdio>
#include <exception>
#include <span>
#include <string_view>

namespace {

d2d::txt::Table table(std::string_view text, const char* file) {
    return d2d::txt::Table(std::as_bytes(std::span(text.data(), text.size())), false, file);
}

}  // namespace

int main() try {
    const auto weapons = table("name\tcode\r\nAxe\taxe\r\n", "weapons.txt");
    static_cast<void>(weapons.get(0, "BetterGem"));   // no audit: nothing kept, nothing to check
    {
        const d2d::txt::ColumnAudit audit;
        const auto code = weapons.get(0, "code");
        const auto better_gem = weapons.get(0, "BetterGem");
        const auto lower_case = weapons.get(0, "bettergem");
        const auto probed = weapons.get(0, weapons.col("Torso"));
        assert(code == "axe" && better_gem.empty() && lower_case.empty() && probed.empty());
        assert(audit.missed().size() == 2);
        assert(audit.missed()[0].file == "weapons.txt" && audit.missed()[0].column == "BetterGem");
        {
            const d2d::txt::ColumnAudit inner;
            static_cast<void>(weapons.get(0, "Legs"));
            assert(inner.missed().size() == 1);
        }
        static_cast<void>(weapons.get(0, "BetterGem"));
        assert(audit.missed().size() == 2);
        const auto unnamed = table("Stat\tID\r\nstrength\t0\r\n", "");
        static_cast<void>(unnamed.get(0, "descfunc"));
        assert(audit.missed().size() == 3 && audit.missed()[2].file == "Stat");   // an unnamed table goes by its first column
    }
    std::puts("txt column audit: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_txt_column_audit: %s\n", error.what());
    return 1;
}
