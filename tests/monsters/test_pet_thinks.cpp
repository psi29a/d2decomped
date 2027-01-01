// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The pets' thinks but NecroPet's (rules::*_think on PetBrain) against
// game.exe's own runs: tests/pet_ais_cases.inc (tools/emu/pet_ais.py --dump), or
// with `--cases <file>` every case of a run (pet_ais.py --all <file>). The
// follow / decide / move answers are replayed: the scene, the calls each think
// makes, what it comes to, its AI control and its seed.
#include <merc.hpp>
#include <pets.hpp>
#include <rules.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <fstream>
#include <istream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

namespace {

using d2d::rules::PetAct;
using d2d::rules::PetUnit;

// Throws when d2d's think doesn't do what game.exe's did (`what` names the field).
void expect(bool holds, const char* what) {
    if (!holds) throw std::runtime_error(what);
}

struct Replay {
    std::vector<std::string> calls;
    std::size_t next = 0;
    // The next logged call's numbers; it must be of `kind`.
    std::vector<int> call(char kind) {
        expect(next < calls.size(), "call");
        std::istringstream fields(calls[next++]);
        char got = 0;
        fields >> got;
        expect(got == kind, "call");
        std::vector<int> values;
        for (int value = 0; fields >> value;) values.push_back(value);
        return values;
    }
    // A move (FUN_005a7c20) as game.exe asked it; answers whether it found a path.
    bool try_move(const d2d::rules::MercMove& move) {
        const auto want = call('m');
        expect(move.mode == want[2] && move.unit == want[3] && move.type == want[4] && move.pct == want[5] && move.steps == want[6], "calls");
        expect(move.unit != 0 || move.mode == 0 || ((move.x & 0xffff) == want[0] && (move.y & 0xffff) == want[1]), "calls");
        return want[7] != 0;
    }
    // A follow (FUN_005e3ea0), answered from the case.
    bool follow(int mode, bool run, int pct, int reach) {
        const auto want = call('f');
        expect(mode == want[0] && int(run) == want[1] && pct == want[2] && reach == want[3], "calls");
        return want[4] != 0;
    }
    // Follow or fight (FUN_005e45d0), answered from the case.
    bool decide(PetUnit foe, bool melee, bool stay, int reach) {
        const auto want = call('d');
        expect(int(foe) == want[0] && int(melee) == want[1] && int(stay) == want[2] && reach == want[3], "calls");
        return want[4] != 0;
    }
    // The teleport into the owner's room (FUN_00554ea0).
    bool teleport() { return call('t')[0] != 0; }
    // The Shadow Warrior's hands: nothing to log.
    void give_hands() {}
    // A stand of -7 frames, which the tail reads as "followed".
    [[nodiscard]] PetAct followed() const { return { .kind = PetAct::Kind::stand, .frames = -7 }; }
};

// One case line: false when d2d's think differs from game.exe's run.
// NOLINTNEXTLINE(readability-function-cognitive-complexity): one case's fields in order
void run_case(const std::string& line) {
    const auto bar = line.find('|'), bar2 = line.rfind('|');
    std::istringstream fields(line.substr(0, bar));
    auto read = [&] { int value = 0; fields >> value; return value; };
    d2d::rules::PetScene scene;
    const int which = read();
    scene.cls = read(); scene.owner = read() != 0; scene.owner_id = read(); scene.owner_mode = read(); scene.town = read() != 0; scene.frame = read();
    for (std::size_t unit = 1; unit < 6; ++unit) { scene.spot[unit].first = read(); scene.spot[unit].second = read(); }
    for (std::size_t from = 1; from < 6; ++from) for (std::size_t to = 1; to < 6; ++to) scene.gap[from][to] = read();
    for (std::size_t from = 1; from < 6; ++from) for (std::size_t to = 1; to < 6; ++to) scene.distance[from][to] = read();
    scene.foe = read() != 0; scene.foe_melee = read() != 0; scene.foe2 = read() != 0; scene.foe2_melee = read() != 0; scene.nearby = read() != 0;
    scene.foe_distance = read(); scene.foe2_distance = read();
    scene.driver = read() != 0; scene.driver_melee = read() != 0; scene.driver_distance = read();
    for (std::size_t unit = 1; unit < 6; ++unit) scene.clear[unit] = read() != 0;
    for (std::size_t unit = 1; unit < 6; ++unit) scene.melee_of[unit] = read() != 0;
    for (std::size_t unit = 1; unit < 6; ++unit) scene.dying[unit] = read() != 0;
    scene.poisoned = read() != 0; scene.slowed = read() != 0; scene.raging = read() != 0;
    scene.poison_resist = read(); scene.life = read(); scene.mana = read(); scene.max_life = read(); scene.max_mana = read();
    scene.skill_calc = read(); scene.skill_level = read(); scene.skill_mode = read(); scene.corpse_id = read(); scene.radius = read();
    for (auto& value : scene.aip) value = read();
    scene.skill1 = read(); scene.skill2 = read(); scene.mode1 = read(); scene.mode2 = read(); scene.velocity = read(); scene.run = read();
    if (const bool corpse = read() != 0; which == 6) scene.nearby = corpse;   // the Death Sentry's corpse is its `nearby`
    scene.ends = read() != 0;
    for (auto& [end_x, end_y] : scene.end) { end_x = read(); end_y = read(); }
    scene.left = read(); scene.right = read(); scene.owner_class = read(); scene.pet_attack = read() != 0;
    scene.aip8_nightmare = read(); scene.aip8_hell = read();
    for (auto& skill : scene.skills) { skill.id = read(); skill.cls = read(); skill.ai_ok = read() != 0; skill.mana = read(); skill.kind = read(); skill.mode = read(); skill.delay = scene.skill_calc; }
    std::array<int, 3> ctrl{};
    for (auto& value : ctrl) value = read();
    d2d::rules::Rng seed;
    seed.low = std::uint32_t(std::stoll([&] { std::string text; fields >> text; return text; }()));
    seed.high = std::uint32_t(std::stoll([&] { std::string text; fields >> text; return text; }()));
    Replay world;
    std::istringstream call_text(line.substr(bar + 1, bar2 - bar - 1));
    for (std::string call; std::getline(call_text, call, ';');)
        if (call.find_first_not_of(' ') != std::string::npos) world.calls.push_back(call.substr(call.find_first_not_of(' ')));
    d2d::rules::PetBrain brain(scene, seed, ctrl, world);
    switch (which) {
    case 0: d2d::rules::hydra_think(brain); break;
    case 1: d2d::rules::totem_think(brain); break;
    case 2: d2d::rules::poison_creeper_think(brain); break;
    case 3: case 4: d2d::rules::cycle_vine_think(brain); break;
    case 5: d2d::rules::sentry_think(brain); break;
    case 6: d2d::rules::death_sentry_think(brain); break;
    case 7: d2d::rules::blade_sentinel_think(brain); break;
    case 8: d2d::rules::raven_think(brain); break;
    case 9: d2d::rules::druid_bear_think(brain); break;
    case 10: d2d::rules::spirit_wolf_think(brain); break;
    case 12: d2d::rules::shadow_warrior_think(brain); break;
    default: d2d::rules::fenris_think(brain); break;
    }
    expect(world.next == world.calls.size(), "calls left");
    std::istringstream tail(line.substr(bar2 + 1));
    std::string kind;
    int frames = 0, unreachable = 0, unit = 0, skill = 0, mode = 0, x = 0, y = 0;
    tail >> kind >> frames >> unreachable >> unit >> skill >> mode >> x >> y;
    using Kind = PetAct::Kind;
    const auto& act = brain.act;
    const bool same = kind == "followed" ? act.kind == Kind::stand && act.frames == -7
        : kind == "stand"  ? act.kind == Kind::stand && act.frames == frames
        : kind == "failed" ? act.kind == Kind::failed
        : kind == "die"    ? act.kind == Kind::die
        : kind == "moved"  ? act.kind == Kind::moved
        : kind == "chase"  ? act.kind == Kind::chase && int(act.unit) == unit
        : kind == "swing"  ? act.kind == Kind::swing && int(act.unit) == unit && act.frames == frames
        : kind == "skill"  ? act.kind == Kind::skill && int(act.unit) == unit && act.skill == skill && act.mode == mode && act.frames == frames && act.x == x && act.y == y
        : kind == "seq"    ? act.kind == Kind::seq && int(act.unit) == unit && act.skill == skill
                           : false;
    expect(same, "act");
    expect(int(act.unreachable) == unreachable, "unreachable");
    for (auto& value : ctrl) { int want = 0; tail >> want; expect(value == want, "ctrl"); }
    std::uint32_t low = 0, high = 0;
    tail >> low >> high;
    expect(seed.low == low && seed.high == high, "seed");
}

}  // namespace

// The committed cases, or `--cases <file>`'s.
int main(int argc, char** argv) try {
    static constexpr std::string_view kCases =
#include "pet_ais_cases.inc"
        ;
    std::ifstream file;
    std::istringstream embedded{ std::string(kCases) };
    const bool from_file = argc == 3 && std::string_view(argv[1]) == "--cases";
    if (from_file) {
        file.open(argv[2]);
        if (!file) throw std::runtime_error("can't read the case file");
    } else if (argc != 1) {
        throw std::invalid_argument("usage: test_pet_thinks [--cases <file>]");
    }
    std::istream& lines = from_file ? static_cast<std::istream&>(file) : embedded;
    int checked = 0;
    for (std::string line; std::getline(lines, line);) {
        if (line.empty()) continue;
        try {
            run_case(line);
        } catch (const std::exception& error) {
            std::fprintf(stderr, "case %d (%s): %s\n", checked, error.what(), line.c_str());
            return EXIT_FAILURE;
        }
        ++checked;
    }
    if (checked <= 100) throw std::runtime_error("too few cases");
    std::printf("ok: %d cases\n", checked);
    return EXIT_SUCCESS;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_pet_thinks: %s\n", error.what());
    return EXIT_FAILURE;
}
