// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A monster breath (MegademonInferno, FetishInferno, DiabLight): its end calc2 frames from the cast's start (srvst 53,
// FUN_005cc240); its do (FUN_005cc4e0 / FUN_005cc690) makes a flame and only then runs again calc3 frames on while
// it's before that end with state 0xc on, else its mode ends InfernoLen frames on (FUN_005cc3b0). `--breath-schedule`
// reads tools/emu/breath_schedule.py's cases on stdin and prints rules::breath_step's answers as it does. Without it,
// a Venom Lord's own Inferno through monster_update, and a revived one's through the pets' turn (needs the game data;
// without it those SKIP and the rule's checks still pass).

#include <ai.hpp>
#include <ai/units.hpp>
#include <breath.hpp>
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
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iostream>
#include <limits>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::game;
namespace fs = std::filesystem;

namespace {

// The oracle's driver: the start at frame 0 (the mode's own end at `natural`, -1 none), the first do at `action`,
// each re-run where the last one queued it.
struct Schedule { std::vector<int> flames; int mode_end = -1; };

Schedule schedule(int calc2, int calc3, int action, int tail, int gone, int fail, int natural) {
    Schedule out;
    const int end = d2d::rules::breath_end(0, calc2);
    int mode_end = natural >= 0 ? natural : d2d::rules::kModeHeld;
    for (int frame = action; frame >= 0;) {
        const bool made = fail < 0 || frame < fail, state_on = gone < 0 || frame < gone;
        const auto step = d2d::rules::breath_step(frame, end, calc3, made, state_on, tail);
        if (step.flame) out.flames.push_back(frame);
        if (out.flames.size() > 300) throw std::runtime_error("past 300 flames with a run still queued");   // the oracle's cap, after each run
        mode_end = d2d::rules::breath_mode_end(mode_end, step);
        frame = step.next;
    }
    out.mode_end = mode_end == d2d::rules::kModeHeld ? -1 : mode_end;
    return out;
}

int replay() {
    // Each field within these, so a frame (action + 301 runs x calc3, + InfernoLen) stays inside an int.
    constexpr int kFar = 100000;
    std::string text;
    while (std::getline(std::cin, text)) {
        if (text.find_first_not_of(" \t\r") == std::string::npos) continue;
        std::istringstream fields(text);
        int calc2 = 0, calc3 = 0, action = 0, tail = 0, gone = 0, fail = 0, natural = 0;
        using d2d::test::read_in;
        if (!read_in(fields, calc2, -kFar, kFar) || !read_in(fields, calc3, -kFar, kFar) || !read_in(fields, action, 0, kFar) || !read_in(fields, tail, 0, 255)
            || !read_in(fields, gone, -1, kFar) || !read_in(fields, fail, -1, kFar) || !read_in(fields, natural, -1, kFar) || !(fields >> std::ws).eof()) {
            std::fprintf(stderr, "malformed case: %s\n", text.c_str());
            return 1;
        }
        const auto got = schedule(calc2, calc3, action, tail, gone, fail, natural);
        std::string flames;
        for (const int frame : got.flames) flames += (flames.empty() ? "" : ",") + std::to_string(frame);
        std::printf("%d %d %d %d %d %d %d | %s %d\n", calc2, calc3, action, tail, gone, fail, natural, flames.empty() ? "-" : flames.c_str(), got.mode_end);
    }
    return 0;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc > 1 && std::string_view(argv[1]) == "--breath-schedule") return replay();

