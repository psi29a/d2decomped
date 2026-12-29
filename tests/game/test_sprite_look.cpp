// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player's look as drawn (GameData::look_of, LookTarget::sprite) on real
// 1.14d items: FUN_004db7b0 puts FUN_0063c050's items on the hands, a
// crossbow on both (FUN_004dad80), draws nothing broken (FUN_0062a4e0) and
// swaps the shield under Holy Shield; and the art each needs is there. A
// monster's shadow, by its MonStats2 row (FUN_004aedd0).
#include <compcode.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <mpq.hpp>
#include <npc.hpp>

#include <algorithm>
#include <cassert>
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

// SKIPs without the game data.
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
    constexpr int kTorso = 1, kRight = 5, kLeft = 6, kShield = 7, kBare = 0xff, kLit = 1;
    constexpr unsigned kBroken = 0x100;
    namespace cell = d2d::d2s::body_location;

    {   // a lone wielded sword in the left hand is on RH, the only hand with 1hs art
        const auto look = data->look_of({ worn("ssd", cell::kLeftArm, true) });
        assert(look[kRight] == index_of("ssd") && look[kLeft] == kBare);
        assert(data->mpqs.try_read(R"(data\global\CHARS\PA\RH\PARHSSDTN1HS.dcc)") && !data->mpqs.try_read(R"(data\global\CHARS\PA\LH\PALHSSDTN1HS.dcc)"));
    }
    {   // not wielded by anything: its own hand
        const auto look = data->look_of({ worn("ssd", cell::kRightArm), worn("axe", cell::kLeftArm) });
        assert(look[kRight] == index_of("ssd") && look[kLeft] == index_of("axe"));
    }
    {   // a crossbow is in two halves, a bow only on LH
        const auto crossbow = data->look_of({ worn("lxb", cell::kRightArm, true), worn("cqv", cell::kLeftArm) });
        assert(crossbow[kRight] == index_of("lxb") && crossbow[kLeft] == index_of("lxb"));
        assert(crossbow[16 + kLeft] == kBare);   // FUN_004db570: no item of LH's own, so no tint
        const auto bow = data->look_of({ worn("sbw", cell::kRightArm, true) });
        assert(bow[kRight] == kBare && bow[kLeft] == index_of("sbw"));
        assert(data->mpqs.try_read(R"(data\global\CHARS\AM\LH\AMLHLXBTNXBW.dcc)") && data->mpqs.try_read(R"(data\global\CHARS\AM\RH\AMRHLXBTNXBW.dcc)"));
    }
    {   // broken: nothing in the hand, no shield, the bare body
        std::vector<d2d::d2s::Item> items{ worn("ssd", cell::kRightArm, true), worn("buc", cell::kLeftArm), worn("plt", cell::kTorso) };
        const auto whole = data->look_of(items);
        assert(whole[kRight] == index_of("ssd") && whole[kShield] == index_of("buc") && whole[kTorso] != kLit);
        for (auto& item : items) item.flags |= kBroken;
        const auto broken = data->look_of(items);
        assert(broken[kRight] == kBare && broken[kShield] == kBare && broken[kTorso] == kLit);
    }
    {   // Holy Shield's shield: a usable one, while the state is on
        std::vector<d2d::d2s::Item> items{ worn("ssd", cell::kRightArm, true), worn("buc", cell::kLeftArm) };
        const std::string_view held[] = { "holyshield" };
        assert(data->look_of(items, held).holy_shield && !data->look_of(items).holy_shield);
        items[1].flags |= kBroken;
        assert(!data->look_of(items, held).holy_shield);
        assert(data->mpqs.try_read(R"(data\global\CHARS\PA\SH\PASHHSHTN1HS.dcc)"));
    }
    // Fade's state, by its skill's passivestat 181.
    const std::string_view faded[] = { "fade" }, plain[] = { "holyshield" };
    assert(data->fades(faded) && !data->fades(plain));
    // MonStats2 Shadow: a wraith casts none, a zombie does.
    const auto shadow_of = [&](std::string_view id) {
        const auto found = std::ranges::find(data->mon_npc, id, &Npc::id);
        assert(found != data->mon_npc.end());
        return found->shadow;
    };
    assert(!shadow_of("wraith1") && !shadow_of("willowisp1") && shadow_of("zombie1") && shadow_of("fallen1"));
    std::printf("OK: the hands, the shield and broken gear as game.exe draws them\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
