// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s
// A whole .d2s made from nothing (d2s::write_save; FUN_00569ad0) for made-up
// characters: game.exe's size and checksum, and its readers' ends of the
// merc's and the golem's sections (FUN_0056ac10, FUN_0056ae50), from
// tests/d2s_whole_file_cases.inc (tools/emu/d2s_whole_file.py inc). Past
// 0x2000 bytes game.exe ends its process: d2d writes the file whole, and
// reads it back.
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <d2s_write.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <exception>
#include <optional>
#include <string>
#include <vector>

namespace {

struct Case { int expansion, items, corpse, merc, golem; std::uint32_t size, checksum, merc_end, golem_end; };

const Case kCases[] = {
#include "d2s_whole_file_cases.inc"
};

constexpr int kPlayer = 1, kCorpse = 2, kMerc = 3, kGolem = 4;   // which list an item is in

auto made_item(int index, int which) -> d2d::d2s::Item {
    d2d::d2s::Item item;
    item.identified = item.simple = true;
    item.column = index % 10;
    item.row = index / 10 % 4;
    item.panel = 1;
    if ((index + which) % 3 == 0) {
        item.code = "ear";
        item.ear_class = index % 7;
        item.ear_level = 1 + index % 99;
        for (int letter = 0; letter <= (index * 5 + which) % 15; ++letter) item.owner += char('A' + (index + letter) % 26);
    } else item.code = "hp" + std::to_string(1 + index % 5);
    return item;
}

auto made_list(int count, int which) -> std::vector<d2d::d2s::Item> {
    std::vector<d2d::d2s::Item> items;
    items.reserve(std::size_t(count));
    for (int index = 0; index < count; ++index) items.push_back(made_item(index, which));
    return items;
}

auto same_item(const d2d::d2s::Item& read, const d2d::d2s::Item& made) -> bool {
    return read.code == made.code && read.owner == made.owner && read.ear_level == made.ear_level && read.column == made.column && read.row == made.row;
}

auto same_items(const std::vector<d2d::d2s::Item>& read, const std::vector<d2d::d2s::Item>& made) -> bool {
    return std::ranges::equal(read, made, same_item);
}

}  // namespace

int main() try {
    using namespace d2d::d2s;
    const ItemTables tables;
    int checked = 0, past_limit = 0;
    for (const auto& one : kCases) {
        Header header;
        header.name = "Whole";
        header.status = one.expansion ? 0x20 : 0;
        header.cls = std::uint8_t(one.items % 5);
        header.level = std::uint8_t(1 + one.items % 99);
        if (one.merc >= 0) { header.merc_seed = 0x1234; header.merc_name = 3; header.merc_type = 5; header.merc_exp = 777; }
        Stats stats;
        for (int skill = 0; skill < 30; ++skill) stats.skills[std::size_t(skill)] = std::uint8_t((skill * 7 + one.items) % 50);
        const auto items = made_list(one.items, kPlayer), corpse = made_list(std::max(one.corpse, 0), kCorpse), merc = made_list(std::max(one.merc, 0), kMerc);
        const std::optional<Item> golem = one.golem ? std::optional<Item>(made_item(0, kGolem)) : std::nullopt;
        const auto out = write_save({}, header, stats, items, tables, one.corpse < 0 ? nullptr : &corpse, &merc, &golem);

        const auto merc_read = parse_merc(out, tables);
        const auto golem_read = parse_golem(out, tables);
        bool same = same_items(parse_items(out, tables), items) && same_items(parse_corpse(out, tables).items, corpse) && same_items(merc_read.items, merc)
                    && golem_read.item.has_value() == golem.has_value() && (!golem || !golem_read.item || same_item(*golem_read.item, *golem)) && golem_read.end == out.size();
        if (one.size == 0) {
            same = same && out.size() > 0x2000;
            ++past_limit;
        } else {
            std::uint32_t checksum = 0;
            std::memcpy(&checksum, out.data() + 0x0C, sizeof checksum);
            same = same && out.size() == one.size && checksum == one.checksum && merc_read.end == one.merc_end && golem_read.end == one.golem_end;
        }
        // Written again over itself, as every later save is: the same bytes.
        same = same && write_save(out, header, stats, items, tables, &corpse, one.expansion ? &merc : nullptr, one.expansion ? &golem : nullptr) == out;
        if (!same) {
            std::fprintf(stderr, "test_d2s_whole_file: %d items, corpse %d, merc %d, golem %d: %zu bytes, game.exe's %u\n", one.items, one.corpse, one.merc, one.golem, out.size(), unsigned(one.size));
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d whole saves as game.exe writes them, %d of them past its 0x2000 bytes\n", checked, past_limit);
    return past_limit > 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_d2s_whole_file: %s\n", error.what());
    return 1;
}
