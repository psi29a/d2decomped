// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// test-sources: apps/d2d/session/host_shows.cpp
// test-includes: apps/d2d
// Another player's skills in a joined game (apps/d2d/session/host_shows.hpp): each class's send what their client functions
// (FUN_004c6680's table, 0x727ba8) do, and a missile stops at the monster it strikes.
#include "session/host_shows.hpp"

#include <ai.hpp>
#include <ai/units.hpp>
#include <d2s_items.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <spawning.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <iterator>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace fs = std::filesystem;
using namespace d2d::game;
using d2d::client::HostShows;

namespace {

void check(bool right, const std::string& what) { if (!right) throw std::runtime_error(what); }

struct Row { const char* skill; int cls; const char* weapon; const char* missile; int least; };

// `least`: how many of the row are up at once at some frame, at skill level 5.
constexpr Row kRows[] = {
    { "Attack", 0, "sbw", "arrow", 1 },
    { "Throw", 0, "jav", "javelin", 1 },
    { "Throw", 0, "gps", "stranglinggaspotion", 1 },
    { "Magic Arrow", 0, "sbw", "magicarrow", 1 },
    { "Multiple Shot", 0, "sbw", "multipleshotarrow", 4 },
    { "Multiple Shot", 0, "lxb", "multipleshotbolt", 4 },
    { "Guided Arrow", 0, "sbw", "guidedarrow", 1 },
    { "Strafe", 0, "sbw", "strafearrow", 1 },
    { "Poison Javelin", 0, "jav", "poisonjav", 1 },
    { "Charged Strike", 0, "jav", "chargedstrikebolt", 3 },
    { "Fire Bolt", 1, "sst", "firebolt", 1 },
    { "Charged Bolt", 1, "sst", "chargedbolt", 5 },
    { "Frost Nova", 1, "sst", "frostnova", 64 },
    { "Inferno", 1, "sst", "infernoflame1", 3 },
    { "Lightning", 1, "sst", "lightningbolt", 1 },
    { "Chain Lightning", 1, "sst", "chainlightning", 1 },
    { "Fire Wall", 1, "sst", "firewallmaker", 2 },
    { "Meteor", 1, "sst", "meteorcenter", 1 },
    { "Blizzard", 1, "sst", "blizzardcenter", 1 },
    { "Frozen Orb", 1, "sst", "frozenorb", 1 },
    { "Teeth", 2, "wnd", "teeth", 5 },
    { "Bone Spear", 2, "wnd", "bonespear", 1 },
    { "Bone Spirit", 2, "wnd", "bonespirit", 1 },
    { "Amplify Damage", 2, "wnd", "cursecenter", 1 },
    { "Blessed Hammer", 3, "ssd", "blessedhammer", 1 },
    { "Fist of the Heavens", 3, "ssd", "fistoftheheavensdelay", 1 },
    { "Holy Bolt", 3, "ssd", "holybolt", 1 },
    { "Howl", 4, "ssd", "howl", 64 },
    { "Double Throw", 4, "tkf", "throwknife", 1 },
    { "Firestorm", 5, "clb", "firestormmaker", 3 },
    { "Molten Boulder", 5, "clb", "moltenboulderemerge", 1 },
    { "Eruption", 5, "clb", "erruption center", 1 },
    { "Twister", 5, "clb", "twister", 3 },
    { "Tornado", 5, "clb", "tornado", 1 },
    { "Volcano", 5, "clb", "volcano", 1 },
    { "Fire Trauma", 6, "ktr", "bomb in air", 1 },
    { "Shock Field", 6, "ktr", "shock field in air", 5 },
    { "Blade Fury", 6, "ktr", "bladefragment2", 1 },
};

struct MonsterRow { const char* monster; const char* skill; const char* mode; const char* missile; int least; };

constexpr MonsterRow kMonsterRows[] = {
    { "diablo", "DiabFire", "S1", "diabfire", 64 },
    { "diablo", "DiabLight", "S1", "diablight", 3 },
    { "diablo", "PrimeFirewall", "S3", "vampirefirewallmaker", 2 },
    { "mephisto", "PrimeBolt", "SC", "chargedstrikebolt", 3 },
    { "mephisto", "MephFrostNova", "SC", "mephfrostnova", 64 },
    { "mephisto", "Blizzard", "SC", "blizzardcenter", 1 },
    { "mephisto", "PrimePoisonNova", "SC", "primepoisoncloud", 1 },
    { "andariel", "AndrialSpray", "SC", "andarielspray", 3 },
    { "baalcrab", "Baal Nova", "SC", "baal nova", 64 },
    { "baalcrab", "Baal Inferno", "S1", "baal inferno", 3 },
    { "baalcrab", "Baal Cold Missiles", "SC", "baal cold maker", 1 },
    { "vampire3", "VampireMeteor", "SC", "vampiremeteorcenter", 1 },
    { "vampire1", "VampireFirewall", "SC", "vampirefirewallmaker", 2 },
    { "cantor3", "MonBlizzard", "SC", "monblizcenter", 1 },
    { "corruptrogue3", "CountessFirewall", "SC", "countessfirewallmaker", 2 },
    { "doomknight2", "MonBoneSpirit", "SC", "monbonespirit", 1 },
    { "fingermage1", "FingerMageSpider", "A2", "fingermagespider", 1 },
    { "fetishshaman1", "FetishInferno", "S1", "fetishinferno1", 3 },
    { "megademon1", "MegademonInferno", "S1", "megademoninferno", 3 },
    { "imp1", "ImpBolt", "S1", "imp charged bolt", 1 },
    { "imp1", "Imp Inferno", "S1", "impinfernoflame1", 2 },
    { "deathmauler1", "DeathMaul", "S1", "death mauler", 1 },
};

d2d::d2s::Item held(const GameData& data, const char* code) {
    d2d::d2s::Item item;
    item.code = code;
    item.location = d2d::d2s::item_location::kEquipped;
    item.slot = d2d::d2s::body_location::kRightArm;
    item.quantity = 1;
    item.flags = 0x10;              // identified
    item.durability = item.max_durability = 20;
    check(data.rules.item_info.contains(code), std::string("no item ") + code);
    return item;
}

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
    const auto spawning = start_spawning(*data, 0);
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
    const int fallen = data->monsters.row("fallen1");
    std::vector<Monster> monsters{ make_monster(*data, fallen, from_x + 4, from_y, rng, 0, true, 1, moor->id) };
    monsters[0].id = 900;
    const int life = monsters[0].hit_points;

