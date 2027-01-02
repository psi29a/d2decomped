// SPDX-License-Identifier: GPL-3.0-or-later
// Monsters, uniques, pets and mercenaries.
#pragma once

#include "../npc.hpp"

#include <mon_equip.hpp>
#include <montypes.hpp>
#include <uniques.hpp>

#include <array>
#include <cstddef>
#include <cstdlib>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

struct MonsterTables {
    // PetType.txt rows (Skills.txt pettype names one; "hireable" the merc's):
    // the automap marks it (FUN_00478d90), its portrait (FUN_00494020: icon
    // type 1 one, 2 a count, 3 one of several; the icon by MonStats class,
    // else baseicon, under Hireables\), its name key and life bar.
    struct PetType {
        std::string type;                                // its "pet type"
        bool automap = false, draw_life = false;
        bool unsummon = false;                           // Unsummon takes it (+4 bit 3)
        bool warp = false, range = false;                // what a relocation of its owner does with it (rules::relocated_pet)
        int group = 0;                                   // group: mutually exclusive PetType rows (> 0, FUN_00575720)
        int base_max = 0;                                // basemax: its cap when no skill of the owner's names it (FUN_00575900)
        int icon_type = 0;
        std::string name, base_icon;
        std::array<std::pair<int, std::string>, 4> class_icons{};   // mclass1..4 -> micon1..4
    };
    std::vector<PetType> pet_types;                     // in the file's order (the portraits')
    // SuperUniques.txt (without its Expansion row): name, MonStats row of
    // its Class, minions.
    struct SuperUnique { std::string name; int type = -1, min_grp = 0, max_grp = 0; std::vector<int> mods; std::array<std::string, 3> treasure_classes;
                         std::array<int, 3> utrans{}; bool autopos = false, stacks = false;   // Utrans by difficulty: its colour; AutoPos, Stacks
                         std::string sound; };                                                   // MonSound: its own MonSounds row (rules::boss_sound)
    std::vector<SuperUnique> superuniques;
    d2d::rules::UMods umods;                           // MonUMod.txt: champion / unique mods and constants
    std::array<std::vector<std::string>, 3> unique_names;   // UniquePrefix / Suffix / Appellation, resolved
    std::array<std::string, 2> unique_formats;         // strings 0x6b9 ("%0 %1"), 0x6ba ("%0 %1 %2")
    // Mercenary units by hireling.txt Id (the save's merc type): the
    // monster, and the first name key (merc01, merca201, MercX101, ...).
    // hire_desc: hireling.txt HireDesc as its hiredesc.txt row (0 None;
    // FUN_00655720 links it to row +0xd2), for the hire list's second line.
    struct Merc { Npc npc; std::string name_first; int hire_desc = 0; };
    // MonSeq.txt: a monster skill's sequence (its MonStats Sk*mode names
    // one), frame by frame: the mode played, its frame, the event (1 a hit).
    struct MonSeqFrame { std::string mode; int frame = 0, event = 0; };
    std::unordered_map<std::string, std::vector<MonSeqFrame>> mon_seqs;
    std::unordered_map<int, Merc> mercs;
    d2d::rules::Monsters monsters;                      // MonStats / MonStats2 / MonLvl
    std::vector<Npc> mon_npc;                           // by MonStats row: its composite recipe
    // 0x586b30: the map read, nothing past its end.
    std::vector<std::size_t> mon_bin;                  // game.exe's MonStats unit ids -> rows (no Expansion row)
    std::vector<bool> mon_is_npc;                      // by MonStats row: MonStats npc
    // MonEquip.txt (FUN_00659e60), and by MonStats row its first row there
    // (MonStats +0x2a, -1 none): rules::monster_gear's tables.
    std::vector<d2d::rules::MonEquipRow> mon_equip;
    std::vector<int> mon_equip_first;
};

}  // namespace d2d::game
