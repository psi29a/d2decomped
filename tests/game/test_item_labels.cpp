// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A tome's hover (FUN_0048cff0), an ear's name (FUN_0048c060, 0x48c28b) and where an owner's name goes (FUN_00484c90,
// FUN_00484d30). Needs the game data (English).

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
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

d2d::d2s::Item item_of(const std::string& code, int quality = 2) {
    d2d::d2s::Item item;
    item.code = code;
    item.identified = true;
    item.quality = quality;
    item.defense = -1;
    return item;
}

std::string joined(const std::vector<TextLine>& lines) {
    std::string text;
    for (const auto& line : lines) text += line.text + "|";
    return text;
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
    if (!data->patched || data->language != 0) { std::printf("SKIP: 1.14d's English tables\n"); return D2D_TEST_SKIPPED; }
    const auto text_of = [&](const d2d::d2s::Item& item, const HoverPlace& place = {}) { return joined(item_lines(*data, item, 1, nullptr, nullptr, place)); };

    auto tome = item_of("tbk");
    tome.quantity = 7;
    const auto in_bag = text_of(tome), in_stash = text_of(tome, { .storage_open = true }), in_store = text_of(tome, { .store_open = true });
    std::printf("%s\n%s\n", in_bag.c_str(), in_stash.c_str());
    assert(in_bag == "Tome of Town Portal|Insert Scrolls|Right Click to Use|Quantity: 7|");
    assert(in_stash == "Tome of Town Portal|Quantity: 7|" && in_store == in_stash);

    auto ear = item_of("ear");
    ear.owner = "Bess";
    ear.ear_class = 6;
    ear.ear_level = 42;
    const auto softcore = text_of(ear);
    ear.flags |= 0x8000u;
    const auto hardcore = text_of(ear);
    std::printf("%s\n", hardcore.c_str());
    assert(softcore.starts_with("Bess' Ear|Assassin|Level 42|") && hardcore.starts_with("Bess' Ear|Assassin|Level 42|Hardcore|"));

    // A runeword's base takes the name, a unique's name line does; an unidentified unique's none.
    const auto personal = [&](d2d::d2s::Item item) {
        item.personalized = true;
        item.owner = "Zed";
        return item_lines(*data, item, 1);
    };
    auto runeword = item_of("crs");
    runeword.runeword = true;
    runeword.runeword_id = 28;
    const auto word = personal(runeword);
    std::printf("%s\n", joined(word).c_str());
    assert(!word[0].text.starts_with("Zed's") && word[1].text.starts_with("Zed's "));
    auto unique = item_of("crs", 7);
    unique.unique_id = 0;
    assert(personal(unique)[0].text.starts_with("Zed's "));
    unique.identified = false;
    assert(!joined(personal(unique)).contains("Zed"));
    assert(personal(item_of("crs"))[0].text.starts_with("Zed's "));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_item_labels: %s\n", error.what());
    return 1;
}
