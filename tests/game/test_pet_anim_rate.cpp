// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The rate a pet's animation is drawn at. `--pet-anim-rate` is the d2d side
// of tools/emu/pet_anim_rates.py (game.exe's client: FUN_00623f50 on the walk %
// a move command carries, FUN_004bcbb0's frame step): it reads its cases
// (`class mode skill speed move speed_pct buff ias rate68 rate69`) and prints each
// with `| rate_pct`, the rate World::view hands the drawing after one
// Fight::pets_turn. Without arguments it skips (rc 77).

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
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
int pet_cases(const GameData& data, World& world, Level& open) {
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
        auto& timing = const_cast<GameData::AnimTiming&>(data.npc_timing(pet.monster.npc, mode_name));
        const auto saved_timing = timing;
        timing.speed = std::uint32_t(speed);
        auto& monster = pet.monster;
        set_mode(data, monster, mode_name, now - 40);
        monster.skill = skill;
        monster.props.ias = ias;
        monster.attack_pct = rate68 - 100;
        monster.anim_pct = rate69 - 100;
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

}  // namespace

int main(int argc, char** argv) try {
    if (argc < 2 || std::string_view(argv[1]) != "--pet-anim-rate") { std::printf("SKIP: needs --pet-anim-rate < CASES\n"); return D2D_TEST_SKIPPED; }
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
    return pet_cases(*data, world, open);
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_anim_rate: %s\n", error.what());
    return 1;
}
