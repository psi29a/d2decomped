// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The rate a pet's animation is drawn at. `--pet-anim-rate` is the d2d side
// of tools/emu/pet_anim_rates.py (game.exe's client: FUN_00623f50 on the walk %
// a move command carries, FUN_004bcbb0's frame step): it reads its cases
// (`class mode skill speed move speed_pct buff ias rate68 rate69`) and prints each
// with `| rate_pct`, the rate World::view hands the drawing after one
// Fight::pets_turn. Without arguments, made-up rows (no game data): a
// NecroPet's walk drawn at its walk % (75 from FUN_00573cb0 + the pace), its
// other modes at their mode rate, and a Shadow, Valkyrie and Decoy moving at the player's rate, standing and
// swinging at their own (`--player-modes`: pet_anim_rates.py player-modes).

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <ds1.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <test_data.hpp>
#include <world.hpp>
#include <world/view.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

constexpr std::array<std::string_view, 16> kModes{ "DT", "NU", "WL", "GH", "A1", "A2", "BL", "SC", "S1", "S2", "S3", "S4", "DD", "KB", "SQ", "RN" };

// Each case: a pet of MonStats row `cls` (run as a NecroPet, so its think holds the mode: a walk along a far path,
// any other mode with its end and its next think far off) in mode `mode` with the case's stats and its mode
// record's AnimData speed; one pets_turn, then the rate the view carries (view.cpp's play_rate draws it).
int pet_cases(const GameData& data, World& world, Level& open, bool player_looks) {
    int cls = 0, mode = 0, skill = 0, speed = 0, move = 0, speed_pct = 0, buff = 0, ias = 0, rate68 = 0, rate69 = 0, count = 0;
    const std::uint32_t now = 1000 * 40;
    const Crowd crowd;
    while (d2d::test::read_case(std::cin, cls, mode, skill, speed, move, speed_pct, buff, ias, rate68, rate69)) {
        const std::string line = std::to_string(cls) + ' ' + std::to_string(mode) + ' ' + std::to_string(skill) + ' ' + std::to_string(speed) + ' '
                                 + std::to_string(move) + ' ' + std::to_string(speed_pct) + ' ' + std::to_string(buff) + ' ' + std::to_string(ias) + ' '
                                 + std::to_string(rate68) + ' ' + std::to_string(rate69);
        if (cls < 0 || std::size_t(cls) >= data.monsters.types.size() || mode < 0 || mode >= int(kModes.size()) || speed < 1 || speed > 0x7fff
            || rate68 < -100 || rate68 > 300 || rate69 < -100 || rate69 > 300)   // the producer's bounds
            throw std::invalid_argument("a case out of range: " + line);
        const std::string_view mode_name = kModes[std::size_t(mode)];
        auto& type_info = const_cast<GameData&>(data).monsters.types[std::size_t(cls)];
        std::string saved_ai = type_info.ai_name;
        type_info.ai_name = "NecroPet";
        auto& hero = *world.actor;
        hero.pets.clear();
        auto& pet = hero.pets.emplace_back();
        d2d::rules::Rng case_rng{ std::uint32_t(count + 1) };
        pet.monster = make_monster(data, cls, 10.5f, 10.5f, case_rng, 0);
        pet.where = &open;
        if (player_looks) {
            // Skills.txt summons, with the player disguise supplied by the actual skill.
            switch (cls) {
            case 356: pet.skill = 28; break;
            case 357: pet.skill = 32; break;
            case 417: pet.skill = 268; pet.mirror = true; break;
            case 418: pet.skill = 279; pet.mirror = true; break;
            default: throw std::invalid_argument("unexpected player-look pet: " + line);
            }
        }
        auto& timing = const_cast<GameData::AnimTiming&>(data.npc_timing(pet.monster.npc, mode_name));
        const auto saved_timing = timing;
        timing.speed = std::uint32_t(speed);
        auto& monster = pet.monster;
        set_mode(data, monster, mode_name, now - 40);
        monster.skill = skill;
        pet.made_props.ias = ias;                                  // its stats as made (pets_turn puts them on its monster)
        pet.made_attack_rate = rate68 - 100;
        pet.buff_stats[d2d::d2s::kOtherAnimRate] = rate69 - 100;
        monster.move_pct = move;
        pet.speed_pct = speed_pct;
        pet.buff_stats[d2d::d2s::kVelocityPercent] = buff;
        monster.mode_until = monster.next_act = now + 100000;
        if (mode_name == "DT") monster.hit_points = 0;
        if (mode_name == "WL" || mode_name == "RN") {
            monster.unit.walking = true;
            monster.unit.path = { { 50.5f, 10.5f } };
        }
        world.fight.pets_turn(now, 0.04f, crowd, false);
        const bool held = monster.mode == mode_name;
        const auto view = world.view();
        timing = saved_timing;
        type_info.ai_name = std::move(saved_ai);
        if (!held || view.pets.size() != 1) throw std::runtime_error("the pet left its mode: " + line);
        std::printf("%s | %d\n", line.c_str(), view.pets[0].unit.rate_pct);
        ++count;
    }
    if (count == 0) throw std::runtime_error("no case on stdin");
    return 0;
}

