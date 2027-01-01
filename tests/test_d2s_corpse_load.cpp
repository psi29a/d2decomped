// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s
// A save's corpse list as game.exe's own loader reads it (FUN_0056a830 -> FUN_005335e0 -> FUN_00531210), over the
// same made-up bytes d2d::d2s::parse_corpse is given: how far it reads, the items, their places and what is socketed
// in them, from tests/d2s_corpse_load_cases.inc (tools/emu/d2s_corpse_load.py inc).
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <d2s_write.hpp>

#include <cstddef>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
#include <vector>

namespace {

// `items`: "mode+socketed" for each, in the file's order.
struct Case { std::string_view bytes; std::size_t read; int corpses; std::string_view items; };

const Case kCases[] = {
#include "d2s_corpse_load_cases.inc"
};

// A lower-case hex digit's value.
auto nibble(char digit) -> int { return digit <= '9' ? digit - '0' : digit - 'a' + 10; }

}  // namespace

// Each case's section after a made-up character's empty item list, read as FUN_0056a830 reads it.
int main() try {
    using namespace d2d::d2s;
    const ItemTables tables;
    Header header;
    header.name = "Corpse";
    header.level = 1;
    // A classic character's file with no item, cut after its empty item list: the corpse section comes next.
    auto head = write_save({}, header, Stats{}, {}, tables, nullptr, nullptr, nullptr);
    head.resize(parse_stats(head, tables).items_at + 4);
    int checked = 0;
    for (const auto& one : kCases) {
        auto save = head;
        for (std::size_t at = 0; at + 1 < one.bytes.size(); at += 2) save.push_back(std::byte(nibble(one.bytes[at]) << 4 | nibble(one.bytes[at + 1])));
        const auto corpse = parse_corpse(save, tables);
        std::string items;
        bool socketed_well = true;
        for (const auto& item : corpse.items) {
            if (!items.empty()) items += ' ';
            items += std::to_string(item.location) + "+" + std::to_string(item.socketed_items.size());
            for (const auto& part : item.socketed_items) socketed_well = socketed_well && part.location == item_location::kSocketed;
        }
        if (corpse.begin != head.size() || corpse.end - corpse.begin != one.read || corpse.has != (one.corpses == 1) || items != one.items || !socketed_well) {
            std::fprintf(stderr, "test_d2s_corpse_load: case %d reads %zu [%s], game.exe %zu [%s]\n", checked, corpse.end - corpse.begin, items.c_str(), one.read,
                         std::string(one.items).c_str());
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d corpse lists read as game.exe does\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_d2s_corpse_load: %s\n", error.what());
    return 1;
}
