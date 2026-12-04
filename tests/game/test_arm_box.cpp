// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The worn item an inventory body-slot box picks (FUN_00487230, rules::arm_box_item; tools/emu/arm_box.py runs
// game.exe's on every hand kind): a two-hander shows from its own box, and from the empty hand's only while a
// store's repair button is on; a bow's quiver and the bow each their own; a sword and a shield each their own.
// Needs the game data; SKIPs without it.

#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <wear.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>

namespace fs = std::filesystem;
using namespace d2d::game;
namespace body = d2d::d2s::body_location;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    const auto& tables = data->rules;
    const auto worn = [](const std::string& code, int slot) {
        d2d::d2s::Item item;
        item.code = code;
        item.location = d2d::d2s::item_location::kEquipped;
        item.slot = slot;
        return item;
    };
    const auto pick = [&](int slot, const d2d::d2s::Item* right, const d2d::d2s::Item* left, bool repairing) {
        const d2d::d2s::Item* in_slot = slot == body::kRightArm ? right : slot == body::kLeftArm ? left : nullptr;
        return d2d::rules::arm_box_item(tables, slot, in_slot, right, left, false, repairing);
    };
    // A two-handed sword in the right hand: its box shows it; the empty left box only while repairing.
    const auto sword = worn("2hs", body::kRightArm);
    assert(pick(body::kRightArm, &sword, nullptr, false) == &sword);
    assert(pick(body::kLeftArm, &sword, nullptr, false) == nullptr);
    assert(pick(body::kLeftArm, &sword, nullptr, true) == &sword);
    // The same in the left hand: the empty right box.
    const auto left_sword = worn("2hs", body::kLeftArm);
    assert(pick(body::kRightArm, nullptr, &left_sword, false) == nullptr && pick(body::kRightArm, nullptr, &left_sword, true) == &left_sword);
    // A short bow and its arrows, a crossbow and its bolts: each box its own.
    const auto bow = worn("sbw", body::kRightArm), arrows = worn("aqv", body::kLeftArm);
    assert(pick(body::kLeftArm, &bow, &arrows, false) == &arrows && pick(body::kRightArm, &bow, &arrows, false) == &bow);
    const auto crossbow = worn("lxb", body::kRightArm), bolts = worn("cqv", body::kLeftArm);
    assert(pick(body::kLeftArm, &crossbow, &bolts, true) == &bolts);
    // A short sword and a buckler: not two-handed, each its own.
    const auto short_sword = worn("ssd", body::kRightArm), buckler = worn("buc", body::kLeftArm);
    assert(pick(body::kLeftArm, &short_sword, &buckler, false) == &buckler);
    // A box off the hands: its own item, the hands whatever they hold.
    const auto helm = worn("cap", body::kHead);
    assert(d2d::rules::arm_box_item(tables, body::kHead, &helm, &sword, nullptr, false, true) == &helm);
    std::printf("OK: an arm box picks a two-hander from the empty hand only while repairing; bows, quivers, shields their own\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_arm_box: %s\n", error.what());
    return 1;
}
