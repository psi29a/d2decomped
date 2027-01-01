// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The Druid's state dos through Fight, on the cases tools/emu/druid_state_dos.py ran in game.exe (no game data):
// Werewolf / Werebear (FUN_005c6ec0: shift_back, start_state), Armageddon / Hurricane (FUN_005c8190: start_state),
// Feral Rage / Maul's charges (FUN_005c77c0: frenzy) and Rabies' infection (FUN_005c7db0: rabies_infect).

#include <ai/units.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <skill_scene.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <utility>

#include "druid_state_dos_cases.inc"

using namespace d2d::game;
using d2d::rules::ServerDoFunction;

namespace {

constexpr int kSkill = 5, kOther = 20;

// Print a case that differs; true when it matched.
bool expect(const char* kind, std::size_t index, const char* what, long long got, long long want) {
    if (got != want) std::printf("%s case %zu: %s %lld, game.exe %lld\n", kind, index, what, got, want);
    return got == want;
}

// A state's frame from its end in ms, -1 when there is none.
long long frame_of(const Fight::SelfState* state) { return state ? static_cast<long long>(state->until / 40) : -1; }

// The held state of skill `skill`, null when there is none.
const Fight::SelfState* held_of(const d2d::test::SkillScene& scene, int skill) {
    const auto& states = scene.world.actor->self_states;
    const auto found = std::ranges::find(states, skill, &Fight::SelfState::skill);
    return found == states.end() ? nullptr : &*found;
}

// The skill the cases cast, its calcs typed in as numbers.
d2d::rules::Skill& typed_skill(d2d::test::SkillScene& scene, ServerDoFunction srvdofunc, const char* state,
                               long long length, long long most) {
    auto& skill = scene.test.data.skills.rows[kSkill];
    skill.srvdofunc = srvdofunc;
    skill.aurastate = skill.auratarget = state;
    skill.auralen = d2d::rules::compile_calc(std::to_string(length), scene.test.data.skills.names);
    skill.calc[1] = d2d::rules::compile_calc(std::to_string(most), scene.test.data.skills.names);
    return skill;
}

// Do 116: {frame, level, length, six states' groups, held bits, took, removed bits, end frame, delayed, level}.
int shape_checks(d2d::test::SkillScene& scene) {
    int failed = 0;
    for (std::size_t index = 0; const auto& row : kShapeShift) {
        const auto now = std::uint32_t(row[0]) * 40;
        const auto& skill = typed_skill(scene, ServerDoFunction::kShapeShift, "s10", row[2], 0);
        auto& states = scene.world.actor->self_states;
        states.clear();
        for (int bit = 0; bit < 6; ++bit) {
            scene.test.state("s" + std::to_string(10 + bit)).group = int(row[std::size_t(3 + bit)]);
            if (row[9] >> bit & 1) states.push_back({ bit ? kOther + bit : kSkill, 1, now + 999999, 1 });
        }
        const bool shifted = scene.world.fight.shift_back(skill);
        if (!shifted) static_cast<void>(scene.world.fight.start_state(skill, int(row[1]), now));
        long long removed = 0;
        for (int bit = 0; bit < 6; ++bit)
            if (row[9] >> bit & 1 && !held_of(scene, bit ? kOther + bit : kSkill)) removed |= 1LL << bit;
        const auto* added = shifted ? nullptr : held_of(scene, kSkill);
        bool same = expect("shape", index, "took", !shifted, row[10]);
        same = expect("shape", index, "delayed", shifted, row[13]) && same;
        same = expect("shape", index, "removed", removed, row[11]) && same;
        same = expect("shape", index, "end", frame_of(added), row[12]) && same;
        same = expect("shape", index, "level", added ? added->level : -1, row[14]) && same;
        failed += int(!same);
        ++index;
    }
    return failed;
}

// Do 124: {frame, level, length, Param4, seed low, seed high, held, seed low, seed high, word, end frame, pulse frame}.
int storm_checks(d2d::test::SkillScene& scene) {
    int failed = 0;
    for (std::size_t index = 0; const auto& row : kStorm) {
        for (const bool armageddon : { true, false }) {
            const auto now = std::uint32_t(row[0]) * 40;
            auto& skill = typed_skill(scene, ServerDoFunction::kStormAroundCaster, armageddon ? "armageddon" : "hurricane", row[2], 0);
            skill.par[3] = int(row[3]);
            auto* actor = scene.world.actor;
            actor->self_states.clear();
            if (row[6]) actor->self_states.push_back({ kSkill, 1, now + 4, 1 });
            actor->seed.low = std::uint32_t(row[4]);
            actor->seed.high = std::uint32_t(row[5]);
            actor->armageddon_word = 0;
            static_cast<void>(scene.world.fight.start_state(skill, int(row[1]), now));
            bool same = expect("storm", index, "seed low", actor->seed.low, std::uint32_t(row[7]));
            same = expect("storm", index, "seed high", actor->seed.high, std::uint32_t(row[8])) && same;
            if (armageddon) same = expect("storm", index, "word", actor->armageddon_word, row[9]) && same;
            same = expect("storm", index, "end", frame_of(held_of(scene, kSkill)), row[10]) && same;
            same = expect("storm", index, "pulse", (armageddon ? actor->armageddon_next : actor->hurricane_next) / 40, row[11]) && same;
            failed += int(!same);
        }
        ++index;
    }
    return failed;
}

// Do 120: {frame, level, length, calc2, charges, hit, charges after, end frame, aurastats' level}. frenzy is a hit's
// (strike.cpp calls it for a blow that lands), so only the cases that hit are replayed.
int charge_checks(d2d::test::SkillScene& scene) {
    int failed = 0;
    for (std::size_t index = 0; const auto& row : kCharge) {
        if (row[5]) {
            const auto now = std::uint32_t(row[0]) * 40;
            const auto& skill = typed_skill(scene, ServerDoFunction::kStackingStrike, "feralrage", row[2], row[3]);
            auto& states = scene.world.actor->self_states;
            states.clear();
            if (row[4]) states.push_back({ kSkill, int(row[4]), now + 4, 1 });
            scene.world.fight.skill_level = [level = int(row[1])](int) { return level; };
            scene.world.fight.frenzy(skill, now);
            const auto* state = held_of(scene, kSkill);
            bool same = expect("charge", index, "charges", state ? state->level : 0, row[6]);
            same = expect("charge", index, "end", frame_of(state), row[7]) && same;
            same = expect("charge", index, "level", state ? state->level : -1, row[8]) && same;
            failed += int(!same);
        }
        ++index;
    }
    return failed;
}

// FUN_005c7db0: {frame, level, length, held, srvmissilea, took, end frame, the plague's frames, its level}.
int rabies_checks(d2d::test::SkillScene& scene) {
    int failed = 0;
    for (std::size_t index = 0; const auto& row : kRabies) {
        const auto now = std::uint32_t(row[0]) * 40;
        auto& skill = typed_skill(scene, ServerDoFunction::kRabies, "rabies", row[2], 0);
        skill.srvmissilea = row[4] ? "rabiesplague" : "";
        auto& monsters = scene.world.fight.monsters;
        monsters.clear();
        auto& monster = scene.add(10, 10);
        if (row[3]) monster.states.push_back({ kSkill, 1, now + 4 });
        scene.world.fight.pending.clear();
        scene.world.fight.rabies_infect(0, int(row[2]), skill, int(row[1]), now);
        const bool infected = monster.states.size() > std::size_t(row[3]);
        const auto& pending = scene.world.fight.pending;
        bool same = expect("rabies", index, "took", row[1] >= 1, row[5]);
        same = expect("rabies", index, "end", infected ? static_cast<long long>(monster.states.back().until / 40) : -1, row[6]) && same;
        same = expect("rabies", index, "plague frames", pending.empty() ? -1 : static_cast<long long>((pending.back().dies - pending.back().born) / 40), row[7]) && same;
        same = expect("rabies", index, "plague level", pending.empty() ? -1 : pending.back().level, row[8]) && same;
        failed += int(!same);
        ++index;
    }
    return failed;
}

}  // namespace

// Replay every kind of case over one scene of made-up rows.
int main() try {
    d2d::test::TestData rows;
    rows.skill(kSkill, "Cast");
    for (int bit = 1; bit < 6; ++bit)
        rows.skill(kOther + bit, "Other " + std::to_string(bit)).aurastate = "s" + std::to_string(10 + bit);
    // Missiles.txt rabiesplague's Range 10 and LevRange 5: FUN_005c7ce0's request overrides both.
    auto& plague = rows.data.missiles["rabiesplague"];
    plague.range = 10;
    plague.lev_range = 5;
    plague.srv_do = 30;
    d2d::test::SkillScene scene(std::move(rows));
    const int failed = shape_checks(scene) + storm_checks(scene) + charge_checks(scene) + rabies_checks(scene);
    std::printf("test_druid_state_dos: %d cases differ\n", failed);
    return failed ? 1 : 0;
} catch (const std::exception& error) {
    std::printf("test_druid_state_dos: %s\n", error.what());
    return 1;
}