    const std::vector<HostShows::Spot> players{ { .id = 3, .x = from_x, .y = from_y } };

    int wrong = 0;
    for (const auto& row : kRows) {
        const auto skill = data->skills.by_name.find(row.skill);
        check(skill != data->skills.by_name.end(), std::string("no skill ") + row.skill);
        HostShows shows(*data);
        std::uint32_t now = 40000;
        std::vector<d2d::d2s::Item> worn{ held(*data, row.weapon) };
        if (const std::string_view weapon = row.weapon; weapon == "sbw" || weapon == "lxb") {
            worn.push_back(held(*data, weapon == "sbw" ? "aqv" : "cqv"));
            worn.back().slot = d2d::d2s::body_location::kLeftArm;
        } else if (weapon == "tkf") {
            worn.push_back(worn.front());
            worn.back().slot = d2d::d2s::body_location::kLeftArm;
        }
        shows.cast({ .id = 3, .cls = row.cls, .level = 30, .worn = std::move(worn), .x = from_x, .y = from_y },
                   { .skill = skill->second, .level = 5, .target = 900, .to_x = from_x + 4, .to_y = from_y, .at_ms = now });
        std::set<std::string> seen;
        int most = 0;
        for (int frame = 0; frame < 75; ++frame) {
            now += 40;
            shows.step(*moor, spawning, monsters, players, now);
            int shown = 0;
            for (const auto& missile : shows.missiles()) {
                const auto found = std::ranges::find_if(data->missiles, [&](const auto& entry) { return &entry.second == missile.info; });
                if (found == data->missiles.end()) continue;
                seen.insert(found->first);
                shown += found->first == row.missile;
            }
            most = std::max(most, shown);
        }
        if (most < row.least) {
            ++wrong;
            std::printf("%s (%s): %d of %s, not %d; seen:", row.skill, row.weapon, most, row.missile, row.least);
            for (const auto& name : seen) std::printf(" [%s]", name.c_str());
            std::puts("");
        }
        check(!shows.take_cues().empty(), std::string(row.skill) + " is silent");
    }
    for (const auto& row : kMonsterRows) {
        const int type = data->monsters.row(row.monster);
        check(type >= 0, std::string("no monster ") + row.monster);
        auto caster = make_monster(*data, type, from_x + 4, from_y, rng, 0, true, 1, moor->id);
        caster.id = 901;
        const int skill = row.skill ? data->skills.by_name.at(row.skill) : -1;
        HostShows shows(*data);
        std::uint32_t now = 40000;
        const std::vector<Monster> hosted{ caster };
        shows.cast(caster, { .skill = skill, .mode = row.mode, .sequence = skill_seq(*data, data->monsters.types[std::size_t(type)], skill) != nullptr,
                             .target = 3, .to_x = from_x, .to_y = from_y, .at_ms = now });
        std::set<std::string> seen;
        int most = 0;
        for (int frame = 0; frame < 75; ++frame) {
            now += 40;
            shows.step(*moor, spawning, hosted, players, now);
            int shown = 0;
            for (const auto& missile : shows.missiles())
                if (const auto found = std::ranges::find_if(data->missiles, [&](const auto& entry) { return &entry.second == missile.info; }); found != data->missiles.end()) {
                    seen.insert(found->first);
                    shown += found->first == row.missile;
                }
            most = std::max(most, shown);
        }
        if (most < row.least) {
            ++wrong;
            std::printf("%s's %s: %d of %s, not %d; seen:", row.monster, row.skill ? row.skill : row.mode, most, row.missile, row.least);
            for (const auto& name : seen) std::printf(" [%s]", name.c_str());
            std::puts("");
        }
    }
    check(monsters[0].hit_points == life, "a show hurt the host's monster");
    check(wrong == 0, std::to_string(wrong) + " skills don't show");

