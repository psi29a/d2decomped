// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A player's casts lay what only a client shows (components/game/client/casts.cpp), on the real tables: a curse's
// ring and Mind Blast's from their do, the necromancer's flashes from their start, Sanctuary's gleams each frame,
// Shiver Armor's ice and Blaze's fires; and a monster's breath. What each lays where is test_client_missiles' and test_player_shows', against game.exe.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <fight.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <spawning.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <tuple>
#include <utility>
#include <vector>

using namespace d2d::game;

namespace {

constexpr std::uint32_t kFrame = 40;

}  // namespace

int main() try {
    const char* mpqs = std::getenv("D2_MPQ_DIR");
    if (!mpqs || !fs::exists(fs::path(mpqs) / "d2data.mpq")) { std::puts("SKIP: set D2_MPQ_DIR"); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpqs, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data);
    if (!data->patched) { std::puts("SKIP: needs the 1.14d data (D2_PATCH_INSTALLER)"); return D2D_TEST_SKIPPED; }
    d2d::rules::Rng rng(7);
    constexpr int kSorceress = 1;
    const auto made = new_character(*data, kSorceress, "Headless", false, true, rng);
    Character character;
    character.character_class = kSorceress;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);
    World world(&*data, -1, -1);
    world.enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    std::ranges::fill(open.walk, std::uint16_t(0));
    world.level = &open;
    world.fight.enter(&open);
    auto& fight = world.fight;
    const Crowd crowd;
    std::uint32_t now = 1000 * kFrame;
    fight.monsters.clear();
    // A room with others round it.
    float from = 0;
    for (int cell = 20; cell < 60 && from == 0; ++cell)
        if (missile_rooms(*data, open, float(cell) + 0.5f, float(cell) + 0.5f).size() > 4) from = float(cell) + 0.5f;
    assert(from > 0);
    world.actor->player.x = world.actor->player.y = from;
    const auto count = [&](const std::vector<Missile>& missiles, const char* name) {
        return std::ranges::count_if(missiles, [&](const Missile& missile) { return missile.info && missile.info->name == name; });
    };
    const auto tick = [&] {
        now += kFrame;
        fight.monsters.clear();
        fight.world(true, now, 0.04f, crowd);
    };
    auto& hero = *world.actor;
    const auto cast = [&](const char* name) {
        const auto found = data->skills.by_name.find(name);
        assert(found != data->skills.by_name.end());
        fight.missiles.clear(); fight.pending.clear();
        fight.missile_frame = -1;
        hero.swing_skill = found->second;
        hero.cast_x = from + 2; hero.cast_y = from;
        fight.do_sounds(now);
    };

    // A curse (client do 30, then the centre's do 17): rings of its area's cel over six frames, on no monster.
    for (const auto& [skill, middle, laid] : { std::tuple{ "Amplify Damage", "cursecenter", "curseamplifydamage" }, std::tuple{ "Mind Blast", "mindblast center", "mindblast hit" } }) {
        cast(skill);
        assert(count(fight.pending, middle) == 1);
        std::ptrdiff_t most = 0;
        bool gone = false;
        for (int frame = 0; frame < 14; ++frame) {
            tick();
            most = std::max(most, count(fight.missiles, laid));
            gone = count(fight.missiles, middle) == 0;
        }
        assert(most >= 3 && gone);
        assert(std::ranges::all_of(fight.missiles, [](const Missile& missile) { return missile.visual_only; }));
        std::printf("OK: %s: %td of %s at most\n", skill, most, laid);
    }

    // Teeth's start (client start 19): bonecast two subtiles toward the target, facing it.
    fight.pending.clear();
    fight.start_sights(*data->skills.get(data->skills.by_name.at("Teeth")), 1, from, from, from + 2, from, now);
    assert(fight.pending.size() == 1 && fight.pending[0].info->name == "bonecast");
    assert(std::abs(fight.pending[0].x - (std::floor(from * 5) + 2.5f) / 5) < 1e-4f);
    // The curses' (18): cursecast from the caster.
    fight.pending.clear();
    fight.start_sights(*data->skills.get(data->skills.by_name.at("Weaken")), 1, from, from, from + 2, from, now);
    assert(fight.pending.size() == 1 && fight.pending[0].info->name == "cursecast" && fight.pending[0].velocity_x > 0);

    // Sanctuary (its state's client function 86): gleams within its reach while it's on.
    fight.missiles.clear(); fight.pending.clear();
    hero.aura = data->skills.by_name.at("Sanctuary");
    fight.skill_level = [](int) { return 6; };                                    // reach 10, so up to four tries a frame
    std::ptrdiff_t gleams = 0;
    for (int frame = 0; frame < 200; ++frame) {
        fight.pending.clear();
        fight.sanctuary_gleams(now);
        gleams += count(fight.pending, "sanctuarybolt");
        for (const auto& gleam : fight.pending) assert(std::hypot(gleam.x - from, gleam.y - from) < 4);
    }
    assert(gleams > 0);
    std::printf("OK: the start flashes; %td gleams in 200 frames of Sanctuary\n", gleams);

    // Shiver Armor (its state's client function 87): a sparkle every ten frames while it's on, thrown up to 30 pixels high.
    hero.aura = -1;
    fight.skill_level = {};
    hero.self_states.push_back({ data->skills.by_name.at("Shiver Armor"), 1, now + 1000 * kFrame, 0 });
    std::vector<std::uint32_t> thrown;
    now += (14 - now / kFrame % 10) % 10 * kFrame;           // the next frame isn't a tenth of the world's: the count is its own
    const auto first_frame = now + kFrame;
    for (int frame = 0; frame < 40; ++frame) {
        fight.pending.clear();
        now += kFrame;
        fight.sanctuary_gleams(now);
        if (fight.pending.empty()) continue;
        assert(fight.pending.size() == 1 && fight.pending[0].info->name == "sparkle" && fight.pending[0].visual_only);
        assert(fight.pending[0].motion.toss.height >= 1 && fight.pending[0].motion.toss.height <= 30);
        thrown.push_back(now);
    }
    assert(thrown.size() == 4 && thrown.front() == first_frame);
    for (std::size_t at = 1; at < thrown.size(); ++at) assert(thrown[at] - thrown[at - 1] == 10 * kFrame);

    // Blaze: each fire the server lays as the caster walks goes unseen under one of the client's three.
    hero.self_states.clear();
    hero.self_states.push_back({ data->skills.by_name.at("Blaze"), 1, now + 1000 * kFrame, 0 });
    fight.missiles.clear(); fight.pending.clear();
    for (int step = 0; step < 30; ++step) {
        hero.player.x = hero.player.x + 0.2f;
        hero.player.walking = true;
        tick();
        assert(fight.missiles.empty() || !fight.missiles.back().info || fight.missiles.back().sound > 0);
    }
    const auto laid_fires = count(fight.missiles, "blaze"), small = count(fight.missiles, "firesmall"), medium = count(fight.missiles, "firemedium"), big = count(fight.missiles, "firewall");
    std::printf("%td fires: %td small, %td medium, %td big\n", laid_fires, small, medium, big);
    assert(laid_fires >= 20 && small > 0 && medium > 0 && big > 0 && small + medium + big == laid_fires);
    for (const auto& fire : fight.missiles) assert(fire.unseen == (fire.info->name == "blaze") && fire.visual_only != fire.unseen);

    // A monster's breath (FUN_004af4c0): two flames each frame of its mode, DiabLight's one from its action while state 0xc holds.
    const auto breathes = [&](const char* id, const char* skill, const char* mode) {
        auto breather = make_monster(*data, data->monsters.row(id), from + 3, from, rng, 0);
        breather.id = 77;
        breather.skill = data->skills.by_name.at(skill);
        breather.mode = mode;
        breather.unit.mode_ms = now;
        breather.breath_aim = { now, std::pair{ from, from } };
        return breather;
    };
    const auto flames = [&](Monster& breather) {
        now += kFrame;
        fight.pending.clear();
        fight.monster_shows(breather, now);
        for (const auto& flame : fight.pending) assert(flame.visual_only && flame.velocity_x < 0 && flame.dies > flame.born);
        return fight.pending.size();
    };
    auto shaman = breathes("fetishshaman1", "FetishInferno", "A1");
    for (int frame = 0; frame < 20; ++frame) assert(flames(shaman) == 2);
    shaman.frozen_until = now + 2 * kFrame;
    assert(flames(shaman) == 0 && flames(shaman) == 2);
    shaman.unit.mode_ms = now;                              // another mode
    assert(flames(shaman) == 0 && !shaman.breath_aim);
    auto struck = breathes("fetishshaman1", "FetishInferno", "A1");
    set_mode(*data, struck, "GH", now);                     // hit in the tick its breath began
    assert(flames(struck) == 0);
    auto imp = breathes("imp1", "Imp Inferno", "SC");       // one a frame, of either picture, where the server's come every third
    std::ptrdiff_t second = 0;
    for (int frame = 0; frame < 20; ++frame) {
        assert(flames(imp) == 1);
        second += count(fight.pending, "impinfernoflame2");
    }
    assert(second > 0 && second < 20);
    auto diablo = breathes("diablo", "DiabLight", "SC");
    assert(flames(diablo) == 0);
    diablo.landed.skill = diablo.skill;
    assert(flames(diablo) == 1);
    diablo.breath = diablo.skill;
    diablo.breath_state = true;
    assert(flames(diablo) == 1 && flames(diablo) == 1);
    diablo.breath_state = false;
    assert(flames(diablo) == 0);
    std::puts("OK: a breath's flames, the client's own each frame");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cast_sights: %s\n", error.what());
    return 1;
}
