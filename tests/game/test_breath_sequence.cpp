// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// Baal's Inferno plays as a sequence (seq_baalinferno): its event-4 row runs do 95 (FUN_005cc4e0), which then runs again
// every calc3 frames till the end its start set (FUN_005cc240: calc2 frames on).

#include <ai.hpp>
#include <ai/units.hpp>
#include <breath.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <limits>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

void check(bool right, const std::string& what) { if (!right) throw std::runtime_error(what); }

}  // namespace

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0xb97a530c);
    check(data.has_value(), "no game data");
    if (!data->patched) { std::printf("SKIP: these checks are 1.14d's (set D2_PATCH_INSTALLER)\n"); return D2D_TEST_SKIPPED; }

    const Level* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    check(moor != nullptr, "no Blood Moor");
    // Open ground: eight cells clear for missiles both ways.
    float from_x = 0, from_y = 0;
    for (int cell_y = 10; cell_y + 10 < moor->ds1.height() && from_x == 0; ++cell_y)
        for (int cell_x = 10; cell_x + 10 < moor->ds1.width() && from_x == 0; ++cell_x) {
            bool open = true;
            for (int step = -40; step <= 40 && open; ++step)
                open = !moor->blocked(float(cell_x) + 0.5f + float(step) / 5, float(cell_y) + 0.5f, 0x0f05) && !moor->blocked(float(cell_x) + 0.5f, float(cell_y) + 0.5f + float(step) / 5, 0x0f05);
            if (open) { from_x = float(cell_x) + 0.5f; from_y = float(cell_y) + 0.5f; }
        }
    check(from_x > 0, "no open ground");

    d2d::rules::Rng rng(7);
    auto baal = make_monster(*data, data->monsters.row("baalcrab"), from_x, from_y, rng, 0, true, 1, moor->id);
    const auto& skill = *data->skills.get(data->skills.by_name.at("Baal Inferno"));
    const auto* rows = skill_seq(*data, data->monsters.types[std::size_t(baal.type)], skill.id);
    check(rows != nullptr, "Baal Inferno has no sequence");
    const auto event = std::ranges::find(*rows, 4, &GameData::MonSeqFrame::event);
    check(event != rows->end(), "no event-4 row");

    constexpr std::uint32_t kStart = 40000;
    baal.skill = skill.id;
    set_mode(*data, baal, "S1", kStart);
    baal.mode_until = kStart + std::uint32_t(rows->size()) * 40;
    baal.next_act = std::numeric_limits<std::uint32_t>::max();
    const int length = d2d::rules::eval_calc(data->skills, skill.calc[1], {}, skill.id, 1), every = d2d::rules::eval_calc(data->skills, skill.calc[2], {}, skill.id, 1);
    baal.breath_until = std::uint32_t(d2d::rules::breath_end(int(kStart / 40), length)) * 40;
    std::vector<Foe> foes(1);
    foes[0].x = from_x + 4; foes[0].y = from_y;

    std::vector<std::uint32_t> flames;
    for (std::uint32_t now = kStart; now < kStart + 60 * 40; now += 40) {
        std::vector<Missile> made;
        monster_update(*data, *moor, baal, foes, rng, now, 0.04f, Crowd{}, made, std::span(&baal, 1));
        for (const auto& missile : made)
            if (missile.info == &data->missiles.at("baal inferno")) flames.push_back(now);
        if (baal.breath < 0 && !flames.empty()) break;
    }
    check(!flames.empty(), "Baal breathed no fire");
    const auto first = flames.front();
    std::vector<std::uint32_t> due{ first };
    while (due.back() < baal.breath_until) due.push_back(due.back() + std::uint32_t(every) * 40);
    check(first >= kStart + std::uint32_t(event - rows->begin()) * 40, "a flame before the event's row");
    check(first < baal.breath_until, "the first flame came after the breath's end");
    check(flames == due, "the flames came at other frames: " + std::to_string(flames.size()) + ", not " + std::to_string(due.size()));
    std::printf("OK: Baal's Inferno makes %zu flames\n", flames.size());
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
