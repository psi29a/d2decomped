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
    d2d::d2s::Item ghost{ .code = "uap", .ilvl = 30, .defense = 20, .durability = 16, .max_durability = 16, .uid = 5 };
    ghost.ethereal = true;
    assert(cube_recipe(tables, socket_recipes, { &ghost }, 0, true, 0, match) == 0);
    assert(cube_make(tables, sockets, match, { &ghost }, 30, true, 0, game, nullptr).items[0].defense == 30);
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
    std::puts("test_cube: ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_cube: %s\n", error.what());
    return 1;
}