    // The rule on MegademonInferno's numbers (calc2 15, calc3 2, InfernoLen 1): its flames run to the first re-run at
    // or past frame 15 of the cast, whenever its first one came; d2d made 8 from the first, its end from that.
    assert((schedule(15, 2, 0, 1, -1, -1, 16).flames == std::vector<int>{ 0, 2, 4, 6, 8, 10, 12, 14, 16 }));
    assert((schedule(15, 2, 6, 1, -1, -1, 16).flames == std::vector<int>{ 6, 8, 10, 12, 14, 16 }));
    assert(schedule(15, 2, 6, 1, -1, -1, 16).mode_end == 17);
    assert((schedule(15, 2, 20, 1, -1, -1, 30).flames == std::vector<int>{ 20 }));      // past its end: one flame
    assert((schedule(15, 2, 0, 1, 5, -1, 16).flames == std::vector<int>{ 0, 2, 4, 6 }));  // state 0xc gone at 5
    assert(schedule(15, 2, 0, 1, -1, 3, 16).flames.size() == 2 && schedule(15, 2, 0, 1, -1, 3, 16).mode_end == 5);   // no point from 3
    assert(schedule(15, 2, 6, 1, -1, -1, 9).mode_end == 17);   // a run that goes on clears the mode's own end
    assert(schedule(15, 2, 20, 1, -1, -1, 21).mode_end == 21 && schedule(15, 2, 20, 30, -1, -1, 25).mode_end == 25);   // ended at once: the sooner
    std::puts("OK: the breath's schedule (rules::breath_step, breath_mode_end)");

    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    if (!mpq_dir || !fs::exists(fs::path(mpq_dir) / "d2data.mpq")) { std::puts("SKIP: the monsters' breaths, no d2data.mpq (D2_MPQ_DIR)"); return 0; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(mpq_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::puts("SKIP: the monsters' breaths, needs the 1.14d data (D2_PATCH_INSTALLER)"); return 0; }

    // A caster in range of its foe breathes on its own think (the start through its use): its flames from its first,
    // every calc3 frames, to the first at or past calc2 frames from the cast's start; its mode held till then, then
    // InfernoLen on (or its own end, if sooner and the breath ended at once).
    const auto breathes = [&](const char* monster_id, const char* skill_name, int level_id) {
        const int row = data->monsters.row(monster_id);
        assert(row >= 0);
        const int breath = data->skills.by_name.at(skill_name);
        const auto& cast = *data->skills.get(breath);
        const int tail = data->monsters.types[std::size_t(row)].inferno_len;
        for (std::uint32_t seed = 1; seed <= 60; ++seed) {
            Level here;
            here.id = level_id;
            here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
            here.walk.assign(80 * 80, 0);
            const Crowd crowd;
            std::vector<Missile> shots;
            std::array<Foe, 1> player{};
            d2d::rules::Rng rng{ seed };
            std::vector<Monster> pack;                            // pushed, not a braced list: GCC 15's free-nonheap-object at -O2
            pack.push_back(make_monster(*data, row, 6.5f, 8.5f, rng, 0));
            auto& caster = pack[0];
            caster.aware = true;
            player[0].x = 10.5f; player[0].y = 8.5f;
            player[0].alive = true;
            player[0].id = -2;                                  // a player's Foe::id: its chase names it
            int start = -1, natural = -1, mode_end = -1;
            std::vector<int> flames;
            for (int frame = 1; frame <= 600 && mode_end < 0; ++frame) {
                const std::size_t sent = shots.size();
                monster_update(*data, here, caster, player, rng, std::uint32_t(frame) * 40, 0.04f, crowd, shots, pack);
                if (start < 0 && caster.skill == breath && caster.breath_until != 0 && caster.mode != "NU" && caster.mode != "WL") {
                    start = int(caster.unit.mode_ms / 40);
                    assert(caster.breath < 0);                          // its action comes later: the mode's own end is set
                    natural = int(caster.mode_until / 40) - start;
                }
                for (std::size_t made = sent; made < shots.size(); ++made)
                    if (start >= 0 && shots[made].info && shots[made].info->name == cast.srvmissilea) {
                        flames.push_back(frame - start);
                        assert(shots[made].unseen);                     // the client's own show (Fight::monster_shows)
                    }
                assert(caster.breath_aim.has_value() == (start >= 0));
                if (caster.breath_aim) assert(caster.breath_aim->mode_ms == caster.unit.mode_ms && caster.breath_aim->target && caster.breath_aim->target->first > 10);
                if (start >= 0 && !flames.empty() && caster.breath < 0) mode_end = int(caster.mode_until / 40) - start;
            }
            if (start < 0 || flames.empty()) continue;
            const int calc2 = d2d::rules::eval_calc(data->skills, cast.calc[1], {}, breath, 1);
            assert(int(caster.breath_until / 40) - start == std::max(calc2, 1));   // its end from the cast's start (srvst 53)
            const int calc3 = d2d::rules::eval_calc(data->skills, cast.calc[2], {}, breath, 1);
            const auto want = schedule(calc2, calc3, flames.front(), tail, -1, -1, natural);
            assert(flames == want.flames);
            assert(mode_end == want.mode_end);
            std::printf("OK: %s's %s: %zu flames from frame %d of its cast, its mode ending at %d (its animation's at %d)\n", monster_id, skill_name,
                        flames.size(), flames.front(), mode_end, natural);
            return;
        }
        const bool breathed = false;                   // no seed's caster breathed
        assert(breathed);
    };
    breathes("megademon3", "MegademonInferno", d2d::rules::level_ids::kRiverOfFlame);
    breathes("diablo", "DiabLight", d2d::rules::level_ids::kChaosSanctuary);

    // A get-hit during a breath (any mode's start, FUN_005a7c20 -> FUN_00553990) drops its next run: no more flames,
    // and the get-hit keeps its own length.
    {
        const int row = data->monsters.row("diablo");
        const int breath = data->skills.by_name.at("DiabLight");
        Level here;
        here.id = d2d::rules::level_ids::kChaosSanctuary;
        here.ds1 = d2d::ds1::Map(16, 16, 1, 1);
        here.walk.assign(80 * 80, 0);
        const Crowd crowd;
        std::vector<Missile> shots;
        std::array<Foe, 1> player{};
        player[0].x = 10.5f; player[0].y = 8.5f;
        player[0].alive = true;
        player[0].id = -2;                                      // a player's Foe::id: its chase names it
        bool hit = false;
        for (std::uint32_t seed = 1; seed <= 60 && !hit; ++seed) {
            d2d::rules::Rng rng{ seed };
            std::vector<Monster> pack;                            // pushed, not a braced list: GCC 15's free-nonheap-object at -O2
            pack.push_back(make_monster(*data, row, 6.5f, 8.5f, rng, 0));
            auto& diablo = pack[0];
            diablo.aware = true;
            shots.clear();
            for (int frame = 1; frame <= 600; ++frame) {
                monster_update(*data, here, diablo, player, rng, std::uint32_t(frame) * 40, 0.04f, crowd, shots, pack);
                if (diablo.breath != breath || shots.size() < 2) continue;
                set_mode(*data, diablo, "GH", std::uint32_t(frame) * 40);
                assert(diablo.breath < 0);
                const auto until = diablo.mode_until;
                const std::size_t made = shots.size();
                for (int after = frame + 1; after * 40 < int(until); ++after) {
                    monster_update(*data, here, diablo, player, rng, std::uint32_t(after) * 40, 0.04f, crowd, shots, pack);
                    assert(diablo.mode == "GH" && diablo.mode_until == until);   // no think cuts it short
                }
                assert(std::ranges::count_if(shots.begin() + std::ptrdiff_t(made), shots.end(), [&](const Missile& shot) { return shot.info && shot.info->name == "diablight"; }) == 0);
                hit = true;
                break;
            }
        }
        assert(hit);
        std::puts("OK: a get-hit during Diablo's DiabLight ends it and keeps its own length");
    }

    // A revived Venom Lord (Revive, do 58: its own think, monster_update) breathes as a wild one: its flames on the
    // same schedule, its held mode let go as the breath ends, and its think runs again after.
    {
        d2d::rules::Rng rng{ 7 };
        Character character;
        auto made = new_character(*data, 2, "Gravedigger", false, true, rng);
        character.name = "Gravedigger";
        character.header = std::move(made.header);
        character.stats = std::move(made.stats);
        character.items = std::move(made.items);
        character.panel = panel_stats(*data, character.header, character.items, character.stats);
        character.stats.values[d2d::d2s::kLevel] = 40;
        auto world = std::make_unique<World>(&*data, -1, -1);
        world->enter(character);
        Level open = *data->level(d2d::rules::level_ids::kRiverOfFlame);
        std::ranges::fill(open.walk, std::uint16_t(0));
        world->level = &open;
        world->fight.enter(&open);
        const int revive_id = data->skills.by_name.at("Revive");
        world->fight.skill_level = [&](int skill) { return skill == revive_id ? 1 : 0; };
        world->fight.skill_base = world->fight.skill_level;
        auto* actor = world->actor;
        const int row = data->monsters.row("megademon3");
        const int zombie = data->monsters.row("zombie1");
        const int breath = data->skills.by_name.at("MegademonInferno");
        const auto& cast = *data->skills.get(breath);
        world->fight.monsters.emplace_back().type = row;                                 // its corpse
        world->fight.summon_one(*data->skills.get(revive_id), row, 1, world->fight.calc_env(), actor->player.x + 2.f, actor->player.y, 100000, 0);
        auto& foe = world->fight.monsters.emplace_back();
        foe.type = zombie; foe.id = 777; foe.stats.hit_points = foe.hit_points = 100000; foe.mode = "NU"; foe.aware = true;
        auto& pet = actor->pets.back();
        foe.unit.x = pet.monster.unit.x + 2.f; foe.unit.y = pet.monster.unit.y;
        const Crowd crowd;
        int start = -1, ended = -1;
        std::vector<int> flames;
        bool thought_after = false;
        for (int frame = 1; frame <= 1200 && !thought_after; ++frame) {
            const std::uint32_t now = 200000 + std::uint32_t(frame) * 40;
            const std::size_t sent = world->fight.missiles.size();
            world->fight.pets_turn(now, 0.04f, crowd);
            if (start < 0 && pet.monster.breath == breath) start = frame;
            for (std::size_t k = sent; k < world->fight.missiles.size(); ++k)
                if (start >= 0 && ended < 0 && world->fight.missiles[k].info && world->fight.missiles[k].info->name == cast.srvmissilea) flames.push_back(frame);
            if (start >= 0 && ended < 0 && pet.monster.breath < 0) {
                ended = frame;
                assert(pet.monster.mode_until != std::numeric_limits<std::uint32_t>::max());   // its held mode let go (breathe)
            }
            if (ended >= 0 && pet.monster.thought_ms > std::uint32_t(200000 + ended * 40)) thought_after = true;
        }
        assert(start >= 0 && flames.size() > 1);
        const int calc3 = d2d::rules::eval_calc(data->skills, cast.calc[2], {}, breath, 1);
        for (std::size_t k = 1; k < flames.size(); ++k) assert(flames[k] - flames[k - 1] == std::max(calc3, 1));
        assert(thought_after);
        std::printf("OK: a revived Venom Lord's Inferno: %zu flames from frame %d, ended at %d, its think after\n", flames.size(), start, ended);
    }
    return 0;
} catch (const std::exception& error) {
    std::printf("test_breath_schedule: %s\n", error.what());
    return 1;
}
