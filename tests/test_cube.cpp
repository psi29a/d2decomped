// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// The Cube's recipes (rules/cube.hpp): compiled, matched, made.
#include <cube.hpp>
#include <d2s_items.hpp>
#include <item_gen.hpp>
#include <rules.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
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
    std::puts("test_cube: ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cube: %s\n", error.what());
    return 1;
}
