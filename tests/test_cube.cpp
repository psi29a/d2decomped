// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The Cube's recipes (rules/cube.hpp): compiled, matched, made.
#include <combat.hpp>
#include <cube.hpp>
#include <d2s_items.hpp>
#include <item_gen.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

int main() try {
    using namespace d2d::rules;
    Tables tables;
    for (const char* code : { "msf", "vip", "hst", "gcr", "gfr" }) {
        tables.item_base[code] = { .cost = 1 };
        tables.item_info[code] = { .type = code[0] == 'g' ? "gem" : "ques" };
    }
    tables.types["gem"] = {};
    tables.types["ques"] = {};

    // The staff: two items in, one out; a third item (the count) or a
    // wrong one doesn't take.
    CubeRecipe staff{ .enabled = true, .numinputs = 2 };
    staff.inputs[0] = compile_cube_input(tables, "msf");
    staff.inputs[1] = compile_cube_input(tables, "vip");
    staff.outputs[0] = compile_cube_output(tables, "hst");
    assert(staff.inputs[0].flags == cube_in::kItem && staff.inputs[0].code == "msf" && staff.outputs[0].kind == cube_out::kCode);
    d2d::d2s::Item shaft{ .code = "msf", .ilvl = 20 }, amulet{ .code = "vip", .ilvl = 20 }, ruby{ .code = "gcr", .ilvl = 5 };
    const std::vector<CubeRecipe> recipes{ staff };
    CubeMatch match;
    assert(cube_recipe(tables, recipes, { &shaft, &amulet }, 0, true, 0, match) == 0);
    assert(cube_recipe(tables, recipes, { &shaft, &amulet, &ruby }, 0, true, 0, match) < 0);
    assert(cube_recipe(tables, recipes, { &shaft, &ruby }, 0, true, 0, match) < 0);
    // A ladder row takes in single player (FUN_005665f0: game +0x6a, the type, is not 0): the high rune upgrades.
    std::vector<CubeRecipe> ladder_rows{ staff };
    ladder_rows[0].ladder = true;
    assert(cube_recipe(tables, ladder_rows, { &shaft, &amulet }, 0, true, 0, match) == 0);
    cube_recipe(tables, recipes, { &shaft, &amulet }, 0, true, 0, match);
    Rng game{ 1 };
    const auto made = cube_make(tables, staff, match, { &shaft, &amulet }, 10, true, 0, game, nullptr);
    assert(made.made && made.items.size() == 1 && made.items[0].code == "hst");

    // qty= and a type: three chipped rubies, exactly.
    CubeRecipe gems{ .enabled = true, .numinputs = 3 };
    gems.inputs[0] = compile_cube_input(tables, "\"gcr,qty=3\"");
    gems.outputs[0] = compile_cube_output(tables, "gfr");
    assert(gems.inputs[0].qty == 3);
    const std::vector<CubeRecipe> gem_recipes{ gems };
    assert(cube_recipe(tables, gem_recipes, { &ruby, &ruby, &ruby }, 0, true, 0, match) == 0);
    assert(cube_recipe(tables, gem_recipes, { &ruby, &ruby }, 0, true, 0, match) < 0);
    CubeRecipe typed{ .enabled = true, .numinputs = 1 };
    typed.inputs[0] = compile_cube_input(tables, "gem");
    assert(typed.inputs[0].flags == cube_in::kType);
    assert(cube_match(tables, typed, { &ruby }, 0, true) && !cube_match(tables, typed, { &shaft }, 0, true));
    // An output's words: useitem with sockets, a quality and mods' flags.
    const auto socketed = compile_cube_output(tables, "\"useitem,sock=1\"");
    assert(socketed.kind == cube_out::kUseItem && (socketed.flags & cube_out::kSock) && socketed.qty == 1);
    const auto crafted = compile_cube_output(tables, "\"usetype,crf,pre=5,rep\"");
    assert(crafted.kind == cube_out::kUseType && crafted.quality == 8 && crafted.prefixes.size() == 1 && (crafted.flags & cube_out::kRepair));
    // A new item's creation flags (FUN_00565ab0 -> FUN_00558d90): a plain
    // output is never ethereal and gets no drop sockets; `eth` makes it
    // ethereal with the maker's x1.5 defence; `sock` without a count gives
    // it sockets for sure.
    tables.types["tors"] = { .max_sock = { 3, 3, 3 } };
    tables.item_base["aar"] = { .minac = 30, .maxac = 40, .level = 1, .durability = 50, .gem_sockets = 3, .has_inv = true };
    tables.item_info["aar"] = { .width = 2, .height = 3, .type = "tors", .kind = 1 };
    int ethereals = 0, with_sockets = 0;
    for (std::uint32_t seed = 1; seed <= 400; ++seed) {
        auto roll = [&](int flags) {
            Rng own{ seed * 0x9E3779B1u }, unit{ seed };
            return generate_item(tables, "aar", 30, 2, own, &unit, nullptr, false, 0, 0, false, flags);
        };
        assert(!roll(kNoEthereal | kNoSockets).ethereal && !roll(kNoSockets).socketed);
        assert(roll(kForceEthereal).ethereal && roll(kSockets).socketed);
        ethereals += roll(0).ethereal;
        with_sockets += roll(0).socketed;
    }
    assert(ethereals > 0 && ethereals < 60 && with_sockets > 60 && with_sockets < 200);   // a drop's 5% and 33%
    d2d::d2s::Item plate{ .code = "aar", .ilvl = 30 };
    for (const std::string_view words : { "\"aar,nor\"", "\"aar,nor,eth\"", "\"aar,nor,sock\"" }) {
        CubeRecipe armor{ .enabled = true, .numinputs = 1 };
        armor.inputs[0] = compile_cube_input(tables, "aar");
        armor.outputs[0] = compile_cube_output(tables, std::string(words));
        const std::vector<CubeRecipe> armor_recipes{ armor };
        for (std::uint32_t seed = 1; seed <= 200; ++seed) {
            assert(cube_recipe(tables, armor_recipes, { &plate }, 0, true, 0, match) == 0);
            Rng transmute{ seed * 0x85EBCA6Bu };
            const auto out = cube_make(tables, armor, match, { &plate }, 30, true, 0, transmute, nullptr);
            assert(out.made && out.items.size() == 1);
            const auto& made_armor = out.items[0];
            const bool eth = words.find("eth") != words.npos, sock = words.find("sock") != words.npos;
            assert(made_armor.ethereal == eth && made_armor.socketed == sock);
            if (eth) assert(made_armor.defense >= 45 && made_armor.defense <= 60);
        }
    }
    // Output mods land on the item (FUN_00660240 with the item): `sock`
    // (func 14) opens sockets in its range, capped by the base; ac% lifts
    // an armor's defence to maxac + 1 first. A copied input's range rolls
    // on a fresh own seed off the game seed: the same input and game seed
    // give the same count, different ones spread over the range. An
    // ethereal armor gains its x1.5 defence again per mod.
    tables.properties["sock"] = { { .func = 14, .stat = 194 } };
    tables.properties["ac%"] = { { .func = 2, .stat = 16 } };
    tables.item_base["uap"] = { .minac = 10, .maxac = 20, .durability = 30, .gem_sockets = 4, .has_inv = true };
    tables.item_info["uap"] = { .width = 2, .height = 2, .type = "helm", .kind = 1 };
    tables.types["helm"] = { .max_sock = { 6, 6, 6 } };
    CubeRecipe sockets{ .enabled = true, .numinputs = 1 };
    sockets.inputs[0] = compile_cube_input(tables, "uap");
    sockets.outputs[0] = compile_cube_output(tables, "useitem");
    sockets.outputs[0].mods.push_back({ .mod = { .code = "sock", .min = 1, .max = 6 } });
    const std::vector<CubeRecipe> socket_recipes{ sockets };
    std::vector<int> counts(7, 0);
    for (std::uint32_t uid = 1; uid <= 200; ++uid) {
        d2d::d2s::Item cap{ .code = "uap", .ilvl = 30, .defense = 15, .durability = 30, .max_durability = 30, .uid = uid * 0x9E3779B1u };
        assert(cube_recipe(tables, socket_recipes, { &cap }, 0, true, 0, match) == 0);
        Rng replay = game;
        const auto out = cube_make(tables, sockets, match, { &cap }, 30, true, 0, game, nullptr);
        assert(out.made && out.items.size() == 1);
        const auto& made_cap = out.items[0];
        assert(made_cap.socketed && made_cap.sockets >= 1 && made_cap.sockets <= 4);
        ++counts[std::size_t(made_cap.sockets)];
        const auto again = cube_make(tables, sockets, match, { &cap }, 30, true, 0, replay, nullptr);
        assert(again.items[0].sockets == made_cap.sockets && replay.low == game.low);
    }
    for (int count = 1; count <= 4; ++count) assert(counts[std::size_t(count)] > 10);
    {   // "uns" takes a runeword's flag, name and stats with its runes (FUN_00558c50).
        CubeRecipe emptied{ .enabled = true, .numinputs = 1 };
        emptied.inputs[0] = compile_cube_input(tables, "uap");
        emptied.outputs[0] = compile_cube_output(tables, "\"useitem,uns\"");
        const std::vector<CubeRecipe> unsocketing{ emptied };
        d2d::d2s::Item word{ .code = "uap", .ilvl = 30, .defense = 15, .durability = 30, .max_durability = 30, .uid = 5 };
        word.socketed = true; word.sockets = 1;
        word.socketed_items.push_back({ .code = "r01" });
        word.props = { { .stat = 16, .value = 1 }, { .stat = 0, .value = 9 } };
        word.runeword = true; word.runeword_id = 27; word.main_props = 1;
        const auto matched = cube_recipe(tables, unsocketing, { &word }, 0, true, 0, match);
        assert(matched == 0);
        const auto out = cube_make(tables, emptied, match, { &word }, 30, true, 0, game, nullptr);
        assert(out.made && out.items.size() == 1);
        const auto& plain = out.items[0];
        assert(!plain.runeword && plain.runeword_id == -1 && plain.props.size() == 1 && plain.props[0].stat == 16 && plain.socketed_items.empty());
        assert(word.runeword && word.props.size() == 2);
    }
    d2d::d2s::Item ghost{ .code = "uap", .ilvl = 30, .defense = 20, .durability = 16, .max_durability = 16, .uid = 5 };
    ghost.ethereal = true;
    assert(cube_recipe(tables, socket_recipes, { &ghost }, 0, true, 0, match) == 0);
    assert(cube_make(tables, sockets, match, { &ghost }, 30, true, 0, game, nullptr).items[0].defense == 30);
    // An ethereal weapon's x1.5 again per mod goes on its base damage (ItemTypes 0x2d in FUN_0065e4d0), which
    // d2d makes as it's read: Item::ethereal_mods counts them, weapon_base_damage takes each on the last.
    tables.item_base["axe"] = { .mindam = 10, .maxdam = 20, .durability = 24, .gem_sockets = 4, .has_inv = true };
    tables.item_info["axe"] = { .width = 2, .height = 3, .type = "axe", .kind = 2 };
    tables.types["axe"] = { .max_sock = { 6, 6, 6 } };
    CubeRecipe two_mods{ .enabled = true, .numinputs = 1 };
    two_mods.inputs[0] = compile_cube_input(tables, "axe");
    two_mods.outputs[0] = compile_cube_output(tables, "useitem");
    two_mods.outputs[0].mods.push_back({ .mod = { .code = "sock", .min = 1, .max = 2 } });
    two_mods.outputs[0].mods.push_back({ .mod = { .code = "sock", .min = 1, .max = 2 } });
    const std::vector<CubeRecipe> two_mod_recipes{ two_mods };
    d2d::d2s::Item ghost_axe{ .code = "axe", .ilvl = 30, .durability = 12, .max_durability = 12, .uid = 9 };
    ghost_axe.ethereal = true;
    assert(cube_recipe(tables, two_mod_recipes, { &ghost_axe }, 0, true, 0, match) == 0);
    const auto modded_axe = cube_make(tables, two_mods, match, { &ghost_axe }, 30, true, 0, game, nullptr).items[0];
    assert(modded_axe.ethereal_mods == 2 && modded_axe.defense == ghost_axe.defense);   // not on a defence
    assert((d2d::rules::weapon_base_damage(10, 20, false, true, false, false, false, modded_axe.ethereal_mods) == std::pair{ 33, 67 }));   // 15-30, 22-45, 33-67
    assert((d2d::rules::weapon_base_damage(10, 20, false, false, false, false, false, 2) == std::pair{ 10, 20 }));   // not ethereal: none
    // A copied input is a save and reload (FUN_0055a2a0): its stats made anew, the input's x1.5s gone.
    CubeRecipe plain_copy{ .enabled = true, .numinputs = 1 };
    plain_copy.inputs[0] = compile_cube_input(tables, "axe");
    plain_copy.outputs[0] = compile_cube_output(tables, "useitem");
    const std::vector<CubeRecipe> plain_copy_recipes{ plain_copy };
    assert(cube_recipe(tables, plain_copy_recipes, { &modded_axe }, 0, true, 0, match) == 0);
    assert(cube_make(tables, plain_copy, match, { &modded_axe }, 30, true, 0, game, nullptr).items[0].ethereal_mods == 0);
    CubeRecipe safety{ .enabled = true, .numinputs = 1 };
    safety.inputs[0] = compile_cube_input(tables, "uap");
    safety.outputs[0] = compile_cube_output(tables, "useitem");
    safety.outputs[0].mods.push_back({ .mod = { .code = "ac%", .min = 10, .max = 10 } });
    const std::vector<CubeRecipe> safety_recipes{ safety };
    d2d::d2s::Item helm{ .code = "uap", .ilvl = 30, .defense = 12, .durability = 30, .max_durability = 30, .uid = 7 };
    assert(cube_recipe(tables, safety_recipes, { &helm }, 0, true, 0, match) == 0);
    const auto lifted = cube_make(tables, safety, match, { &helm }, 30, true, 0, game, nullptr);
    assert(lifted.items[0].defense == 21);
    // A base upgrade (useitem,mod,exc): the copy's unit seed restarts from
    // the fingerprint; durability then defence redrawn from the new base,
    // the ethereal flag kept without its x1.5 defence or halved durability;
    // the same input redraws the same.
    tables.item_base["xap"] = { .minac = 45, .maxac = 53, .durability = 50 };
    tables.item_info["xap"] = { .width = 2, .height = 2, .type = "helm", .kind = 1 };
    tables.item_base["uap"].ubercode = "xap";
    CubeRecipe upgrade{ .enabled = true, .numinputs = 1 };
    upgrade.inputs[0] = compile_cube_input(tables, "uap");
    upgrade.outputs[0] = compile_cube_output(tables, "\"useitem,mod,exc\"");
    const std::vector<CubeRecipe> upgrade_recipes{ upgrade };
    for (std::uint32_t uid = 1; uid <= 50; ++uid) {
        d2d::d2s::Item old{ .code = "uap", .ilvl = 30, .defense = 22, .durability = 9, .max_durability = 16, .uid = uid * 0x9E3779B1u };
        old.ethereal = true;
        assert(cube_recipe(tables, upgrade_recipes, { &old }, 0, true, 0, match) == 0);
        const auto upgraded = cube_make(tables, upgrade, match, { &old }, 30, true, 0, game, nullptr);
        assert(upgraded.made && upgraded.items[0].code == "xap" && upgraded.items[0].ethereal);
        const auto& result = upgraded.items[0];
        assert(result.defense >= 45 && result.defense <= 53 && result.max_durability == 50 && result.durability >= 25 && result.durability <= 49);
        const auto twice = cube_make(tables, upgrade, match, { &old }, 30, true, 0, game, nullptr);
        assert(twice.items[0].defense == result.defense && twice.items[0].durability == result.durability);
    }
    // Crafted (FUN_005c21d0), on a ring and a body armor: two rare names,
    // rand(5) affixes raised to 1 / 2 / 3 / 4 above ilvl 30 / 50 / 70, no
    // repeated group on a side; with no name pair that fits, a normal item.
    tables.types["ring"] = {};
    tables.item_base["rin"] = { .level = 1 };
    tables.item_info["rin"] = { .type = "ring" };
    tables.rare_prefix_names.assign(4, { .itypes = { "ring", "tors" } });
    tables.rare_suffix_names.assign(4, { .itypes = { "ring", "tors" } });
    for (auto* list : { &tables.prefixes, &tables.suffixes }) {
        list->assign(1, Affix{});
        for (int row = 1; row <= 8; ++row)
            list->push_back({ .level = row == 8 ? 90 : 1, .group = row, .frequency = 10, .spawnable = true, .rare = true,
                              .itypes = { row == 7 ? "tors" : "ring", "tors" } });
    }
    for (const char* code : { "rin", "aar" }) {
        for (const auto& [ilvl, floor] : { std::pair{ 20, 1 }, { 40, 2 }, { 60, 3 }, { 80, 4 } }) {
            std::array<int, 5> crafted_counts{};
            for (std::uint32_t seed = 1; seed <= 400; ++seed) {
                Rng own{ seed * 0x9E3779B1u }, unit{ seed };
                const auto item = generate_item(tables, code, ilvl, 8, own, &unit);
                assert(item.quality == 8 && item.rare1 && item.rare2);
                const int count = int(std::ranges::count_if(item.affixes, [](int row) { return row > 0; }));
                assert(count >= floor && count <= 4);
                for (std::size_t lhs = 0; lhs < item.affixes.size(); ++lhs)
                    for (std::size_t rhs = lhs + 2; rhs < item.affixes.size(); rhs += 2)
                        assert(!item.affixes[lhs] || item.affixes[lhs] != item.affixes[rhs]);
                ++crafted_counts[std::size_t(count)];
            }
            for (int count = floor; count <= 4; ++count) assert(crafted_counts[std::size_t(count)] > 0);
        }
    }
    tables.item_info["amu"] = { .type = "amul" };
    tables.item_base["amu"] = { .level = 1 };
    tables.types["amul"] = {};
    Rng own_amulet{ 3 }, unit_amulet{ 4 };
    const auto nameless = generate_item(tables, "amu", 40, 8, own_amulet, &unit_amulet);
    assert(nameless.quality == 2 && !nameless.rare1 && !nameless.rare2);
    // A forced row (pre= / suf=, FUN_005c1560): taken past its level window
    // (row 8 is level 90 on an item level 30 ring); one the base can't take
    // (row 7, armor only) leaves an ordinary pick.
    ForcedAffixes forced;
    forced.prefixes[0] = 8;
    forced.suffixes[0] = 7;
    for (std::uint32_t seed = 1; seed <= 200; ++seed) {
        Rng own{ seed * 0x9E3779B1u }, unit{ seed };
        const auto ring = generate_item(tables, "rin", 30, 4, own, &unit, nullptr, false, 0, 0, false, 0, &forced);
        assert(ring.prefix == 8 && ring.suffix != 7);
        Rng own2{ seed * 0x9E3779B1u }, unit2{ seed };
        const auto armor = generate_item(tables, "aar", 30, 4, own2, &unit2, nullptr, false, 0, 0, false, 0, &forced);
        assert(armor.prefix == 8 && armor.suffix == 7);
    }
    std::puts("test_cube: ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cube: %s\n", error.what());
    return 1;
}
