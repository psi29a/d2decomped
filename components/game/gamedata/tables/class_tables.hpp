// SPDX-License-Identifier: GPL-3.0-or-later
// The seven classes and their skills: Skills.txt, CharStats.txt.
#pragma once

#include <rules.hpp>
#include <skills.hpp>

#include <array>
#include <string>
#include <vector>

namespace d2d::game {

struct ClassTables {
    std::vector<std::string> skill_name;         // string key
    std::vector<int>         skill_class;        // CharStats row, -1 none
    struct ClassStrs { std::string all_skills, tab[3], only; };
    std::array<ClassStrs, 7> class_strs;
    std::array<d2d::rules::ClassGains, 7> class_gains{};   // by d2s class (CharStats)
    // A new character's start (CharStats.txt): str, dex, int (energy), vit,
    // stamina, hpadd; item1..10 with their loc and count; StartSkill;
    // Skill 1..10 (record +0xae), the general skills every one of the class
    // has at level 1 (FUN_00647ee0), by Skills.txt name.
    struct ClassStart {
        int str = 0, dex = 0, ene = 0, vit = 0, stamina = 0, hpadd = 0;
        struct Item { std::string code, loc; int count = 0; };
        std::vector<Item> items;
        std::string start_skill;
        std::vector<std::string> skills;
    };
    std::array<ClassStart, 7> class_start{};
    // CharStats WalkVelocity / RunVelocity by d2s class. Running adds
    // run*100/walk - 100 to velocitypercent (FUN_00620e80): +50%.
    std::array<int, 7> walk_velocity{ 6, 6, 6, 6, 6, 6, 6 }, run_velocity{ 9, 9, 9, 9, 9, 9, 9 };
    std::array<int, 7> run_drain{ 20, 20, 20, 20, 20, 20, 20 };   // CharStats RunDrain (CharStats +0x42)
    d2d::rules::SkillTables skills;                     // Skills.txt, compiled calcs (skills.hpp)
};

}  // namespace d2d::game