// One pets_turn on a NecroPet (made-up row: walk base 256, no AnimData record, so speed 256) in `mode`; its
// rate as the view carries it.
struct Made {
    std::string_view mode = "WL";
    int move = 0, speed_pct = 0, attack_pct = 0, buff_rate = 0;   // its weapon's stat 68, its buffs' (pet_speeds)
    bool mirror = false;
    int summoned_by = 0;          // its summoning skill: 1 a Valkyrie's (do 16), 2 one whose aurastate is gfxtype 2 (Decoy's)
};
int fixture_rate(const Made& made) {
    d2d::test::TestData fixture;
    auto& skeleton = fixture.monster(0, "necroskeleton");
    skeleton.ai_name = "NecroPet"; skeleton.size = 1; skeleton.velocity = 6; skeleton.run = 6; skeleton.melee_rng = 1;
    skeleton.walk_base = skeleton.run_base = 256;
    auto& summoning = fixture.skill(1, "Summon");
    if (made.summoned_by == 1) summoning.srvdofunc = d2d::rules::ServerDoFunction::kValkyrie;
    if (made.summoned_by == 2) {
        summoning.aurastate = "dopplezon";
        fixture.data.states["dopplezon"].gfx_type = 2;
    }
    Level field;
    field.id = 2;
    field.ds1 = d2d::ds1::Map(16, 16, 1, 1);
    field.walk.assign(std::size_t(16 * 5) * std::size_t(16 * 5), 0);
    field.rooms.push_back({ .x = 0, .y = 0, .width = 16, .height = 16 });
    World world(&fixture.data, -1, -1);
    world.level = &field;
    world.fight.mon_level = &field;
    auto& hero = *world.actor;
    hero.player.x = hero.target_x = hero.player.goal_x = 3;
    hero.player.y = hero.target_y = hero.player.goal_y = 3;
    auto& pet = hero.pets.emplace_back();
    pet.where = &field;
    pet.mirror = made.mirror;
    pet.skill = 1;
    pet.speed_pct = made.speed_pct;
    auto& monster = pet.monster;
    monster.type = 0;
    monster.hit_points = monster.stats.hit_points = 50;
    monster.unit.x = 4; monster.unit.y = 3;
    monster.mode = made.mode;
    monster.move_pct = made.move;
    pet.made_attack_rate = made.attack_pct;
    pet.buff_stats[d2d::d2s::kAttackRate] = made.buff_rate;
    monster.mode_until = monster.next_act = 100000;
    if (made.mode == "WL" || made.mode == "RN") {
        monster.unit.walking = true;
        monster.unit.path = { { 14.5f, 3.5f } };
    }
    world.fight.pets_turn(1000, 0.04f, Crowd{}, false);
    assert(monster.mode == made.mode);
    const auto view = world.view();
    assert(view.pets.size() == 1 && view.pets[0].unit.rate_pct == monster.unit.rate_pct);
    return view.pets[0].unit.rate_pct;
}

void fixture_check() {
    const int follow = fixture_rate({});                                          // 75 %: a plain follow, 3/4 of AnimData speed
    const int paced = fixture_rate({ .move = 15 });                               // mode-0 follow's pace 15
    const int catch_up = fixture_rate({ .move = 60, .speed_pct = 10 });           // a catch-up pace and its velocitypercent
    const int floored = fixture_rate({ .move = -90 });                            // the floor: 25 %
    const int neutral = fixture_rate({ .mode = "NU" });
    const int attack = fixture_rate({ .mode = "A1", .attack_pct = 50 });
    const int buffed = fixture_rate({ .mode = "A1", .attack_pct = -20, .buff_rate = 30 });   // a spear's -20 and 30 more from a buff
    const int shadow = fixture_rate({ .mirror = true });                          // a Shadow: an Assassin
    const int valkyrie = fixture_rate({ .summoned_by = 1 });                      // a Valkyrie: an Amazon
    const int decoy = fixture_rate({ .summoned_by = 2 });                         // a Decoy (dopplezon, gfxtype 2): the same
    assert(follow == -25 && paced == -10 && catch_up == 45 && floored == -75);
    assert(neutral == 0 && attack == 50 && buffed == 10);
    // WL at 75% advances 159. RN adds 50% (9/6), so at 125% it advances 126.
    // See pet_anim_rates.py player-looks.
    // The view rounds up to whole percentages of the fixture's 256.
    assert(shadow == -37 && valkyrie == -37 && decoy == -37);
    const int run = fixture_rate({ .mode = "RN", .mirror = true });
    const int idle = fixture_rate({ .mode = "NU", .mirror = true });
    const int shadow_attack = fixture_rate({ .mode = "A1", .attack_pct = 50, .mirror = true });   // its attackrate, as a plain pet's
    assert(run == -50 && idle == 0 && shadow_attack == 50);
    std::puts("OK: a pet drawn at its walk %, its mode rate otherwise");
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc < 2) { fixture_check(); return 0; }
    const bool player_looks = std::string_view(argv[1]) == "--player-modes";
    if (!player_looks && std::string_view(argv[1]) != "--pet-anim-rate")
        throw std::invalid_argument("usage: test_pet_anim_rate [--pet-anim-rate|--player-modes < CASES]");
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: --pet-anim-rate needs D2_MPQ_DIR with d2data.mpq"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(fs::path(mpq_dir), patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP: --pet-anim-rate: the oracle is 1.14d's game.exe: needs D2_PATCH_INSTALLER"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng(7);
    constexpr int kNecromancer = 2;
    auto made = new_character(*data, kNecromancer, "Headless", false, true, rng);
    Character character;
    character.character_class = kNecromancer;
    character.name = "Headless";
    character.header = std::move(made.header);
    character.stats = std::move(made.stats);
    character.items = std::move(made.items);
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    const Level* blood_moor = data->level(d2d::rules::level_ids::kBloodMoor);
    if (!blood_moor) throw std::runtime_error("--pet-anim-rate: the Blood Moor did not build");
    Level open = *blood_moor;   // every subtile open: a walk goes on
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.mon_level = &open;
    world.actor->player.x = world.actor->player.y = 10.f;
    return pet_cases(*data, world, open, player_looks);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_anim_rate: %s\n", error.what());
    return 1;
}
