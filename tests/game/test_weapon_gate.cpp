// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The skills' weapon-type gate (FUN_00643f80 / FUN_00643d90, FUN_00647960's status 2) with the real Skills.txt and ItemTypes:
// one hand fits set a (itypea / etypea) and the other set b (itypeb / etypeb), either way round. Holy Shield (itypea1 shld,
// no set b) needs a shield in either hand; Double Swing (mele / mele) two melee weapons; Dragon Claw (h2h / h2h) two
// claws; a skill with no set (Fire Bolt) takes anything. A bow or crossbow also needs its quiver, not empty, in the other
// hand (Attack: stat 0x9d on either does), a broken one only Attack.

#include <character.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <initializer_list>
#include <string>
#include <utility>

using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data) { std::printf("FAIL: load_game_data failed\n"); return 1; }
    if (!data->patched) { std::printf("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }
    // weapon_gate.py's codes: a suffix "0" quantity 0 (else 50), "!" broken (0x100), "9" stat 0x9d.
    const auto worn_by = [](std::initializer_list<std::pair<const char*, int>> worn, int wielded_slot) {
        Character character;
        for (const auto& [code, slot] : worn) {
            if (!*code) continue;
            const std::string written(code);
            d2d::d2s::Item item;
            item.code = written.substr(0, 3); item.location = d2d::d2s::item_location::kEquipped; item.slot = slot; item.wielded = slot == wielded_slot;
            item.quantity = written.ends_with('0') ? 0 : 50;
            if (written.ends_with('!')) item.flags |= 0x100u;
            if (written.ends_with('9')) item.props.push_back({ .stat = 0x9d, .param = 0, .value = 1 });
            character.items.push_back(std::move(item));
        }
        return character;
    };
    const auto gate_id = [&](int skill_id, std::initializer_list<std::pair<const char*, int>> worn, int wielded_slot) {
        return weapon_gate(*data, worn_by(worn, wielded_slot), *data->skills.get(skill_id));
    };
    const auto gate = [&](const char* skill, std::initializer_list<std::pair<const char*, int>> worn, int wielded_slot = 0) {
        return weapon_gate(*data, worn_by(worn, wielded_slot), *data->skills.get(data->skills.by_name.at(skill)));
    };
    constexpr int kRight = d2d::d2s::body_location::kRightArm, kLeft = d2d::d2s::body_location::kLeftArm;
    // Holy Shield: a shield in either hand.
    assert(gate("Holy Shield", { { "ssd", kRight }, { "buc", kLeft } }) && gate("Holy Shield", { { "buc", kRight } }));
    assert(!gate("Holy Shield", { { "ssd", kRight } }) && !gate("Holy Shield", { { "ssd", kRight }, { "ssd", kLeft } }) && !gate("Holy Shield", {}));
    // Double Swing: two melee weapons; one, or bare hands, fail: an empty hand passes only with set b's itype1 empty
    // (0x643dd8), and Double Swing's is mele.
    assert(gate("Double Swing", { { "ssd", kRight }, { "hax", kLeft } }) && !gate("Double Swing", { { "ssd", kRight } }) && !gate("Double Swing", {}));
    // Dragon Claw: two claws; bare hands fail too.
    assert(gate("Dragon Claw", { { "ktr", kRight }, { "ktr", kLeft } }) && !gate("Dragon Claw", { { "ktr", kRight }, { "buc", kLeft } }) && !gate("Dragon Claw", {}));
    // Left Hand Throw (thro, no set b): the wielded weapon's hand counts as empty (0x643fdd), so the other hand must hold
    // the throwing weapon; one not wielded still counts. Left Hand Swing (weap, not tpot; no set b) with one weapon,
    // wielded, passes as bare hands (0x643dc2).
    assert(gate("Left Hand Throw", { { "tax", kRight }, { "tax", kLeft } }, kRight) && !gate("Left Hand Throw", { { "tax", kRight } }, kRight));
    assert(gate("Left Hand Throw", { { "tax", kRight } }) && !gate("Left Hand Throw", { { "ssd", kRight }, { "tax", kLeft } }, kLeft));
    assert(gate("Left Hand Swing", { { "ssd", kRight }, { "hax", kLeft } }, kRight) && gate("Left Hand Swing", { { "ssd", kRight } }, kRight));
    // Smite: a shield too; Fire Bolt: no set.
    assert(gate("Smite", { { "buc", kLeft } }) && !gate("Smite", { { "ssd", kRight } }) && gate("Fire Bolt", {}));
    // Multiple Shot: a bow with its quiver; an empty one, bolts or none fail.
    assert(gate("Multiple Shot", { { "sbw", kRight }, { "aqv", kLeft } }) && !gate("Multiple Shot", { { "sbw", kRight }, { "aqv0", kLeft } }));
    assert(!gate("Multiple Shot", { { "sbw", kRight }, { "cqv", kLeft } }) && !gate("Multiple Shot", { { "sbw", kRight } }));
    // game.exe's own answers (tools/emu/weapon_gate.py): every pair of hands for a skill of each
    // distinct weapon set, Left Hand Throw / Swing with each hand wielded.
    struct Case { int skill; const char* right; const char* left; int wielded; int usable; };
    static constexpr Case kCases[] = {
#include "weapon_gate_cases.inc"
    };
    int wrong = 0;
    for (const auto& row : kCases)
        if (gate_id(row.skill, { { row.right, kRight }, { row.left, kLeft } }, row.wielded) != (row.usable != 0)) {
            if (++wrong <= 10) std::printf("FAIL: skill %d right '%s' left '%s' wielded %d: game.exe %d\n", row.skill, row.right, row.left, row.wielded, row.usable);
        }
    assert(wrong == 0);
    std::printf("OK: the weapon-type gate as FUN_00643f80 / FUN_00643d90 (%zu cases)\n", sizeof(kCases) / sizeof(kCases[0]));
    return 0;
} catch (const std::exception& error) {
    std::printf("test_weapon_gate: %s\n", error.what());
    return 1;
}
