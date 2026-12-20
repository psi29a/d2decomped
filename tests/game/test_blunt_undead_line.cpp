// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A blunt weapon's hover (FUN_004e60a0 -> FUN_004e48b0): with no item_undeaddamage_percent (stat 122) of its
// own, "+50% Damage to Undead" leads the property block's string, so it shows under the item's other
// properties; a club with no mods gets the block for it alone. Needs the 1.14d game data.

#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_text.hpp>

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <string_view>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

d2d::d2s::Item item_of(const std::string& code, int quality = 2) {
    d2d::d2s::Item item;
    item.code = code;
    item.identified = true; item.quality = quality; item.defense = -1;
    item.durability = item.max_durability = 10;
    return item;
}

bool shows(const std::vector<TextLine>& lines, std::string_view text) {
    return std::ranges::any_of(lines, [&](const TextLine& line) { return line.text.find(text) != std::string::npos; });
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: no d2data.mpq (D2_MPQ_DIR)"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    // Its parts from the loaded string tables, so any language's 1.14d data reads the same.
    const std::string undead = string_id(*data, 0xfa2) + "50" + string_id(*data, 0xfa1) + string_id(*data, 0xf9b) + string_id(*data, 0xde2);
    const std::string_view line_text = undead;
    const auto club = item_lines(*data, item_of("clb"), 1);
    assert(club.back().text == line_text && club.back().colour == kTextBlue);
    auto mace = item_of("mac", 4);
    mace.props.push_back({ d2d::d2s::kStr, 0, 5 });
    const auto magic = item_lines(*data, mace, 1);
    // Under the mod's own line: the last line, after another blue one.
    assert(magic.size() >= 2 && magic.back().text == line_text && magic.back().colour == kTextBlue);
    assert(magic[magic.size() - 2].colour == kTextBlue && magic[magic.size() - 2].text != line_text);
    mace.props.push_back({ d2d::d2s::kUndeadDamagePercent, 0, 30 });
    assert(!shows(item_lines(*data, mace, 1), line_text));
    assert(!shows(item_lines(*data, item_of("ssd"), 1), line_text));
    std::puts("OK: blunt weapons carry +50% Damage to Undead unless their own mod says otherwise (FUN_004e48b0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_blunt_undead_line: %s\n", error.what());
    return 1;
}
