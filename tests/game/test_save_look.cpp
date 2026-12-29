// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The save's look from what's worn (GameData::look_of, LookTarget::save):
// FUN_0063e510 -> FUN_0063da70 puts FUN_0063c050's component-5 item on RH
// and its component-6 item on LH, whichever hand holds it; a crossbow is on
// LH too unless the player is dying or dead (FUN_0063d930 -> FUN_0064f060),
// and a shapeshifted player answers as its form (FUN_0064f380 -> FUN_00645270).
#include <compcode.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

d2d::d2s::Item worn(std::string code, int slot, bool wielded = false) {
    d2d::d2s::Item item;
    item.code = std::move(code);
    item.location = d2d::d2s::item_location::kEquipped;
    item.slot = slot;
    item.identified = true;
    item.wielded = wielded;
    return item;
}

}  // namespace

// GameData::look_of's save codes for real 1.14d items; SKIPs without the game data.
int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir) { std::printf("SKIP: D2_MPQ_DIR\n"); return D2D_TEST_SKIPPED; }
    const fs::path data_dir = mpq_dir;
    constexpr const char* kArchives[] = { "d2data.mpq", "d2exp.mpq", "d2char.mpq" };   // open_game_data needs all three
    for (const char* name : kArchives)
        if (!d2d::install::find_file(data_dir, name)) { std::printf("SKIP: no %s\n", name); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (data && !data->patched) { std::printf("SKIP: no 1.14d patch data\n"); return D2D_TEST_SKIPPED; }
    assert(data);
    const auto index_of = [&](const std::string& code) {
        const auto& piece = data->item_pieces.at(code);
        return d2d::compcode::look_index(data->comp, piece.gfx, code);
    };
    constexpr int kRight = 5, kLeft = 6, kAmazon = 0;
    constexpr auto kSave = d2d::compcode::LookTarget::save;
    const int right_cell = d2d::d2s::body_location::kRightArm, left_cell = d2d::d2s::body_location::kLeftArm;

    {   // a lone short sword in the left hand is the wielded weapon: FUN_0063c050's 5, so RH
        const std::vector<d2d::d2s::Item> items = { worn("ssd", left_cell, true) };
        const auto look = data->look_of(items, {}, kSave);
        assert(look[kRight] == index_of("ssd") && look[kLeft] == 0xff);
        assert(data->look_of(items)[kRight] == look[kRight]);   // the sprite's too (FUN_004db7b0)
    }
    {   // two one-hand weapons: the wielded one on RH, the other on LH, whichever hand holds each
        const std::vector<d2d::d2s::Item> items = { worn("ssd", right_cell), worn("axe", left_cell, true) };
        const auto look = data->look_of(items, {}, kSave);
        assert(look[kRight] == index_of("axe") && look[kLeft] == index_of("ssd"));
    }
    {   // a shield on the right, a wand on the left: the wand is wielded, RH; the shield on SH
        const std::vector<d2d::d2s::Item> items = { worn("buc", right_cell), worn("wnd", left_cell, true) };
        const auto look = data->look_of(items, {}, kSave);
        assert(look[kRight] == index_of("wnd") && look[kLeft] == 0xff && look[7] == index_of("buc"));
    }
    {   // a crossbow (weapon class xbw, FUN_0064f380) is on RH and, by FUN_0063d930, on LH too; its bolts draw nothing
        const std::vector<d2d::d2s::Item> items = { worn("lxb", right_cell, true), worn("cqv", left_cell) };
        const auto look = data->look_of(items, {}, kSave);
        assert(look[kRight] == index_of("lxb") && look[kLeft] == index_of("lxb"));
        assert(data->look_of(items)[kLeft] == look[kLeft]);   // the sprite's too (FUN_004dad80)
        // dying (DT) or dead (DD): FUN_0064f060 answers the class's hth, so no copy on LH; any other mode keeps it
        for (const int mode : { kModeDT, kModeDD }) {
            const auto dead = data->look_of(items, {}, kSave, kAmazon, mode);
            assert(dead[kRight] == index_of("lxb") && dead[kLeft] == 0xff);
        }
        for (const int mode : { kModeNU, kModeGH, kModeA1 }) assert(data->look_of(items, {}, kSave, kAmazon, mode)[kLeft] == index_of("lxb"));
    }
    {   // in the left hand it's FUN_0063c050's component 5 all the same: RH, then LH
        const std::vector<d2d::d2s::Item> items = { worn("cqv", right_cell), worn("lxb", left_cell, true) };
        const auto look = data->look_of(items, {}, kSave);
        assert(look[kRight] == index_of("lxb") && look[kLeft] == index_of("lxb"));
    }
    {   // a bow is LH's (component 6): FUN_0063d930's bow branch wants an Items row `lit `, which 1.14d lacks
        const std::vector<d2d::d2s::Item> items = { worn("sbw", left_cell, true), worn("aqv", right_cell) };
        const auto look = data->look_of(items, {}, kSave);
        assert(look[kLeft] == index_of("sbw") && look[kRight] == 0xff);
    }
    {   // a shapeshift (a States.txt gfxtype 1 state held) is asked as its monster: FUN_00645270 makes it type 1 of class
        // gfxclass in the monster mode FUN_00645190 picks, FUN_0064f060 answers that row's BaseW (hth in DT / DD unless
        // compositeDeath), so Werewolf's hth leaves the crossbow off LH and a form whose BaseW is xbw puts it back
        const std::vector<d2d::d2s::Item> items = { worn("lxb", right_cell, true), worn("cqv", left_cell) };
        std::string_view form;
        for (const int row : data->disguise_rows)
            if (const auto& name = data->state_names.at(std::size_t(row)); data->states.at(name).gfx_type == 1) { form = name; break; }
        assert(!form.empty());
        const std::string_view held[] = { form };
        const auto cls = std::size_t(data->states.at(std::string(form)).gfx_class);
        auto& row = data->mon_npc.at(cls);
        assert(!row.code.empty() && row.base_w != "xbw");
        for (const int mode : { kModeNU, kModeA1 }) {
            const auto shifted = data->look_of(items, {}, kSave, kAmazon, mode, held);
            assert(shifted[kRight] == index_of("lxb") && shifted[kLeft] == 0xff);
        }
        row.base_w = "xbw";
        row.modes = 0xffff;
        row.composite_death = false;
        for (const int mode : { kModeNU, kModeA1 }) assert(data->look_of(items, {}, kSave, kAmazon, mode, held)[kLeft] == index_of("lxb"));
        for (const int mode : { kModeDT, kModeDD }) assert(data->look_of(items, {}, kSave, kAmazon, mode, held)[kLeft] == 0xff);
        row.composite_death = true;
        for (const int mode : { kModeDT, kModeDD }) assert(data->look_of(items, {}, kSave, kAmazon, mode, held)[kLeft] == index_of("lxb"));
        assert(data->look_of(items, {}, kSave, kAmazon, kModeNU)[kLeft] == index_of("lxb"));   // not shifted: the player's own
    }
    std::printf("test_save_look: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_save_look: %s\n", error.what());
    return 1;
}
