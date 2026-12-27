// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An item's use (pick-up) sound, FUN_004c17f0: game.exe's answers on made-up rows
// (item_use_sound_cases.inc, tools/emu/item_use_sound.py) against d2d's item_sound(use = true).
// No game data.
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <item_text.hpp>

#include <cstdio>
#include <exception>
#include <iterator>
#include <string>

namespace {

struct Sounds { int drop, use; };

struct Case {
    int has_base;
    Sounds base;
    int quality, index;
    Sounds uniques[3], sets[3];
    int sound;
};

constexpr Case kCases[] = {
#include "item_use_sound_cases.inc"
};

// A table's sound column as d2d holds it: a name, empty where game.exe's row has no id above 0.
std::string name_of(int id) { return id > 0 ? "snd" + std::to_string(id) : std::string{}; }

}  // namespace

// Every frozen case; fails when d2d's answer differs.
int main() try {
    int bad = 0;
    for (const auto& row : kCases) {
        d2d::game::GameData data;
        if (row.has_base != 0) data.rules.item_info["itm"] = { .drop_sound = name_of(row.base.drop), .use_sound = name_of(row.base.use) };
        for (const auto& sounds : row.uniques) data.unique_sounds.push_back({ name_of(sounds.drop), name_of(sounds.use), 0 });
        for (const auto& sounds : row.sets) data.set_sounds.push_back({ name_of(sounds.drop), name_of(sounds.use), 0 });
        const d2d::d2s::Item item{ .code = "itm", .quality = row.quality, .set_id = row.index, .unique_id = row.index };
        const auto got = d2d::game::item_sound(data, item, true);
        if (got != name_of(row.sound)) {
            std::fprintf(stderr, "quality %d row %d: d2d '%s', game.exe %d\n", row.quality, row.index, got.c_str(), row.sound);
            ++bad;
        }
    }
    std::printf("%zu cases, %d differ\n", std::size(kCases), bad);
    return bad == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