    // Hit or walking off, a monster breathes no more: only the flames already out burn on.
    const auto flames_after = [&](std::string_view cut_by) {
        const int type = data->monsters.row("megademon1");
        std::vector<Monster> hosted{ make_monster(*data, type, from_x + 4, from_y, rng, 0, true, 1, moor->id) };
        hosted[0].id = 901;
        HostShows shows(*data);
        shows.cast(hosted[0], { .skill = data->skills.by_name.at("MegademonInferno"), .mode = "S1", .target = 3, .to_x = from_x, .to_y = from_y, .at_ms = 40000 });
        std::uint32_t now = 40000;
        for (int frame = 0; frame < 5; ++frame) shows.step(*moor, spawning, hosted, players, now += 40);
        check(!shows.missiles().empty(), "the breath never began");
        const auto cut_at = now;
        hosted[0].mode = cut_by;
        hosted[0].unit.walking = cut_by == "WL";
        int born = 0;
        for (int frame = 0; frame < 10; ++frame) {
            shows.step(*moor, spawning, hosted, players, now += 40);
            born += int(std::ranges::count_if(shows.missiles(), [&](const Missile& missile) { return missile.born > cut_at; }));
        }
        return born;
    };
    check(flames_after("S1") > 0 && flames_after("GH") == 0 && flames_after("DT") == 0 && flames_after("WL") == 0, "a cut breath goes on");

    // A bolt is gone at the monster, and flies past where none stands; a caster who walks off sends nothing.
    const auto farthest = [&](std::vector<Monster> about, bool walks) {
        HostShows shows(*data);
        shows.cast({ .id = 3, .cls = 1, .level = 30, .worn = { held(*data, "sst") }, .x = from_x, .y = from_y },
                   { .skill = data->skills.by_name.at("Fire Bolt"), .level = 5, .to_x = from_x + 4, .to_y = from_y, .at_ms = 40000 });
        if (walks) shows.interrupt(3);
        float reached = from_x;
        for (std::uint32_t now = 40040; now < 43000; now += 40) {
            shows.step(*moor, spawning, about, players, now);
            for (const auto& missile : shows.missiles())
                if (missile.velocity_x != 0) reached = std::max(reached, float(missile.x));
        }
        return reached - from_x;
    };
    check(farthest({}, true) == 0, "a cast cut short still sent its bolt");
    const float past = farthest({}, false), stopped = farthest(monsters, false);
    check(past > 5 && stopped > 2 && stopped < 4.5f, "the bolt flew " + std::to_string(stopped) + " cells to a monster at 4, " + std::to_string(past) + " with none");
    std::printf("OK: %zu skills of another player and %zu of monsters show\n", std::size(kRows), std::size(kMonsterRows));
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "FAIL: %s\n", error.what());
    return 1;
}
