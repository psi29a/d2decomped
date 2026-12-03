// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// An item name's colours and formats as game.exe builds them. FUN_0048c060:
// a quest item (Items +0x12a) puts colour code 4 (gold) in its name, 1 (red)
// when it checks its difficulty (+0x12b) and was made in an easier one; the
// formats LowqualityFormat / HiqualityFormat / MagicFormat / RareFormat
// through FUN_0048be80; "Gemmed" on a normal item with a filled socket.
// FUN_0048dd90: red when broken (0x100), white unidentified on an NPC's
// shelf, "Right Click to Open" (gold) under a stored Horadric Cube.
// FUN_004527d0: the floor label gold for a quest item. Needs the game data.

#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <item_text.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

d2d::d2s::Item item_of(const std::string& code, int quality = 2) {
    d2d::d2s::Item item;
    item.code = code;
    item.identified = true; item.quality = quality; item.defense = -1;
    return item;
}

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::printf("SKIP: 1.14d's tables: set D2_PATCH_INSTALLER\n"); return D2D_TEST_SKIPPED; }

    // Quest items: gold, whatever the quality's colour; Wirt's Leg not.
    const auto cube = item_lines(*data, item_of("box"), 1);
    assert(cube.front().colour == kTextGold && cube.front().text == "Horadric Cube");
    const auto leg = item_lines(*data, item_of("leg"), 1);
    assert(leg.front().colour == kTextWhite);
    // Made in Normal (stat 356 0), read in Nightmare: red, the leg too (0x48cb4b comes first).
    auto staff = item_of("hst");
    staff.quest_difficulty = 0;
    assert(item_lines(*data, staff, 1, nullptr, nullptr, { 1 }).front().colour == kTextRed);
    assert(item_lines(*data, staff, 1, nullptr, nullptr, { 0 }).front().colour == kTextGold);
    auto old_leg = item_of("leg");
    old_leg.quest_difficulty = 0;
    assert(item_lines(*data, old_leg, 1, nullptr, nullptr, { 2 }).front().colour == kTextRed);

    // The Horadric Cube stored, no NPC panel: "Right Click to Open" at the
    // bottom, gold; not with a store open, not on the cursor.
    auto stored = item_of("box");
    stored.location = d2d::d2s::item_location::kStored;
    const auto opened = item_lines(*data, stored, 1);
    assert(opened.back().text == string_id(*data, 0x89c) && opened.back().colour == kTextGold);
    assert(item_lines(*data, stored, 1, nullptr, nullptr, { 0, true }).back().text != string_id(*data, 0x89c));
    stored.location = d2d::d2s::item_location::kCursor;
    assert(item_lines(*data, stored, 1).back().text != string_id(*data, 0x89c));
    auto scroll = item_of("bkd");
    scroll.location = d2d::d2s::item_location::kStored;
    assert(item_lines(*data, scroll, 1).back().text == string_id(*data, 0x89d));

    // The floor label: gold for a quest item, the quality's otherwise.
    assert(item_label(*data, item_of("box"), 0).colour == kTextGold);
    assert(item_label(*data, item_of("ssd", 4), 0).colour == kTextBlue);

    // Broken (item flag 0x100): red, even magic.
    auto broken = item_of("ssd", 4);
    broken.suffix = 1;
    broken.flags |= 0x100;
    assert(item_lines(*data, broken, 1).front().colour == kTextRed);
    // Unidentified on an NPC's shelf: white; in the player's inventory, blue.
    auto unid = item_of("ssd", 4);
    unid.identified = false;
    assert(item_lines(*data, unid, 1, nullptr, nullptr, { 0, true, true }).front().colour == kTextWhite);
    assert(item_lines(*data, unid, 1, nullptr, nullptr, { 0, true, false }).front().colour == kTextBlue);

    // The formats: MagicFormat "%0 %1 %2" (an empty prefix leaves its space),
    // HiqualityFormat with "Superior", "Gemmed" with a filled socket.
    const std::string base = "Short Sword";
    auto suffixed = item_of("ssd", 4);
    suffixed.suffix = 1;
    const auto magic = item_lines(*data, suffixed, 1);
    assert(magic.front().text.starts_with(" " + base + " "));
    assert(item_lines(*data, item_of("ssd", 3), 1).front().text == string_id(*data, 0x6bf) + " " + base);
    auto gemmed = item_of("ssd");
    gemmed.socketed = true; gemmed.sockets = 2;
    gemmed.socketed_items.push_back(item_of("gsr"));
    assert(item_lines(*data, gemmed, 1).front().text == string_id(*data, 0x6c0) + " " + base);
    gemmed.socketed_items.clear();
    assert(item_lines(*data, gemmed, 1).front().text == base);
    std::printf("item name colours: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_item_name_colours: %s\n", error.what());
    return 1;
}
