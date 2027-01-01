// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The monsters' MonAI thinks (rules::mon_think) against game.exe's own runs
// (tools/emu/mon_ais.py and friends): the *_cases.inc files, or with `--cases
// <file>` every case of a run (mon_ais_baal.py writes one). Each line: the
// scene | the moves asked (answered from it) | its effects | what it comes to.
#include <monsters.hpp>
#include <rules.hpp>
#include <thinks.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <fstream>
#include <functional>
#include <optional>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::rules;

namespace {

// The AIs a case's first number indexes (mon_ais.py ORDER): its name,
// whether it's an other think, whether its scene has Act 3's / Act 4's / Act 5's / the late ones' fields.
struct AiCase { std::string_view name; bool other, act3_scene, act4_scene, act5_scene, late_scene; };
static constexpr AiCase kAis[] = {
#include "mon_ais_names.inc"
};

// The name of the AI a case line's first number indexes.
std::string_view ai_of(int index) { return kAis[std::size_t(index)].name; }

// One case line, asserting on the first difference.
// NOLINTNEXTLINE(readability-function-cognitive-complexity): one case's fields in order
void run_case(const std::string& line) {
    using d2d::rules::ThinkEffect;
    const auto bar = line.find('|'), bar2 = line.find('|', bar + 1), bar3 = line.rfind('|');
    std::istringstream fields(line.substr(0, bar));
    auto read = [&] { long long value = 0; fields >> value; return int(value); };
    const int which = read();
    assert(std::size_t(which) < std::size(kAis));
    std::array<int, 3> ctrl{};
    int pace = 0, steps = 0, command = 0;
    bool rally = false;
    std::vector<ThinkEffect> effects;
    d2d::rules::ThinkIn input;
    input.difficulty = read(); input.frame = read(); input.target = read() != 0;
    input.dist = read(); input.in_melee = read() != 0; input.got_hit = read() != 0; input.life_pct = read();
    input.target_life_pct = input.life_pct;   // the oracle's FUN_00621f20 answers one life for any unit (Act 5's scene reads its own)
    for (auto& value : ctrl) value = read();
    for (auto& value : input.aip) value = read();
    for (auto& value : input.skill) value = read() != 0;
    for (auto& value : input.skill45) value = read() != 0;
    input.velocity = read(); input.run = read(); input.aidel = read();
    input.regen = read(); (void)read(); const int dying_word = read(); (void)read();   // the third unused stat word carries the Fallen's dying unit near (mon_ais_pace.py)
    input.target_fire_res = read(); input.target_cold_res = read();
    input.second = read() != 0; input.second_dist = read(); input.kin = read() != 0; input.kin_dist = read();
    input.corpse = read() != 0; input.aid = read() != 0; (void)read(); input.in_reach = read();
    input.usable = read() != 0; command = read(); input.leader = read() != 0; input.aura_on = read() != 0;
    input.self_x = read(); input.self_y = read(); input.target_x = read(); input.target_y = read();
    input.same_room = read() != 0; input.can_land = read() != 0; input.victim = read() != 0; input.grouped = read() != 0;
    input.off_x = input.target_x - input.self_x; input.off_y = input.target_y - input.self_y;   // ai.cpp's feed; the case line holds the spots
    for (auto& spot : input.free_spot) {
        const bool found = read() != 0;
        const int spot_x = read(), spot_y = read();
        if (found) spot = std::pair{ spot_x, spot_y };
    }
    input.dying = ai_of(which) == "Fallen" && dying_word != 0;
    input.room_spot = [&] { return input.free_spot[1]; };   // Baal's teleport spot rides in free spot 1 (mon_ais.py's FUN_0054dc40)
    if (ai_of(which) == "BloodRaven") {   // her home point rides in free spot 0 (none: her own spot); both distances are FUN_005dc480's, units of size 2
        const int home_x = input.free_spot[0] ? input.free_spot[0]->first : input.self_x, home_y = input.free_spot[0] ? input.free_spot[0]->second : input.self_y;
        input.home_dist = d2d::rules::point_apart(home_x - input.self_x, home_y - input.self_y, 2);
        input.target_home_dist = d2d::rules::point_apart(home_x - input.target_x, home_y - input.target_y, 2);
    }
    int cast_word = 0;
    input.swings = read() != 0; input.runs = read() != 0; input.afraid = read() != 0; input.in_s4 = read() != 0; cast_word = read();
    input.cast_word = &cast_word;
    if (kAis[std::size_t(which)].act3_scene) { input.next_event = read(); input.leader_mode = read(); input.command_unit = read() != 0; input.skill_level = read(); input.state_c = read() != 0; input.spot_clear = read() != 0; input.spared = read() != 0; input.line_clear = read() != 0; input.s1_range = read();
                         for (auto& value : input.skill678) value = read() != 0;
                         input.weak = read() != 0; input.near_player = read() != 0;
                         input.wisps = read(); input.bless_ok = read() != 0; }
    if (kAis[std::size_t(which)].act4_scene) { input.skill_state = read() != 0; input.young = read(); input.lay_ok = read() != 0; input.kin_x = read(); input.kin_y = read();
                                               input.kin_id = 4;     // the harness's kin (units +0xc)
                                               if (ai_of(which) == "Diablo" || ai_of(which) == "BaalCrab" || ai_of(which) == "BaalCrabClone") {
                                                   if (ai_of(which) == "Diablo") input.kin_id = 7;   // FUN_005353f0 -> FUN_00552f60(game, 2, 7)
                                                   input.target = read() != 0; input.score = read(); input.players_looked = read(); input.has_word = read() != 0;
                                                   input.word_x = read(); input.word_y = read(); input.stuck = read() != 0; input.reach = read() != 0;
                                                   input.left_skill = read(); input.right_skill = read(); input.target_state_b = read() != 0; input.skill_bonus = read();
                                                   input.in_chaos = read() != 0; input.target_light_res = read(); input.target_player = read() != 0;
                                                   input.left_level = input.right_level = input.skill_level;   // FUN_006442a0 answers one level for any skill
                                               } }
    if (kAis[std::size_t(which)].act5_scene) {
        input.lines_clear = read() != 0; input.skill1_range = read(); input.rider = read() != 0; input.self_dead = read() != 0; input.state69 = read() != 0;
        input.imp_near = read() != 0; input.target_cursed = read() != 0; input.target_max_life = read(); input.target_max_mana = read();
        input.self_life_pct = input.life_pct; input.target_life_pct = read(); input.command_until = read(); input.target_player = read() != 0;
        input.reach = read() != 0; input.command_busy = read() != 0;
        input.attacker = read() != 0; input.hurt_minion = read() != 0; input.free_minion = read() != 0;
        for (auto& row : input.imp_aip) for (auto& value : row) value = read();
        input.catapult_gone = read() != 0;
        const bool strike_free = read() != 0;          // mon_ais.py's FUN_0064e7e0 keeps the point
        input.strike_spot = [strike_free](int at_x, int at_y) { return strike_free ? std::optional(std::pair{ at_x, at_y }) : std::nullopt; };
        input.spawn_unset = read() != 0;
        input.spawn_found = read() != 0; input.spawn_room = read() != 0; input.defile = read() != 0;
        input.ancient = read(); input.asleep = read() != 0; input.state36 = read() != 0; input.picked = read() != 0;
        if (ai_of(which) == "ImpRide") input.riding = read() != 0;
    }
    if (kAis[std::size_t(which)].late_scene) {
        input.trap_kind = read();
        input.ray_clear.fill(input.usable);                    // FUN_005fd470 answers one for any line
    }
    d2d::rules::Rng seed;
    seed.low = std::uint32_t(std::stoll([&] { std::string text; fields >> text; return text; }()));
    seed.high = std::uint32_t(std::stoll([&] { std::string text; fields >> text; return text; }()));
    input.state = &ctrl[0]; input.state2 = &ctrl[1]; input.state3 = &ctrl[2];
    input.pace = &pace; input.steps = &steps; input.command = &command; input.rally = &rally; input.effects = &effects;
    std::vector<std::pair<int, int>> asks;
    std::istringstream ask_text(line.substr(bar + 1, bar2 - bar - 1));
    for (std::string ask; std::getline(ask_text, ask, ';');) {
        std::istringstream pair(ask);
        int reach = 0, ok = 0;
        if (pair >> reach >> ok) asks.emplace_back(reach, ok);
    }
    std::size_t asked = 0;
    auto away = [&](int reach, bool) {
        assert(asked < asks.size() && asks[asked].first == reach);
        return asks[asked++].second != 0;
    };
    // A circle's walk (asked by its count) and a walk to a point (-1) answer from the same asks.
    const std::function<bool(int, int)> circles = [&](int, int count) { return away(count, false); };
    const std::function<bool(int, int)> reaches = [&](int, int) { return away(-1, false); };
    input.circles = &circles; input.reaches = &reaches;
    std::vector<std::function<Think()>> otherwise;        // a walk asked whether it set off: its next act when not
    input.otherwise = &otherwise;
    const auto& think = kAis[std::size_t(which)];
    const auto ai_name = think.name;
    if (ai_name == "BloodRaven") command = ctrl[2];                // her flag is AI control word 3 in game.exe, the command word here
    const auto first_act = ai_name == "DimVision" ? d2d::rules::dim_vision_think(input, seed)
                   : ai_name == "Terror" ? d2d::rules::terror_think(input, seed, away)
                   : think.other ? d2d::rules::other_think(ai_name, input)
                                 : d2d::rules::mon_think(ai_name, input, seed, away);
    auto act = first_act;
    for (std::size_t tried = 0; tried < otherwise.size(); ++tried) {   // a next act may add its own
        assert(asked < asks.size() && asks[asked].first == act.n);
        if (asks[asked++].second != 0) break;
        const auto next = std::move(otherwise[tried]);
        act = next();
    }
    if (ai_name == "BloodRaven") ctrl[2] = command;
    if (input.dying) effects.push_back(ThinkEffect{ ThinkEffect::command_done, 0, 0 });   // ai.cpp clears the leader's command on a flee (FUN_0058ed10)
    if (rally && ai_name == "Fallen") effects.push_back(ThinkEffect{ ThinkEffect::rally, 0, 0 });                  // the leader's rally, as game.exe's effect
    if (asked != asks.size()) std::fprintf(stderr, "mon_ais %s: %s\n  asked %zu of %zu\n", std::string(ai_name).c_str(), line.c_str(), asked, asks.size());
    assert(asked == asks.size());
    for (const auto& effect : effects)                     // the toggle back clears the scratch words (FUN_005b0e00)
        if (effect.kind == ThinkEffect::toggle) { ctrl[0] = ctrl[1] = 0; if (!effect.value) ctrl[2] = 0; }
    std::vector<std::array<int, 3>> want_effects;
    std::istringstream effect_text(line.substr(bar2 + 1, bar3 - bar2 - 1));
    for (std::string effect; std::getline(effect_text, effect, ';');) {
        std::istringstream three(effect);
        std::array<int, 3> value{};
        if (three >> value[0] >> value[1] >> value[2]) want_effects.push_back(value);
    }
    if (effects.size() != want_effects.size()) std::fprintf(stderr, "mon_ais %s: %s\n  got %zu effects\n", std::string(ai_name).c_str(), line.c_str(), effects.size());
    assert(effects.size() == want_effects.size());
    for (std::size_t k = 0; k < effects.size(); ++k)
        if (int(effects[k].kind) != want_effects[k][0] || effects[k].id != want_effects[k][1] || effects[k].value != want_effects[k][2])
            std::fprintf(stderr, "mon_ais %s: %s\n  got effect %d %d %d\n", std::string(ai_name).c_str(), line.c_str(), int(effects[k].kind), effects[k].id, effects[k].value);
    for (std::size_t k = 0; k < effects.size(); ++k)
        assert(int(effects[k].kind) == want_effects[k][0] && effects[k].id == want_effects[k][1] && effects[k].value == want_effects[k][2]);
    std::istringstream tail(line.substr(bar3 + 1));
    std::array<long long, 16> want{};
    for (auto& value : want) tail >> value;
    const int y = act.spot ? 1 : act.y;
    // Not claimed (the pace is): the Brute's move is game.exe's FUN_005ded40 (a mode-2 move, d2d: walk 7), and the Rogue's run
    // carries FUN_005defb0's flags 3, which ai.cpp does not read on a run.
    const bool brute_move = ai_name == "Brute" && act.act == MonAct::walk && want[0] == int(MonAct::run);
    const bool rogue_run = ai_name == "CorruptRogue" && act.act == MonAct::run && want[0] == int(MonAct::run);
    const bool same = (int(act.act) == want[0] || brute_move) && (act.n == want[1] || rogue_run) && act.x == want[2] && y == want[3] && int(act.unit) == want[4] && act.wait == want[5] && act.event == want[6]
                   && pace == want[7] && steps == want[8] && ctrl[0] == want[9] && ctrl[1] == want[10] && ctrl[2] == want[11]
                   && seed.low == std::uint32_t(want[12]) && seed.high == std::uint32_t(want[13]) && (which != 21 || cast_word == want[14]);
    if (!same) std::fprintf(stderr, "mon_ais %s: %s\n  got %d %d %d %d %d %d %d | %d %d | %d %d %d | %u %u\n", std::string(ai_name).c_str(), line.c_str(),
                            int(act.act), act.n, act.x, y, int(act.unit), act.wait, act.event, pace, steps, ctrl[0], ctrl[1], ctrl[2], seed.low, seed.high);
    assert(same);
}

}  // namespace

