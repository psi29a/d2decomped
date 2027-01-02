// SPDX-License-Identifier: GPL-3.0-or-later
// Items: their rules, names, text and requirements.
#pragma once

#include <cube.hpp>
#include <d2s_items.hpp>
#include <rules.hpp>

#include <array>
#include <optional>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

struct ItemRows {
    // Items: parse tables (needs 1.14d ItemStatCost.txt), per-code
    // inventory graphic + size, and the 800x600 inventory panel/layouts.
    std::optional<d2d::d2s::ItemTables> item_tables;
    // String keys for item names, indexed the way the save's IDs are (see
    // item_lines): uniques/sets by row without separators, magic affixes by
    // raw row, rare names by raw row, runewords by RunewordN rank.
    struct ItemNames {
        std::vector<std::string> unique, set, prefix, suffix, rare_pre, rare_suf, runeword;
        std::vector<std::string> set_group;   // Sets.txt name by row (record +2), as SetItems rows' `set` count them
    } item_names;
    // What the hover text (item_lines, FUN_0048dd90) reads off the items
    // record by code: wclass (+0xc0), mindam/maxdam (+0xfe/+0xff),
    // 2handmindam/2handmaxdam (+0x102/+0x103), minmisdam/maxmisdam
    // (+0x100/+0x101), nodurability (+0x113), misc.txt spelldesc (+0xb4),
    // spelldescstr (+0xb6), spelldesccalc (+0xa4) and stat1's ID (+0x9e).
    // The level requirements by save ID, indexed like item_names.
    struct ItemDesc {
        std::string wclass, spell_str;
        std::array<int, 6> dam{};                // one-hand, two-hand, throw: min, max
        bool nodurability = false;
        int spell_desc = 0, spell_calc = 0, spell_stat = -1;
    };
    std::unordered_map<std::string, ItemDesc> item_desc;
    std::vector<int> prefix_req, suffix_req, unique_req, set_req, automagic_req;   // automagic_req: AutoMagic levelreq by row (class_affix - 1)
    // MagicPrefix / MagicSuffix / AutoMagic class (+0x67, -1 none) and classlevelreq (+0x68), by row.
    std::vector<std::pair<int, int>> prefix_class_req, suffix_class_req, automagic_class_req;
    // UniqueItems / SetItems dropsound, usesound, dropsfxframe by row (item_sound, flippy_sound).
    struct RowSound { std::string drop, use; int drop_frame = 0; };
    std::vector<RowSound> unique_sounds, set_sounds;
    // ItemStatCost.txt description columns, by stat ID, and what the skill
    // descfuncs need: skill name keys by skill ID, CharStats strings by class.
    struct StatDesc {
        int prio = 0, func = 0, val = 0, operation = 0, op_param = 0, dgrp = 0, dgrp_func = 0, dgrp_val = 0;
        std::string pos, neg, str2, dgrp_pos, dgrp_neg, dgrp_str2;
        int send_bits = 0, send_param = 0;      // Send Bits / Send Param Bits (+8 / +9): a stat list's widths on the wire (0xa8, 0xaa)
    };
    std::vector<StatDesc> stat_desc;
    d2d::rules::Tables rules;                    // item/vendor/price tables (components/rules)
    std::vector<d2d::rules::CubeRecipe> cube_recipes;    // cubemain.txt, compiled (rules::compile_cube_input / _output)
    std::unordered_map<std::string, std::string> thrown;   // a throwing weapon's code: its Missiles.txt row (weapons.txt missiletype)
    std::unordered_map<std::string, std::string> gem_letters;   // gems.txt letter by code (the runes'; gems.txt +0x20)
};

}  // namespace d2d::game
