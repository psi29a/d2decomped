// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// What d2d loads from Skills.txt, CharStats.txt and MonStats.txt where
// game.exe has a getter: a skill's reqlevel (FUN_00644710), class
// (FUN_00645040) and AI mana cost (FUN_006459f0), each class's skills
// (FUN_00646140 / FUN_006460f0) and the walk velocities (FUN_0056e5b0).
// --dump prints them as tools/emu/skill_rows.py prints game.exe's (needs the
// 1.14d data). Without it, rules::ai_mana_cost alone is checked: no game data.
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <pets.hpp>

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string_view>

namespace fs = std::filesystem;

namespace {

// Every row's line, in skill_rows.py's order.
void dump(const d2d::game::GameData& data) {
    for (std::size_t id = 0; id < data.skills.rows.size(); ++id) {
        const auto& skill = data.skills.rows[id];
        const int cls = id < data.skill_class.size() ? data.skill_class[id] : -1;
        const int reqlevel = id < data.rules.skill_levels.size() ? data.rules.skill_levels[id].first : 0;
        std::printf("skill %zu %d %d", id, reqlevel, cls < 0 ? 7 : cls);
        for (const int level : { int{ 1 }, int{ 2 }, int{ 10 }, int{ 40 } })
            std::printf(" %d", d2d::rules::ai_mana_cost(skill.mana, skill.lvlmana, skill.manashift, level));
        std::printf("\n");
    }
    for (std::size_t cls = 0; cls < data.skills.class_ids.size(); ++cls) {
        std::printf("class %zu", cls);
        for (const int id : data.skills.class_ids[cls]) std::printf(" %d", id);
        std::printf("\n");
        // The items' staff mods count from the class's first (rules.class_first_skill).
        if (data.skills.class_ids[cls].empty() || data.skills.class_ids[cls].front() != data.rules.class_first_skill[cls])
            std::printf("class %zu starts at %d for items\n", cls, data.rules.class_first_skill[cls]);
    }
    for (std::size_t cls = 0; cls < data.walk_velocity.size(); ++cls) std::printf("walk player %zu %d\n", cls, data.walk_velocity[cls]);
    for (std::size_t row = 0; row < data.monsters.types.size(); ++row) std::printf("walk monster %zu %d\n", row, data.monsters.types[row].velocity);
}

}  // namespace

// The AI mana cost; with --dump, every loaded row.
int main(int argc, char** argv) try {
    using d2d::rules::ai_mana_cost;
    static_assert(ai_mana_cost(10, 1, 8, 1) == 10 && ai_mana_cost(10, 1, 8, 5) == 14);
    static_assert(ai_mana_cost(10, 1, 7, 2) == 5);          // the low bits go: 11 x 128 / 256
    static_assert(ai_mana_cost(2, -1, 8, 10) == 0);         // never below 0
    if (argc < 2 || std::string_view(argv[1]) != "--dump") { std::puts("OK: the AI's mana cost (FUN_006459f0)"); return 0; }
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    if (!mpq_dir) { std::fprintf(stderr, "test_skill_rows --dump: set D2_MPQ_DIR\n"); return 1; }
    auto data = d2d::game::load_game_data(fs::path(mpq_dir), patch ? fs::path(patch) : fs::path{}, 0x1234);
    if (!data || !data->patched) { std::fprintf(stderr, "test_skill_rows --dump: needs the 1.14d data (D2_PATCH_INSTALLER)\n"); return 1; }
    dump(*data);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_skill_rows: %s\n", error.what());
    return 1;
}
