// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A shapeshifted player's swing. Always: rules::shifted_attack_speed against game.exe's own FUN_00646170
// (tools/emu/shifted_speed.py inc writes the cases). With the game data (D2_MPQ_DIR, 1.14d): the wolf's and
// the bear's states are meleeonly (States.txt, bit 0x26), and a Druid in Werewolf's state times its modes by
// the wolf's AnimData (Fight::player_anim, FUN_00623f50 -> FUN_00620f00): its A1 lasts the wolf's frames, from
// frame 0 (FUN_00623b10 gives a start to a player's look only), at FUN_00646170's rate from the stand's frames
// over its club's time (FUN_0062a710: weapon_attack_frames); its get-hit is the wolf's GH.

#include <character.hpp>
#include <character_store.hpp>
#include <combat.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <hand_pick.hpp>
#include <item_text.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <wear.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>
#include <string_view>
#include <utility>

namespace {

// One case: unit +0x48, the weapon's time d2d passes, game.exe's answer.
struct ShiftCase { std::int32_t frames_256; int weapon_frames; int answer; };

#include "../shifted_speed_cases.inc"

}  // namespace

namespace fs = std::filesystem;
using namespace d2d::game;

int main() try {
    int differ = 0;
    for (const auto& one : kShiftCases) {
        const int got = d2d::rules::shifted_attack_speed(one.frames_256, one.weapon_frames);
        if (got != one.answer) {
            if (++differ <= 10) std::fprintf(stderr, "FAIL: +0x48 %d, weapon %d: %d, game.exe %d\n", one.frames_256, one.weapon_frames, got, one.answer);
        }
    }
    assert(differ == 0);
    std::printf("test_shifted_speed: %zu FUN_00646170 cases match\n", std::size(kShiftCases));

    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    // The rule's checks above passed: only the game-data part is skipped, so the test still passes (tests/README.md).
    if (!mpq_dir) { std::printf("SKIP: D2_MPQ_DIR (the game-data checks)\n"); return 0; }
    const fs::path data_dir = mpq_dir;
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq (the game-data checks)\n"); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (data && !data->patched) { std::printf("SKIP: no 1.14d patch data (the game-data checks)\n"); return 0; }
    assert(data && data->patched);
    assert(data->states.at("wolf").melee_only && data->states.at("bear").melee_only);
    assert(!data->states.at("poison").melee_only);
    const int werewolf = 223;                                                  // Skills.txt names it "Wearwolf"
    const auto* werewolf_row = data->skills.get(werewolf);
    assert(werewolf_row && werewolf_row->aurastate == "wolf");

    d2d::rules::Rng rng(7);
    auto made = new_character(*data, d2d::d2s::kDruid, "Shifter", false, true, rng);
    Character hero;
    hero.character_class = d2d::d2s::kDruid;
    hero.name = "Shifter";
    hero.header = std::move(made.header);
    hero.stats = std::move(made.stats);
    hero.items = std::move(made.items);
    hero.panel = panel_stats(*data, hero.header, hero.items, hero.stats);
    World world(&*data, -1, -1);
    world.enter(hero);
    world.actor->character.appearance = data->look_of(hero.items);
    world.fight.update_fighters(1000 * kTickMs);
    auto& actor = *world.actor;
    actor.player_combat.ias = 0; actor.player_combat.wsm = 0; actor.player_combat.sias = 0;
    std::uint32_t now = 1000 * kTickMs;
    actor.swing_skill = 0;

    // The Druid's own swing first: its class's record.
    const auto& own = world.fight.player_anim(kModeA1);
    assert(!world.fight.player_disguise(kModeA1));
    assert(world.fight.shifted_rate(kModeNU) == 0);

    actor.self_states.push_back({ werewolf, 1, now + 100000, 1 });
    const auto shown = world.fight.player_disguise(kModeA1);
    assert(shown && data->mon_npc[shown->row].code == "40" && shown->mode == "A1");
    const auto& wolf = world.fight.player_anim(kModeA1);
    assert(&wolf == &data->npc_timing(data->mon_npc[shown->row], "A1"));
    assert(wolf.frames > 0 && wolf.frames != own.frames);
    const auto& wolf_hit = world.fight.player_anim(kModeGH);
    assert(&wolf_hit == &data->npc_timing(data->mon_npc[shown->row], "GH"));

    // From a stand (owner_mode 1): the wolf's NU frames over the club's time through the Druid's own A1.
    const auto worn = d2d::rules::worn_items(data->rules, actor.character.items);
    const auto* club = d2d::rules::weapsel2_pick(worn, false, false);
    assert(club);
    const int club_frames = weapon_attack_frames(*data, actor.character.items[std::size_t(club->index)], d2d::d2s::kDruid);
    const auto& stand = world.fight.player_anim(kModeNU);
    const int rate = d2d::rules::shifted_attack_speed(std::int32_t(stand.frames) << 8, club_frames);
    assert(rate > 0 && world.fight.shifted_rate(kModeNU) == rate);
    actor.pmode = -1;
    actor.owner_mode = 1;
    world.fight.set_pmode(kModeA1, now);
    const auto swing = actor.pmode_until - now;
    assert(swing == std::uint32_t(d2d::rules::attack_ticks(int(wolf.frames), rate, 0, 0, 0, 0)) * 40);
    // From a run (owner_mode 3) the run's frames give the rate.
    now += 10000;
    actor.pmode = -1;
    actor.owner_mode = 3;
    const auto& run = world.fight.player_anim(kModeRN);
    const int run_rate = d2d::rules::shifted_attack_speed(std::int32_t(run.frames) << 8, club_frames);
    world.fight.set_pmode(kModeA1, now);
    assert(actor.pmode_until - now == std::uint32_t(d2d::rules::attack_ticks(int(wolf.frames), run_rate, 0, 0, 0, 0)) * 40);
    std::printf("test_shifted_speed: the wolf's A1 %u frames at %d from NU (%u frames, club %d), %d from RN (%u frames); the Druid's own %u\n",
                unsigned(wolf.frames), rate, unsigned(stand.frames), club_frames, run_rate, unsigned(run.frames), unsigned(own.frames));

    // A Barbarian in the form (FUN_006235a0): its weapsel-0 pick (FUN_00623990) is component 5's weapon, the
    // wielded one-hander: with a club in the right hand and a short sword wielded in the left, the sword's time.
    actor.character.character_class = d2d::d2s::kBarbarian;
    auto& club_item = actor.character.items[std::size_t(club->index)];
    club_item.slot = d2d::d2s::body_location::kRightArm;
    const auto shield = std::ranges::find(actor.character.items, d2d::d2s::body_location::kLeftArm, &d2d::d2s::Item::slot);
    assert(shield != actor.character.items.end());                  // the Druid's buckler: the sword takes its hand
    *shield = club_item;
    shield->code = "ssd";
    shield->slot = d2d::d2s::body_location::kLeftArm;
    d2d::rules::wield(actor.character.items, *shield);
    const auto& wielded = *shield;
    const int sword_frames = weapon_attack_frames(*data, wielded, d2d::d2s::kBarbarian);
    const int club_barb = weapon_attack_frames(*data, actor.character.items[std::size_t(club->index)], d2d::d2s::kBarbarian);
    assert(sword_frames != club_barb);
    const auto& barb_stand = world.fight.player_anim(kModeNU);
    assert(world.fight.shifted_rate(kModeNU) == d2d::rules::shifted_attack_speed(std::int32_t(barb_stand.frames) << 8, sword_frames));
    std::puts("test_shifted_speed: a Barbarian's form swings at its wielded weapon's time (FUN_00623990's weapsel 0)");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_shifted_speed: %s\n", error.what());
    return 1;
}