// The committed cases, or `--cases <file>`'s.
int main(int argc, char** argv) try {
    static const std::string_view kCases[] = {   // not constexpr: their lengths pass the step limit
#include "mon_ais3_cases.inc"
#include "mon_ais4_cases.inc"
#include "mon_ais5_cases.inc"
#include "mon_ais_act1_cases.inc"
#include "mon_ais_baal_cases.inc"
#include "mon_ais_cases.inc"
#include "mon_ais_coldworm_cases.inc"
#include "mon_ais_imp_ride_cases.inc"
#include "mon_ais_late_cases.inc"
#include "mon_ais_pace_cases.inc"
#include "mon_ais_uber_cases.inc"
#include "mon_ais_unplaced_cases.inc"
    };
    int checked = 0;
    if (argc == 1) {
        for (const std::string_view line : kCases) { run_case(std::string(line)); ++checked; }
    } else if (argc == 3 && std::string_view(argv[1]) == "--cases") {
        std::ifstream file(argv[2]);
        for (std::string line; std::getline(file, line);)
            if (!line.empty()) { run_case(line); ++checked; }
    } else {
        throw std::invalid_argument("usage: test_mon_ais [--cases <file>]");
    }
    if (checked <= 300) throw std::runtime_error("too few cases");
    std::printf("ok: %d cases\n", checked);
    return EXIT_SUCCESS;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_mon_ais: %s\n", error.what());
    return EXIT_FAILURE;
}
