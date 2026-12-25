// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// The game runs on its own: components/game needs nothing from the client
// (apps/d2d: SDL, sound, sprites, fonts), so a standalone server links
// just this library. With the game's MPQs (D2_MPQ_DIR, as test_outdoor)
// it loads GameData and plays a new character: the world, the fight, co-op.
// test_game_rules has the checks that need no data, test_game_tables the tables'.

#include <ai.hpp>
#include <ai/units.hpp>
#include <case_input.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <colour_text.hpp>
#include <combat.hpp>
#include <cues.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <d2s_write.hpp>
#include <drops.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <hire.hpp>
#include <inventory.hpp>
#include <item_gen.hpp>
#include <item_price.hpp>
#include <item_text.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <monster_ids.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <npc.hpp>
#include <npc_talkers.hpp>
#include <object_ids.hpp>
#include <protocol.hpp>
#include <quests.hpp>
#include <replication.hpp>
#include <rules.hpp>
#include <sequences.hpp>
#include <shake.hpp>
#include <skill_text.hpp>
#include <skills.hpp>
#include <sound_ids.hpp>
#include <spawning.hpp>
#include <uniques.hpp>
#include <vendor.hpp>
#include <wear.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <format>
#include <fstream>
#include <map>
#include <optional>
#include <span>
#include <sstream>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <variant>
#include <vector>

using namespace d2d::game;

int main(int argc, char** argv) try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s (the checks above ran)\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");

    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->town.id == 1 && !data->town.walk.empty());
    // `--life-apply SEED N`: a lightning missile's rolls (256ths) and heals on a
    // monster's life, the cases of tools/emu/life_apply.py (game.exe's own
    // FUN_0057c6c0 / FUN_0057c1e0 / FUN_0057a980), one line each, to diff.
    if (argc > 3 && std::string_view(argv[1]) == "--life-apply") {
        std::uint32_t state = d2d::test::arg_in<std::uint32_t>(argv[2]);
        const int cases = d2d::test::arg_in(argv[3], 0, d2d::test::kMaxCases);
        if (state == 0) state = 1;
        const auto next = [&state] { state ^= state << 13; state ^= state >> 17; state ^= state << 5; return state; };
        d2d::rules::Rng rng{ 3 };
        const auto fallen = data->monsters.by_id.find("fallen1");
        assert(fallen != data->monsters.by_id.end());
        const Monster made = make_monster(*data, fallen->second, 10, 10, rng, 0);
        const auto run = [&](const std::string& tag, int max_hp, int res, int pierce, const std::vector<std::pair<char, int>>& events) {
            Monster monster = made;
            monster.stats.hit_points = monster.hit_points = max_hp;
            monster.life_frac = 0;
            d2d::rules::Target target;
            target.res[3] = res;
            std::printf("%s %d %d %d:", tag.c_str(), max_hp, res, pierce);
            for (const auto& [kind, value] : events) {
                if (kind == 'h') {
                    const auto blow = d2d::rules::missile_blow({ .etype = 1, .elo = value, .ehi = value, .elen = 25 }, target, { 0, pierce, 0, 0 }, rng);
                    hurt(*data, monster, blow.damage, 0, blow.frac);
                } else heal(monster, value);
                const int life = monster.alive() ? monster.hit_points * 256 - monster.life_frac : 0;
                std::printf(" %c%d=%d", kind, value, life);
                if (life == 0) break;
            }
            std::printf("\n");
        };
        for (const int res : { -100, -99, -50, -1, 0, 1, 33, 50, 67, 99, 100, 101, 150 }) {
            for (const int life : { 1, 2, 3, 4 })
                for (int roll = 1; roll <= 1100; ++roll) run("B", life, res, 0, { { 'h', roll } });
            for (const int roll : { 0x100000 - 1, 0x100000, 0x100000 + 1, 0x100000 + 99, 0x100000 + 100, 0x100000 + 101, 0x200000, 0x7fff00, 0, -1, -256, 0x7fffffff })
                run("M", 0x7fffff >> 8, res, 0, { { 'h', roll } });
        }
        for (int i = 0; i < cases; ++i) {
            const int max_hp = 1 + int(next() % 300);
            const std::uint32_t bucket = next() % 100;
            int res;
            if (bucket < 10) res = 100 + int(next() % 51);
            else if (bucket < 20) res = -int(next() % 101);
            else res = int(next() % 100);
            const int pierce = res >= 100 || next() % 4 ? 0 : int(next() % 61);
            std::vector<std::pair<char, int>> events;
            const std::uint32_t count = 1 + next() % 12;
            for (std::uint32_t step = 0; step < count; ++step) {
                if (next() % 5 == 0) { events.emplace_back('+', int(next() % 40)); continue; }
                const std::uint32_t kind = next() % 8;
                int roll;
                if (kind == 0) roll = 1 + int(next() % 0x400);
                else if (kind == 1) {
                    const int edges[12] = { 255, 256, 257, 511, 512, 513, (max_hp << 8) - 1, max_hp << 8, (max_hp << 8) + 1, (max_hp << 8) - 255, (max_hp << 8) - 256, (max_hp << 8) - 257 };
                    roll = edges[next() % 12];
                } else if (kind == 2) roll = 1 + int(next() % 0x300000);
                else roll = 1 + int(next() % 0x2000);
                events.emplace_back('h', std::max(roll, 1));
            }
            run("R" + std::to_string(i), max_hp, res, pierce, events);
        }
        return 0;
    }
    // `--skill-damage CASES`: a skill's element damage and length at a level
    // for a unit's skill levels and masteries, as tools/emu/skill_damage.py
    // prints game.exe's (FUN_00644d50 / FUN_00644e40 / FUN_00644f20, flag 1).
    if (argc > 2 && std::string_view(argv[1]) == "--skill-damage") {
        std::ifstream cases(argv[2]);
        std::string line;
        while (std::getline(cases, line)) {
            std::istringstream fields(line);
            int id = 0, skill_id = 0, lvl = 0, clvl = 0, count = 0;
            std::array<int, 4> masteries{};
            fields >> id >> skill_id >> lvl >> clvl >> masteries[0] >> masteries[1] >> masteries[2] >> masteries[3] >> count;
            std::map<int, int> levels;
            for (int k = 0; k < count; ++k) { int other = 0, level = 0; fields >> other >> level; levels[other] = level; }
            levels[skill_id] = lvl;
            d2d::rules::CalcEnv env;
            env.clvl = clvl;
            env.base_level = env.level = [&](int other) { const auto found = levels.find(other); return found == levels.end() ? 0 : found->second; };
            env.stat = [&](int stat) { return stat >= d2d::d2s::kPassiveFireMastery && stat < d2d::d2s::kPassiveFireMastery + 4 ? masteries[std::size_t(stat - d2d::d2s::kPassiveFireMastery)] : 0; };
            const auto* skill = data->skills.get(skill_id);
            if (!skill) continue;
            std::printf("%d %d %d %d\n", id, d2d::rules::elem_damage(data->skills, *skill, env, lvl, false, 0, true),
                        d2d::rules::elem_damage(data->skills, *skill, env, lvl, true, 0, true), d2d::rules::elem_length(data->skills, *skill, env, lvl));
        }
        return 0;
    }
    // `--price CASES`: rules::item_price (buy, sell) and rules::repair_cost of
    // each case's item, as tools/emu/price_oracle.py prints game.exe's
    // (FUN_0062efb0 modes 0, 1, 3). A case is `id code quality p0 s0 p1 s1
    // p2 s2 uid identified ethereal dur maxdur qty ac npc diff mods` (mods
    // `stat:param:value,...` or `-`); the line is
    // `id buy sell repair`. `--price-tables` prints the affix cost rows.
    if (argc > 1 && std::string_view(argv[1]) == "--price-tables") {
        for (const auto* costs : { &data->rules.prefix_cost, &data->rules.suffix_cost, &data->rules.unique_cost, &data->rules.set_cost }) {
            for (const auto& [mul, add] : *costs) std::printf("%d,%d ", mul, add);
            std::printf("\n");
        }
        return 0;
    }
    if (argc > 2 && std::string_view(argv[1]) == "--price") {
        std::ifstream cases(argv[2]);
        std::string line;
        while (std::getline(cases, line)) {
            std::istringstream fields(line);
            std::string case_id, npc;
            d2d::d2s::Item item;
            int ident = 0, eth = 0, uid = -1, diff = 0, defense = 0;
            fields >> case_id >> item.code >> item.quality;
            for (auto& affix : item.affixes) fields >> affix;
            fields >> uid >> ident >> eth >> item.durability >> item.max_durability >> item.quantity >> defense >> npc >> diff;
            if (!fields) continue;
            if (std::string mods; fields >> mods && mods != "-")
                for (std::istringstream list(mods); std::getline(list, mods, ',');) {
                    d2d::d2s::ItemProp prop;
                    if (std::sscanf(mods.c_str(), "%d:%d:%d", &prop.stat, &prop.param, &prop.value) == 3) item.props.push_back(prop);
                }
            item.prefix = item.affixes[0]; item.suffix = item.affixes[1];
            if (item.quality == 5) item.set_id = uid;
            if (item.quality == 7) item.unique_id = uid;
            item.identified = ident != 0; item.ethereal = eth != 0; item.defense = defense;
            d2d::d2s::Header header;
            header.difficulty[std::size_t(diff)] |= 0x80;
            std::printf("%s %d %d %d\n", case_id.c_str(), d2d::rules::item_price(data->rules, item, npc, false, header),
                        d2d::rules::item_price(data->rules, item, npc, true, header), d2d::rules::repair_cost(data->rules, item, npc, header));
        }
        return 0;
    }
    // `--belt-pickup CASES`: where rules::pick_up puts each case's item in the
    // belt, as tools/emu/belt_pickup.py prints game.exe's (FUN_0063c600):
    // `id box`, -1 when it doesn't go to the belt.
    if (argc > 2 && std::string_view(argv[1]) == "--belt-pickup") {
        std::FILE* cases = std::fopen(argv[2], "r");
        if (!cases) return 1;
        std::array<char, 32> word{};
        const auto next = [&] { return std::fscanf(cases, "%31s", word.data()) == 1 ? std::string(word.data()) : std::string{}; };
        for (std::string id = next(); !id.empty(); id = next()) {
            const std::string belt = next();
            std::vector<d2d::d2s::Item> items;
            for (int box = 0; box < 16; ++box)
                if (const std::string code = next(); code != "-") {
                    d2d::d2s::Item carried;
                    carried.code = code; carried.location = d2d::d2s::item_location::kBelt; carried.column = box;
                    items.push_back(std::move(carried));
                }
            d2d::d2s::Item picked;
            picked.code = next(); picked.quantity = 1;
            int index = 2;
            if (const auto found = data->rules.item_info.find(belt); found != data->rules.item_info.end() && found->second.belt >= 0 && found->second.belt < 7) index = found->second.belt;
            const std::size_t before = items.size();
            d2d::rules::pick_up(data->rules, items, picked, 10, 4, data->belts[std::size_t(index)].boxes);
            const bool belted = items.size() > before && items.back().location == d2d::d2s::item_location::kBelt;
            std::printf("%s %d\n", id.c_str(), belted ? items.back().column : -1);
        }
        std::fclose(cases);
        return 0;
    }
    // `--auto-belt CASES`: a shift-click to the belt (C->S 0x63), the box
    // rules::auto_belt picks or -1, as tools/emu/auto_belt.py prints
    // game.exe's (FUN_0054d520's FUN_0062bad0 / FUN_00628250 / FUN_0063c600).
    if (argc > 2 && std::string_view(argv[1]) == "--auto-belt") {
        namespace loc = d2d::d2s::item_location;
        std::ifstream cases(argv[2]);
        std::string line;
        while (std::getline(cases, line)) {
            std::istringstream fields(line);
            std::string id, belt, item;
            int page = 0;
            std::array<std::string, 16> boxes;
            fields >> id >> page >> belt;
            for (auto& box : boxes) fields >> box;
            fields >> item;
            if (!fields) continue;
            std::vector<d2d::d2s::Item> items;
            auto add = [&](const std::string& code, int location, int panel, int column, int slot) {
                d2d::d2s::Item carried;
                carried.code = code; carried.location = location; carried.panel = panel; carried.column = column; carried.slot = slot;
                carried.id = int(items.size()) + 1;
                items.push_back(std::move(carried));
            };
            if (belt != "-") add(belt, loc::kEquipped, 0, 0, d2d::d2s::body_location::kBelt);
            for (int box = 0; box < 16; ++box) if (boxes[std::size_t(box)] != "-") add(boxes[std::size_t(box)], loc::kBelt, 0, box, 0);
            add(item, loc::kStored, page == 0 ? d2d::d2s::item_panel::kInventory : page == 3 ? d2d::d2s::item_panel::kCube : d2d::d2s::item_panel::kStash, 0, 0);
            const int clicked = items.back().id;
            const int belt_boxes = data->belts[std::size_t(belt_index(*data, items))].boxes;
            const bool moved = d2d::rules::auto_belt(data->rules, items, clicked, belt_boxes);
            const auto found = std::ranges::find(items, clicked, &d2d::d2s::Item::id);
            std::printf("%s %d\n", id.c_str(), moved ? found->column : -1);
        }
        return 0;
    }
    // `--skill-tips N [difficulty]`: every SkillDesc line at levels 1..N with
    // no unit, as tools/emu/skill_tips.py prints game.exe's (FUN_004edea0).
    if (argc > 2 && std::string_view(argv[1]) == "--skill-tips") {
        data->difficulty = argc > 3 ? d2d::test::arg_in(argv[3], 0, 2) : 0;
        const int top_level = d2d::test::arg_in(argv[2], 1, 255);   // a skill level
        d2d::rules::CalcEnv env;
        env.clvl = 0;
        const auto line_env = skill_text::with_missiles(*data, env);
        for (const auto& skill : data->skills.rows) {
            if (skill.id < 0 || skill.desc.empty()) continue;
            for (std::size_t line = 0; line < skill.desc_lines.size(); ++line)
                for (int level = 1; level <= top_level; ++level) {
                    skill_text::Builder out{ *data, {}, {} };
                    const bool wrote = skill_text::desc_line(out, data->skills, skill, line_env, level, skill.desc_lines[line], 0);
                    std::ranges::replace(out.text, '\n', '|');
                    if (wrote || !out.text.empty()) std::printf("%d %zu %d: %d %s\n", skill.id, line, level, wrote ? 1 : 0, out.text.c_str());
                }
        }
        return 0;
    }
    // `--load-stats CASES`: the life, mana and stamina a character enters a game
    // with (World::enter), as tools/emu/fl_load.py prints game.exe's loader
    // FUN_0056b180's. A case is `id life maxlife mana maxmana stamina
    // maxstamina` (256ths); per case `id life mana stamina maxlife maxmana
    // maxstamina`.
    if (argc > 2 && std::string_view(argv[1]) == "--load-stats") {
        std::ifstream cases(argv[2]);
        d2d::rules::Rng made_rng(7);
        auto made = new_character(*data, 4, "Headless", false, true, made_rng);
        std::string id;
        std::array<std::int64_t, 6> given{};
        while (cases >> id >> given[0] >> given[1] >> given[2] >> given[3] >> given[4] >> given[5]) {
            using namespace d2d::d2s;
            Character saved;
            saved.character_class = 4;
            saved.name = "Headless";
            saved.header = made.header;
            saved.stats = made.stats;
            saved.items = made.items;
            saved.panel = panel_stats(*data, saved.header, saved.items, saved.stats);
            const std::array<StatId, 6> ids{ kLife, kMaxLife, kMana, kMaxMana, kStamina, kMaxStamina };
            for (std::size_t i = 0; i < ids.size(); ++i) saved.stats.values[ids[i]] = given[i];
            World world(&*data, -1, -1);
            world.enter(saved);
            const auto& got = world.actor->character.stats.values;
            std::printf("%s %lld %lld %lld %lld %lld %lld\n", id.c_str(), static_cast<long long>(got[kLife]), static_cast<long long>(got[kMana]),
                        static_cast<long long>(got[kStamina]), static_cast<long long>(got[kMaxLife]), static_cast<long long>(got[kMaxMana]),
                        static_cast<long long>(got[kMaxStamina]));
        }
        return 0;
    }
    // `--waypoint-refuse CASES`: the camp's waypoint used to the Cold Plains
    // (cmd::Waypoint, C->S 0x49), the cases of tools/emu/wp_refuse.py
    // (game.exe's FUN_0054d750 -> FUN_0054c5d0). Each level change is an
    // arrival in the camp at its time (at least one per case, so no case
    // starts from the previous case's level); the hostile declarations are not
    // run (d2d has none). Per case `id refused` (1: no travel).
    if (argc > 2 && std::string_view(argv[1]) == "--waypoint-refuse") {
        d2d::rules::Rng made_rng(7);
        auto made = new_character(*data, 4, "Headless", false, true, made_rng);
        Character traveller;
        traveller.character_class = 4;
        traveller.name = "Headless";
        traveller.header = made.header;
        traveller.stats = made.stats;
        traveller.items = made.items;
        traveller.panel = panel_stats(*data, traveller.header, traveller.items, traveller.stats);
        World world(&*data, -1, -1);
        world.enter(traveller);
        const Level* camp = &data->town;
        const auto stone = std::ranges::find(camp->npcs, d2d::rules::operate_fn::kWaypoint, &Npc::operate_fn);
        const Level* plains = data->level(d2d::rules::level_ids::kColdPlains);
        assert(stone != camp->npcs.end() && plains && plains->ds1.width() > 0);
        int index = -1;
        for (const auto& act_levels : data->waypoint_levels)
            for (const auto& row : act_levels) if (row.level == d2d::rules::level_ids::kColdPlains) index = row.waypoint;
        assert(index >= 0);
        const int npc = int(stone - camp->npcs.begin());
        std::ifstream cases(argv[2]);
        std::string line;
        while (std::getline(cases, line)) {
            std::istringstream fields(line);
            long long case_id = 0, when = 0, count = 0;
            int active = 0;
            if (!(fields >> case_id >> when >> active >> count)) continue;
            if (count < 1) {
                std::fprintf(stderr, "case %lld: no level change before the waypoint\n", case_id);
                return 1;
            }
            for (long long arrival_index = 0; arrival_index < count; ++arrival_index) {
                long long arrived = 0;
                fields >> arrived;
                world.now = std::uint32_t(arrived);
                world.arrive(camp, camp->start.first, camp->start.second, "a level change");
            }
            auto& bits = world.actor->character.header.waypoints[std::size_t(world.actor->character.header.active_difficulty())][std::size_t(index >> 3)];
            bits = std::uint8_t(active ? bits | (1 << (index & 7)) : bits & ~(1 << (index & 7)));
            world.now = std::uint32_t(when);
            world.apply(cmd::Waypoint{ npc, d2d::rules::level_ids::kColdPlains }, std::uint32_t(when));
            std::printf("%lld %d\n", case_id, world.level == plains ? 0 : 1);
        }
        return 0;
    }
    d2d::rules::Rng rng(7);
    constexpr int kBarbarian = 4;
    auto made = new_character(*data, kBarbarian, "Headless", false, true, rng);
    {
        // npc.txt's mults are the vendor's side: Akara sells at "sell mult"
        // (1024) and buys at "buy mult" (512); reduced prices come off a buy.
        d2d::d2s::Item potion;
        potion.code = "mp1";
        assert(d2d::rules::item_price(data->rules, potion, "akara", false, made.header) == 60);
        assert(d2d::rules::item_price(data->rules, potion, "akara", true, made.header) == 30);
        assert(d2d::rules::item_price(data->rules, potion, "akara", false, made.header, 14) == 52);
    }
    Character character;
    character.character_class = kBarbarian;
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);

    // `--tome-use CASES`: a Town Portal read from the pack (cmd::UseItem, C->S
    // 0x20) in the Blood Moor, the cases of tools/emu/tome_use.py (game.exe's
    // FUN_0054d750 chain). Per case `id opened spent kept`: the tick after the
    // use the player's new pair stood (0: the use's own, -1: none in 25 ticks),
    // the charge or the scroll spent, the old pair still there. No free spot:
    // a copy of the Blood Moor with every subtile a wall. A dead player is not
    // ticked (its death would run).
    if (argc > 2 && std::string_view(argv[1]) == "--tome-use") {
        const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
        assert(moor && !moor->walk.empty());
        Level walled = *moor;
        World world(&*data, -1, -1);
        world.enter(character);
        const World::Player start = *world.actor;
        const auto [here_x, here_y] = moor->nearest_free(float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2);
        const World::Portal old_field{ moor, here_x + 3, here_y, 1 }, old_town{ &data->town, 10, 10, 1 };
        std::ifstream cases(argv[2]);
        std::string line;
        std::uint32_t now = 1000 * kTickMs;
        for (const Level* warm : { moor, static_cast<const Level*>(&walled) }) {   // a level's first tick fills in its rooms' walk flags
            world.level = warm;
            std::tie(world.actor->player.x, world.actor->player.y) = std::pair{ here_x, here_y };
            world.tick({}, now, now - kTickMs);
            now += kTickMs;
        }
        while (std::getline(cases, line)) {
            std::istringstream fields(line);
            std::string code;
            int case_id = 0, charges = 0, town = 0, held = 0, mode = 0, spot = 0;
            if (!(fields >> case_id >> code >> charges >> town >> held >> mode >> spot)) continue;
            *world.actor = start;
            auto& player = *world.actor;
            std::ranges::fill(walled.walk, std::uint16_t(1));
            world.level = town ? &data->town : spot ? moor : &walled;
            std::tie(player.player.x, player.player.y) = std::pair{ here_x, here_y };
            d2d::d2s::Item read{ .code = code, .location = d2d::d2s::item_location::kStored, .panel = d2d::d2s::item_panel::kInventory, .quantity = charges };
            read.id = 9000;
            player.character.items.push_back(read);
            if (held) player.held = d2d::d2s::Item{ .code = "hp1" };
            player.pmode = mode == kModeNU || mode == kModeWL || mode == kModeRN || mode == kModeTN || mode == kModeTW ? -1 : mode;   // d2d's walking modes are pmode -1
            player.player.mode_ms = now;
            world.portal[player.portal_pair] = old_field;
            world.portal[player.portal_pair + 1] = old_town;
            const auto opened = [&] { return world.portal[player.portal_pair].level && world.portal[player.portal_pair].born > 1; };
            world.apply(cmd::UseItem{ 9000 }, now);
            int opened_at = opened() ? 0 : -1;
            for (int tick = 1; tick <= 25 && opened_at < 0 && !world.fight.dead(); ++tick) {
                world.tick({}, now + std::uint32_t(tick) * kTickMs, now + std::uint32_t(tick - 1) * kTickMs);
                if (opened()) opened_at = tick;
            }
            const auto left = std::ranges::find(player.character.items, 9000, &d2d::d2s::Item::id);
            const bool spent = code == "tbk" ? left != player.character.items.end() && left->quantity == charges - 1 : left == player.character.items.end();
            const bool kept = world.portal[player.portal_pair].level == old_field.level && world.portal[player.portal_pair].born == 1;
            std::printf("%d %d %d %d\n", case_id, opened_at, int(spent), int(kept));
            now += 100 * kTickMs;
        }
        return 0;
    }


    {
        // A fallen shaman's rally goes to its leader's group only. One made
        // outside a group (leader -1) sends nothing, and doesn't reach others
        // with none (FUN_0058f730).
        const auto shaman_row = data->monsters.by_id.find("fallenshaman1"), fallen_row = data->monsters.by_id.find("fallen1");
        assert(shaman_row != data->monsters.by_id.end() && fallen_row != data->monsters.by_id.end());
        auto rallied = [&](int leader) {
            d2d::rules::Rng pack_rng{ 1 };
            Level here{};
            here.id = d2d::rules::level_ids::kBloodMoor;
            std::vector<Monster> pack{ make_monster(*data, int(shaman_row->second), 10.f, 10.f, pack_rng, 0),
                                       make_monster(*data, int(fallen_row->second), 10.f, 14.f, pack_rng, 0) };
            for (auto& monster : pack) monster.leader = leader;
            std::array<Foe, 1> foes{};
            foes[0].x = 16.f; foes[0].y = 10.f;
            const Crowd crowd;
            std::vector<Missile> missiles;
            for (std::uint32_t frame = 1; frame <= 2000 && pack[1].ai_command == 0; ++frame)
                monster_update(*data, here, pack[0], foes, pack_rng, frame * 40, 0.04f, crowd, missiles, pack);
            return pack[1].ai_command == 1;
        };
        assert(rallied(0));
        assert(!rallied(-1));
    }
    {
        // Diablo's cold touch (DiabCold, FUN_005cce80) lands one sure hit: the foe keeps
        // Diablo's hit class for its get-hit's impact sound and a later block's.
        const auto diablo_row = data->monsters.by_id.find("diablo");
        const auto cold = data->skills.by_name.find("DiabCold");
        assert(diablo_row != data->monsters.by_id.end() && cold != data->skills.by_name.end());
        d2d::rules::Rng cold_rng{ 3 };
        Level here{};
        here.id = d2d::rules::level_ids::kBloodMoor;
        std::vector<Monster> pack{ make_monster(*data, int(diablo_row->second), 10.f, 10.f, cold_rng, 0) };
        auto& diablo = pack[0];
        diablo.skill = cold->second;
        set_mode(*data, diablo, "SC", 0);
        std::array<Foe, 1> foes{};
        foes[0].x = 11.f; foes[0].y = 10.f;
        const Crowd crowd;
        std::vector<Missile> missiles;
        for (std::uint32_t frame = 1; frame <= 100 && foes[0].hits == 0; ++frame)
            monster_update(*data, here, diablo, foes, cold_rng, frame * 40, 0.04f, crowd, missiles, pack);
        const int diablo_class = data->monsters.types[diablo_row->second].hit_class;
        assert(diablo_class != 0 && foes[0].hits == 1 && foes[0].hit_class == diablo_class);
    }
    {
        // A foe's thorns on a melee striker: the record's 0x4021 (FUN_005bf670) raises
        // event 4 in FUN_0057cee0 with no get-hit, so the striker's struck_event is set.
        const auto zombie_row = data->monsters.by_id.find("zombie1");
        assert(zombie_row != data->monsters.by_id.end());
        d2d::rules::Rng thorns_rng{ 3 };
        Level here{};
        here.id = d2d::rules::level_ids::kBloodMoor;
        std::vector<Monster> pack{ make_monster(*data, int(zombie_row->second), 10.f, 10.f, thorns_rng, 0) };
        auto& zombie = pack[0];
        zombie.stats.hit_points = zombie.hit_points = 100000;
        set_mode(*data, zombie, "A1", 0);
        std::array<Foe, 1> foes{};
        foes[0].x = 11.f; foes[0].y = 10.f;
        foes[0].fighter.thorns = 5;
        const Crowd crowd;
        std::vector<Missile> missiles;
        for (std::uint32_t frame = 1; frame <= 1000 && foes[0].hits == 0; ++frame)
            monster_update(*data, here, zombie, foes, thorns_rng, frame * 40, 0.04f, crowd, missiles, pack);
        assert(foes[0].hits >= 1 && zombie.hit_points < 100000 && zombie.struck_event);
    }

    {
        // The Golden Bird binds to the first qualifying boss made in Act 3,
        // including a nearby level while the player is still elsewhere.
        World bird_world(&*data, -1, -1);
        bird_world.enter(character);
        Level act2{}, act3{};
        act2.id = d2d::rules::level_ids::kLutGholein;
        act3.id = d2d::rules::level_ids::kSpiderForest;
        int type = 0;
        while (std::size_t(type) < data->mon_is_npc.size() && (type == 0x197 || data->mon_is_npc[std::size_t(type)])) ++type;
        assert(std::size_t(type) < data->mon_is_npc.size());
        Monster boss;
        boss.type = type;
        boss.boss = d2d::rules::Boss::unique;
        bird_world.hosted_quests = true;                       // the game's own records: nothing binds
        bird_world.fight.add_monster(boss, &act3);
        bird_world.act3_bind_new_bosses();
        assert(bird_world.golden_bird.bound == -1 && bird_world.golden_bird.armed && bird_world.fight.made_bosses.empty());
        bird_world.hosted_quests = false;
        bird_world.fight.add_monster(boss, &act2);             // the earlier boss is in another act
        const int first_act3 = bird_world.fight.spawning.next_monster_id;
        bird_world.fight.add_monster(boss, &act3);             // made in a nearby level
        bird_world.fight.add_monster(boss, &act3);             // later Act 3 boss cannot replace it
        bird_world.act3_bind_new_bosses();
        assert(bird_world.golden_bird.bound == first_act3 && bird_world.fight.made_bosses.empty());
        bird_world.fight.add_monster(std::move(boss), &act3);  // unarmed: later bosses are dropped
        bird_world.act3_bind_new_bosses();
        assert(bird_world.golden_bird.bound == first_act3 && !bird_world.golden_bird.armed && bird_world.fight.made_bosses.empty());
    }

    {
        // Every local participant gets the effect even after quest credit;
        // the all-seals trigger starts Diablo's sequence only once.
        World effects(&*data, -1, -1);
        effects.enter(character);
        auto partner = character;
        partner.name = "QuakePartner";
        effects.join(partner);
        for (auto& participant : effects.players) {
            participant->events.clear();
            d2d::rules::quest::set(participant->character.header.quests[0], 6, 0);
        }
        effects.act1_kill({ d2d::rules::monster_ids::kAndariel, 0, 0, 1 }, 1000);
        for (auto& participant : effects.players) {
            assert(participant->events.size() == 1);
            assert(std::get<ev::QuestQuake>(participant->events[0]).kind == d2d::rules::QuestQuake::andariel);
            participant->events.clear();
        }
        Level sanctuary;
        sanctuary.id = d2d::rules::level_ids::kChaosSanctuary;
        assert(!effects.view().diablo_red);
        effects.level = &sanctuary;
        effects.diablo_release(1000);
        effects.diablo_release(1040);
        for (const auto& participant : effects.players) {
            assert(participant->events.size() == 1);
            assert(std::get<ev::QuestQuake>(participant->events[0]).kind == d2d::rules::QuestQuake::diablo);
        }
        // The red fill (event 12) from the release; Diablo's death ends it
        // in a classic game only (event 13, LAB_005b5369).
        assert(effects.view().diablo_red);
        effects.terror.dead = true;
        assert(effects.view().diablo_red == effects.lead().character.header.expansion());
        // Cloak of Shadows' state (153) at level 1, auralen 200: each player's
        // dip, in 5, held 120, back 80, in the caster's level (FUN_004d87e0).
        for (auto& participant : effects.players) participant->events.clear();
        effects.fight.cloaks.push_back(200);
        effects.cloak_dips();
        assert(effects.fight.cloaks.empty());
        for (const auto& participant : effects.players) {
            assert(participant->events.size() == 1);
            const auto& dip = std::get<ev::AmbientDip>(participant->events[0]);
            assert(dip.fade_in == 5 && dip.hold == 120 && dip.back == 80 && dip.level == d2d::rules::level_ids::kChaosSanctuary);
        }
    }
    World world(&*data, -1, -1);
    world.enter(character);
    for (std::uint32_t tick = 1; tick <= 25; ++tick) world.tick({}, tick * kTickMs, (tick - 1) * kTickMs);
    const auto view = world.view();
    assert(view.level && view.level->id == 1 && !view.dead);
    assert(!view.level->unit_blocked(view.player.x, view.player.y));
    // FUN_00545340's free spot (the seals' flash): its 7 x 7, centred a
    // subtile up-left, is clear.
    {
        const int start_x = int(view.player.x * 5), start_y = int(view.player.y * 5);
        const auto spot = view.level->free_area(start_x, start_y, 3, 0x3f11, 100);
        assert(spot);
        for (int row = -3; row <= 3; ++row)
            for (int column = -3; column <= 3; ++column)
                assert(!view.level->blocked((float(spot->first - 1 + column) + 0.5f) / 5, (float(spot->second - 1 + row) + 0.5f) / 5, 0x0f11));
        assert(std::abs(spot->first - start_x) < 100 && std::abs(spot->second - start_y) < 100);
    }
    std::printf("OK: %s in level %d at (%.1f, %.1f)\n", character.name.c_str(), view.level->id, double(view.player.x), double(view.player.y));
    {   // A walk's % (FUN_00623f50): 100, a run's run x 100 / walk (stamina left),
        // effective FRW 150 x v / (150 + v), chill's -50, at least 25.
        auto& walker = *world.actor;
        const auto stamina = walker.character.stats.values[d2d::d2s::kStamina];
        const int run_percent = data->run_velocity[kBarbarian] * 100 / data->walk_velocity[kBarbarian];
        const int frw = std::exchange(walker.player_combat.frw, 0);
        assert(stamina > 0 && run_percent > 100 && !walker.running && world.walk_percent(walker, 26 * kTickMs) == 100);
        walker.running = true;
        assert(world.walk_percent(walker, 26 * kTickMs) == run_percent);
        walker.player_combat.frw = 50;
        assert(world.walk_percent(walker, 26 * kTickMs) == run_percent + 37);
        walker.character.stats.values[d2d::d2s::kStamina] = 0;                    // out of stamina: a walk
        assert(world.walk_percent(walker, 26 * kTickMs) == 137);
        walker.character.stats.values[d2d::d2s::kStamina] = stamina;
        walker.running = false; walker.player_combat.frw = 0; walker.chilled = 27 * kTickMs;
        assert(world.walk_percent(walker, 26 * kTickMs) == 50 && world.walk_percent(walker, 27 * kTickMs) == 100);
        walker.player_combat.frw = -100;                                            // the floor
        assert(world.walk_percent(walker, 26 * kTickMs) == 25);
        walker.player_combat.frw = frw; walker.chilled = 0;
        // A joined game's other player: its class's run / walk, no FRW, chill from its states.
        assert(World::walk_percent(*data, kBarbarian, true, 0, false) == run_percent);
        assert(World::walk_percent(*data, kBarbarian, false, 0, true) == 50 && World::walk_percent(*data, 99, false, 0, false) == 100);
        assert(d2d::rules::moving_anim_rate(true, World::walk_percent(*data, kBarbarian, true, 0, false)) == 0x65 * run_percent / 100);
        // A run that drains the last stamina is a walk that frame, before its
        // regen (0x580c5f: FUN_0057f090): staminarecoverybonus 1000 gives a
        // run regen, a walk at 0 none.
        const auto* town = std::exchange(world.level, data->level(d2d::rules::level_ids::kBloodMoor));
        const auto bonus = std::exchange(walker.psum[d2d::d2s::kStaminaRecoveryBonus], 1000);
        walker.player.walking = walker.running = true;
        walker.character.stats.values[d2d::d2s::kStamina] = 1;
        world.stamina_frame();
        assert(walker.character.stats.values[d2d::d2s::kStamina] == 0);
        world.level = town;
        walker.psum[d2d::d2s::kStaminaRecoveryBonus] = bonus;
        walker.player.walking = walker.running = false;
        walker.character.stats.values[d2d::d2s::kStamina] = stamina;
    }

    // d2d's autoloot (deviations.md #5): gold under the player goes into the purse.
    const auto purse = world.actor->character.stats.get(d2d::d2s::kGold);
    world.loot.put({ .code = "gld", .gold = 7 }, world.actor->player.x, world.actor->player.y, 1, world.fight.spawning.game, 26 * kTickMs);
    std::tie(world.loot.ground.back().x, world.loot.ground.back().y) = std::pair{ world.actor->player.x, world.actor->player.y };
    world.tick({}, 26 * kTickMs, 25 * kTickMs);
    assert(world.actor->character.stats.get(d2d::d2s::kGold) == purse + 7 && world.loot.ground.empty());
    {   // Diablo's death (FUN_004cc410): diablo_death on its DeaDelay, then the schwing 0x6a ticks
        // on and the hit 0xc1 ticks on; another monster's death plays no more than its own row.
        namespace snd = d2d::rules::sound_ids;
        const std::uint32_t died_ms = 26 * kTickMs;
        assert(data->sound_index.at("diablo_death") == snd::kDiabloDeath && data->sound_index.at("diablo_death_schwing") == snd::kDiabloDeathSchwing
               && data->sound_index.at("diablo_death_hit") == snd::kDiabloDeathHit && data->sound_index.at("cain_act1_help") == snd::kCainHelp);
        const auto count = [&](int sound, std::uint32_t when_ms) {
            return std::ranges::count_if(world.cues.due, [&](const Cues::Cue& cue) { return cue.sound == sound && cue.when_ms == when_ms; });
        };
        const auto type_of = [&](std::string_view id) {
            const auto found = std::ranges::find(data->monsters.types, id, [](const auto& type) { return std::string_view(type.id); });
            assert(found != data->monsters.types.end());
            return int(found - data->monsters.types.begin());
        };
        const auto dies = [&](std::string_view id) {
            Monster dying;
            dying.type = type_of(id);
            dying.sounded = true;
            dying.mode = "DT";
            world.cues.due.clear();
            world.fight.monster_sounds(dying, died_ms);
        };
        dies("diablo");
        const auto& diablo = data->mon_sounds.at("diablo");
        assert(diablo.death == snd::kDiabloDeath);
        assert(count(snd::kDiabloDeath, died_ms + std::uint32_t(diablo.death_del) * kTickMs) == 1);
        assert(count(snd::kDiabloDeathSchwing, died_ms + snd::kDiabloSchwingTicks * kTickMs) == 1);
        assert(count(snd::kDiabloDeathHit, died_ms + snd::kDiabloHitTicks * kTickMs) == 1);
        dies("zombie1");
        assert(std::ranges::none_of(world.cues.due, [](const Cues::Cue& cue) { return cue.sound == snd::kDiabloDeathSchwing || cue.sound == snd::kDiabloDeathHit; }));
        world.cues.due.clear();
        std::printf("OK: Diablo's death plays its schwing and hit after it\n");
    }
    {   // A missile's hit class (Foe::hit_class) is the struck player's, a get-hit keeps it, and a
        // later block plays its block sound (FUN_004cb860): an arrow's block_arrow. A kick plays
        // weapon_kick (FUN_004cc5b0), an Assassin's 4 ticks on.
        namespace snd = d2d::rules::sound_ids;
        const std::uint32_t hit_ms = 26 * kTickMs;
        auto& hero = *world.actor;
        const auto life = hero.character.stats.values[d2d::d2s::kLife];
        const std::vector<d2d::d2s::Item> items = hero.character.items;   // kept to put back
        const auto count = [&](int sound, std::uint32_t when_ms) {
            return std::ranges::count_if(world.cues.due, [&](const Cues::Cue& cue) { return cue.sound == sound && cue.when_ms == when_ms; });
        };
        const int arrow = data->missiles.contains("arrow") ? data->missiles.at("arrow").hit_class : 10;
        world.cues.due.clear();
        auto side = std::array{ world.fight.player_foe(hit_ms), world.fight.merc_foe(hit_ms) };
        side[0].hits = 1;
        side[0].hit_class = arrow;
        // Half of max life: a sure get-hit for any hit class (FUN_0057cb00: 4 x max / d, d at most 8 for an
        // arrow's class); a quarter was only a 75 % band for class 10 / 11.
        side[0].damage = side[0].physical = std::max(int(hero.character.stats.fixed(d2d::d2s::kMaxLife) / 2), 1);
        side[0].blows.push_back({ side[0].damage, arrow, false, side[0].damage });
        hero.pmode = -1;
        world.fight.hurt_side(side, hit_ms);
        assert(hero.pmode == kModeGH && hero.shown_class == arrow && hero.struck_class == 0);
        assert(count(snd::impact(arrow, false).impact, hit_ms) == 1);
        hero.pmode = -1;
        world.cues.due.clear();
        auto blocked = std::array{ world.fight.player_foe(hit_ms), world.fight.merc_foe(hit_ms) };
        blocked[0].blocked = true;
        world.fight.hurt_side(blocked, hit_ms);
        assert(hero.pmode == kModeBL && count(snd::kBlockArrow, hit_ms) == 1);
        // The landed blow's class, not a melee swing that missed the same frame; a small hit
        // that knocks back plays it on the knockback's get-hit.
        const auto zombie = std::ranges::find(data->monsters.types, std::string_view("zombie1"), [](const auto& type) { return std::string_view(type.id); });
        assert(zombie != data->monsters.types.end() && zombie->hit_class != arrow);
        Monster swinger;
        swinger.type = int(zombie - data->monsters.types.begin());
        world.fight.add_monster(swinger);
        hero.pmode = -1;
        world.cues.due.clear();
        auto knocked = std::array{ world.fight.player_foe(hit_ms), world.fight.merc_foe(hit_ms) };
        knocked[0].hits = 1;
        knocked[0].hit_class = arrow;
        knocked[0].melee_by.push_back(world.fight.monsters.back().id);
        knocked[0].damage = knocked[0].physical = 1;
        for (const auto& [step_x, step_y] : { std::pair{ 1.f, 0.f }, std::pair{ -1.f, 0.f }, std::pair{ 0.f, 1.f }, std::pair{ 0.f, -1.f } })
            if (!world.level->unit_blocked(hero.player.x + step_x, hero.player.y + step_y, hero.player.shape)) {
                knocked[0].knocked_from = std::pair{ hero.player.x - step_x, hero.player.y - step_y };
                break;
            }
        assert(knocked[0].knocked_from);
        world.fight.hurt_side(knocked, hit_ms);
        assert(hero.pmode == kModeGH && hero.shown_class == arrow && count(snd::impact(arrow, false).impact, hit_ms) == 1);
        world.fight.monsters.pop_back();
        hero.knock.reset();
        // A hit too small for a get-hit moves the class too (FUN_0057cee0 sets unit flag 0x8000,
        // FUN_00597cf0 sends +0xb0 in S->C 0x0c): the next block plays a weapon's, not the arrow's.
        const auto weapon = std::ranges::find_if(data->monsters.types, [](const auto& type) { return snd::block(type.hit_class) == snd::kBlockWeapon; });
        assert(weapon != data->monsters.types.end());
        hero.pmode = -1;
        world.cues.due.clear();
        auto grazed = std::array{ world.fight.player_foe(hit_ms), world.fight.merc_foe(hit_ms) };
        grazed[0].hits = 1;
        grazed[0].hit_class = weapon->hit_class;
        grazed[0].damage = grazed[0].physical = 1;
        world.fight.hurt_side(grazed, hit_ms);
        assert(hero.pmode != kModeGH && hero.shown_class == weapon->hit_class);
        hero.pmode = -1;
        auto blocked_again = std::array{ world.fight.player_foe(hit_ms), world.fight.merc_foe(hit_ms) };
        blocked_again[0].blocked = true;
        world.fight.hurt_side(blocked_again, hit_ms);
        assert(hero.pmode == kModeBL && count(snd::kBlockWeapon, hit_ms) == 1 && count(snd::kBlockArrow, hit_ms) == 0);
        hero.pmode = -1;
        world.cues.due.clear();
        world.fight.set_pmode(kModeKK, hit_ms);
        assert(count(snd::kKick, hit_ms) == 1);
        const auto was = hero.character.character_class;
        hero.character.character_class = d2d::d2s::kAssassin;
        world.cues.due.clear();
        world.fight.set_pmode(kModeKK, hit_ms);
        assert(count(snd::kKick, hit_ms) == 0 && count(snd::kKick, hit_ms + snd::kKickDelayMs) == 1);
        hero.character.character_class = was;
        hero.pmode = -1; hero.player.mode_ms = hit_ms;
        hero.character.stats.values[d2d::d2s::kLife] = life;
        hero.character.items = items;
        hero.struck_class = hero.shown_class = 0;
        world.cues.due.clear();
        std::printf("OK: an arrow's get-hit, then block_arrow on a block; a graze's class blocked; weapon_kick, an Assassin's late\n");
    }
    {   // A monster's hit carries its 256ths into the player's life; Bone Armor takes its pool off the fine physical and the
        // rest keeps them (FUN_005c6370); a life under one whole point is dead (FUN_0057c6c0, 0057c865).
        auto& hero = *world.actor;
        const auto life = hero.character.stats.values[d2d::d2s::kLife];
        const auto pool = std::tuple{ hero.absorb_pool, hero.absorb_frac, hero.absorb_skill };
        const std::vector<Fight::Hero::SelfState> states = hero.self_states;   // kept to put back
        const std::uint32_t when_ms = 40 * kTickMs;
        const std::int64_t start = std::int64_t(50) << 8;
        auto hit = [&](int whole, int frac) {
            auto side = std::array{ world.fight.player_foe(when_ms), world.fight.merc_foe(when_ms) };
            side[0].hits = 1;
            side[0].damage = side[0].physical = whole;
            side[0].frac = frac;
            side[0].blows.push_back({ whole, 0, false, whole, 0, false, frac });
            world.fight.hurt_side(side, when_ms);
        };
        hero.character.stats.values[d2d::d2s::kLife] = start;
        hit(3, 100);                                                                  // 3.39 hp, no state
        assert(hero.character.stats.values[d2d::d2s::kLife] == start - (3 * 256 + 100));
        hero.character.stats.values[d2d::d2s::kLife] = start;
        hero.absorb_skill = 68;                                                       // Bone Armor
        hero.self_states.push_back({ 68, 1, ~0u });
        hero.absorb_pool = 2; hero.absorb_frac = 0;
        hit(5, 100);                                                                  // 5.39 hp less a 2 hp pool: 3.39 hp, the fraction kept
        assert(hero.character.stats.values[d2d::d2s::kLife] == start - (3 * 256 + 100) && hero.absorb_pool == 0 && hero.absorb_frac == 0);
        hero.self_states.push_back({ 68, 1, ~0u });
        hero.character.stats.values[d2d::d2s::kLife] = start;
        hero.absorb_pool = 10; hero.absorb_frac = 0;
        hit(5, 100);                                                                  // a pool past the hit takes the fraction too
        assert(hero.character.stats.values[d2d::d2s::kLife] == start && hero.absorb_pool == 4 && hero.absorb_frac == 256 - 100);
        {   // game.exe absorbs first and reduces after: a 10.x hit with 2 flat and 50 %, a 3 hp pool (FUN_005c6370 then FUN_0057bf80)
            const int raw = 10 * 256 + 90;
            const int reduced = d2d::rules::reduce_fine(raw, 50, 2);
            auto side = std::array{ world.fight.player_foe(when_ms), world.fight.merc_foe(when_ms) };
            side[0].hits = 1;
            side[0].damage = side[0].physical = reduced >> 8;
            side[0].frac = reduced & 255;
            side[0].blows.push_back({ reduced >> 8, 0, false, reduced >> 8, 0, false, reduced & 255, raw, 50, 2 });
            hero.self_states.push_back({ 68, 1, ~0u });
            hero.absorb_pool = 3; hero.absorb_frac = 0;
            hero.character.stats.values[d2d::d2s::kLife] = start;
            world.fight.hurt_side(side, when_ms);
            assert(hero.character.stats.values[d2d::d2s::kLife] == start - d2d::rules::reduce_fine(raw - 3 * 256, 50, 2) && hero.absorb_pool == 0);
            hero.self_states = states;
        }
        {   // a hit the reduction takes to 0 still empties the pool: a 1.17 hp record, 2 flat, a 3 hp pool (the pool takes the unreduced field)
            const int raw = 256 + 44;
            assert(d2d::rules::reduce_fine(raw, 0, 2) == 0);
            auto side = std::array{ world.fight.player_foe(when_ms), world.fight.merc_foe(when_ms) };
            side[0].hits = 1;
            side[0].blows.push_back({ 0, 0, false, 0, 0, false, 0, raw, 0, 2 });
            hero.self_states.push_back({ 68, 1, ~0u });
            hero.absorb_pool = 3; hero.absorb_frac = 0;
            hero.character.stats.values[d2d::d2s::kLife] = start;
            world.fight.hurt_side(side, when_ms);
            assert(hero.character.stats.values[d2d::d2s::kLife] == start && hero.absorb_pool * 256 + hero.absorb_frac == 3 * 256 - raw);
            hero.self_states = states;
        }
        hero.self_states = states;
        hero.character.stats.values[d2d::d2s::kLife] = (std::int64_t(1) << 8) + 200;   // 1.78 hp
        hit(0, 100);                                                                  // 0.39 hp: 1.39 left
        assert(hero.character.stats.values[d2d::d2s::kLife] == 256 + 100 && !world.fight.dead());
        hit(0, 150);                                                                  // 0.59 more leaves 0.80: under one whole point, dead
        assert(hero.character.stats.values[d2d::d2s::kLife] == 0 && world.fight.dead());
        hero.pmode = -1; hero.player.mode_ms = when_ms;
        std::tie(hero.absorb_pool, hero.absorb_frac, hero.absorb_skill) = pool;
        hero.self_states = states;
        hero.character.stats.values[d2d::d2s::kLife] = life;
        world.cues.due.clear();
        std::printf("OK: a monster's hit keeps its 256ths through Bone Armor's pool; under one whole point of life is dead\n");
    }
    {   // A merc under one whole point of life is dead, as the player and a monster are (hurt, 0057c86c): 3 hp takes 1.39, then 0.47, then 0.16
        auto& hero = *world.actor;
        const std::optional<Monster> saved = hero.merc;   // kept to put back
        const std::uint32_t when_ms = 44 * kTickMs;
        Monster merc;
        merc.hit_points = 3;
        hero.merc = merc;
        auto hit = [&](int whole, int frac) {
            auto side = std::array{ world.fight.player_foe(when_ms), world.fight.merc_foe(when_ms) };
            side[1].hits = 1;
            side[1].damage = side[1].physical = whole;
            side[1].frac = frac;
            side[1].blows.push_back({ whole, 0, false, whole, 0, false, frac });
            world.fight.hurt_side(side, when_ms);
        };
        hit(1, 100);                                                                  // 3 - 1.39 = 1.61 hp: alive
        assert(hero.merc->hit_points == 2 && hero.merc->life_frac == 100 && hero.merc->mode != "DT");
        hit(0, 120);                                                                  // 1.61 - 0.47 = 1.14 hp: alive
        assert(hero.merc->hit_points == 2 && hero.merc->life_frac == 220 && hero.merc->mode != "DT");
        assert(hero.merc->death_seq == 0);
        hit(0, 40);                                                                   // 0.98 hp: under one whole point, dead
        assert(hero.merc->hit_points <= 0 && hero.merc->mode == "DT");
        assert(hero.merc->death_seq > 0);                                             // DT's start: on its room's ring (FUN_005a6ff0)
        hero.merc = saved;
        world.cues.due.clear();
        std::printf("OK: a merc under one whole point of life is dead\n");
    }
    {   // A belt taken off (FUN_00560cd0 -> FUN_005608c0): what its rows past
        // the first held goes to the inventory.
        World belted(&*data, -1, -1);
        belted.enter(character);
        const auto big = std::ranges::find_if(data->rules.item_info, [&](const auto& entry) {
            return entry.second.belt >= 0 && entry.second.belt < 7 && data->belts[std::size_t(entry.second.belt)].boxes == 16;
        });
        assert(big != data->rules.item_info.end());
        auto& items = belted.actor->character.items;
        items.clear();                                                     // only what's given below: the spill always has room
        const auto give = [&](const std::string& code, int location, int column, int slot, int id) {
            d2d::d2s::Item given;
            given.code = code; given.location = location; given.column = column; given.slot = slot; given.id = id; given.identified = true;
            items.push_back(std::move(given));
        };
        give(big->first, d2d::d2s::item_location::kEquipped, 0, d2d::d2s::body_location::kBelt, 9001);
        give("hp1", d2d::d2s::item_location::kBelt, 0, 0, 9002);
        give("hp1", d2d::d2s::item_location::kBelt, 12, 0, 9003);
        belted.apply(d2d::game::cmd::ToCursor{ 9001 }, 27 * kTickMs);
        assert(belted.actor->held && belted.actor->held->id == 9001);
        const auto kept = std::ranges::find(items, 9002, &d2d::d2s::Item::id);
        const auto spilt = std::ranges::find(items, 9003, &d2d::d2s::Item::id);
        assert(kept != items.end() && kept->location == d2d::d2s::item_location::kBelt);
        assert(spilt != items.end() && spilt->location == d2d::d2s::item_location::kStored && spilt->panel == d2d::d2s::item_panel::kInventory);
        std::printf("OK: a belt taken off spills its lost rows into the inventory\n");
        // Sold at a vendor (FUN_00579510): a belt item isn't (no body slot for
        // FUN_00560cd0); the worn belt is, and spills as it comes off.
        belted.actor->held.reset();
        give(big->first, d2d::d2s::item_location::kEquipped, 0, d2d::d2s::body_location::kBelt, 9001);
        give("hp1", d2d::d2s::item_location::kBelt, 12, 0, 9004);
        const auto& npcs = belted.level->npcs;
        const int charsi = int(std::ranges::find(npcs, d2d::rules::monster_ids::kCharsi, &Npc::hc_idx) - npcs.begin());
        belted.apply(d2d::game::cmd::OpenTrade{ charsi, false }, 27 * kTickMs);
        assert(belted.actor->store.npc == charsi);
        belted.apply(d2d::game::cmd::Sell{ 9002 }, 27 * kTickMs);
        const auto unsold = std::ranges::find(items, 9002, &d2d::d2s::Item::id);
        assert(unsold != items.end() && unsold->location == d2d::d2s::item_location::kBelt);
        belted.apply(d2d::game::cmd::Sell{ 9001 }, 27 * kTickMs);
        assert(std::ranges::find(items, 9001, &d2d::d2s::Item::id) == items.end());
        const auto moved = std::ranges::find(items, 9004, &d2d::d2s::Item::id);
        assert(moved != items.end() && moved->location == d2d::d2s::item_location::kStored);
        std::printf("OK: a worn belt sells and spills; a belt item doesn't sell\n");
    }
    {   // A two-hander into a full right hand beside a shield (FUN_0063dd90
        // code 7, FUN_00561220): the shield to the inventory, the sword to the
        // cursor. The inventory full: code 0, refused with the class's
        // "impossible" (voice 0x13, FUN_00490780 -> FUN_004cb9c0).
        World hands(&*data, -1, -1);
        hands.enter(character);
        auto& items = hands.actor->character.items;
        items.clear();
        const auto give = [&](const std::string& code, int location, int panel, int column, int row, int slot, int id) {
            d2d::d2s::Item given;
            given.code = code; given.location = location; given.panel = panel; given.column = column; given.row = row; given.slot = slot; given.id = id; given.identified = true;
            items.push_back(std::move(given));
        };
        const auto arm = [&] {
            std::erase_if(items, [](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kEquipped; });
            give("ssd", d2d::d2s::item_location::kEquipped, 0, 0, 0, d2d::d2s::body_location::kRightArm, 9101);
            give("buc", d2d::d2s::item_location::kEquipped, 0, 0, 0, d2d::d2s::body_location::kLeftArm, 9102);
            hands.actor->held = d2d::d2s::Item{ .code = "sst", .identified = true, .id = 9103 };
        };
        arm();
        hands.apply(d2d::game::cmd::ToBody{ d2d::d2s::body_location::kRightArm }, 27 * kTickMs);
        assert(hands.actor->held && hands.actor->held->id == 9101);
        const auto shield = std::ranges::find(items, 9102, &d2d::d2s::Item::id);
        assert(shield != items.end() && shield->location == d2d::d2s::item_location::kStored && shield->panel == d2d::d2s::item_panel::kInventory);
        items.clear();
        const auto& layout = data->inv_layout[std::size_t(hands.actor->character.header.cls)];
        for (int row = 0; row < layout.rows; ++row)
            for (int column = 0; column < layout.cols; ++column) give("hp1", d2d::d2s::item_location::kStored, d2d::d2s::item_panel::kInventory, column, row, 0, 9200 + row * layout.cols + column);
        arm();
        hands.cues.due.clear();
        hands.apply(d2d::game::cmd::ToBody{ d2d::d2s::body_location::kRightArm }, 27 * kTickMs);
        assert(hands.actor->held && hands.actor->held->id == 9103);
        static constexpr std::array<const char*, 7> kClassNames{ "amazon", "sorceress", "necromancer", "paladin", "barbarian", "druid", "assassin" };
        const auto voice = data->sound_index.find(std::format("{}_impossible_1", kClassNames[std::size_t(std::clamp(hands.actor->character.character_class, 0, 6))]));
        assert(voice != data->sound_index.end() && std::ranges::count(hands.cues.due, voice->second, &Cues::Cue::sound) == 1);
        std::printf("OK: a two-hander into a full hand puts the shield in the inventory; no room: impossible\n");
        // A set piece put on from the bag (d2d's EquipFromBag, a body slot's item on) redoes the worn
        // pieces' lists as ToBody does (FUN_0055dbc0's last loop: refresh_set_lists).
        const auto& sets = data->rules.sets;
        const auto row_of = [&](std::string_view code) {
            return int(std::ranges::find_if(sets, [&](const d2d::rules::Special& row) { return row.code == code && row.index.starts_with("Sigon"); }) - sets.begin());
        };
        const int visor = row_of("ghm"), shelter = row_of("gth");
        if (visor < int(sets.size()) && shelter < int(sets.size()) && sets[std::size_t(visor)].add_func != 0) {
            items.clear();
            hands.actor->held.reset();
            give("ghm", d2d::d2s::item_location::kEquipped, 0, 0, 0, d2d::d2s::body_location::kHead, 9301);
            give("gth", d2d::d2s::item_location::kStored, d2d::d2s::item_panel::kInventory, 0, 0, 0, 9302);
            for (auto& piece : items) piece.quality = 5;
            items[0].set_id = visor; items[1].set_id = shelter;
            hands.actor->character.stats.values[d2d::d2s::kLevel] = 40;
            hands.actor->character.stats.values[d2d::d2s::kStr] = 200;
            const d2d::game::Order equip{ hands.actor->id, d2d::game::cmd::EquipFromBag{ 9302 } };   // through the tick's command loop, as a click
            hands.tick({ &equip, 1 }, 28 * kTickMs, 27 * kTickMs);
            const auto equipped = std::ranges::find(items, 9302, &d2d::d2s::Item::id);
            assert(equipped != items.end() && equipped->location == d2d::d2s::item_location::kEquipped);
            assert(std::ranges::find(items, 9301, &d2d::d2s::Item::id)->set_on != 0);
            std::printf("OK: a set piece put on from the bag redoes the worn pieces' lists\n");
        }
    }
    {   // A vendor's stock and Kashya's hire list last the game, not one opening.
        const auto& npcs = world.level->npcs;
        const auto index_of = [&](int hc_idx) { return int(std::ranges::find(npcs, hc_idx, &Npc::hc_idx) - npcs.begin()); };
        const int charsi = index_of(d2d::rules::monster_ids::kCharsi), kashya = index_of(d2d::rules::monster_ids::kKashya);
        auto codes = [&] {
            std::vector<std::string> out;
            for (const auto& tab : world.actor->store.tabs) for (const auto& item : tab) out.push_back(item.code + std::to_string(item.id));
            return out;
        };
        world.apply(d2d::game::cmd::OpenTrade{ charsi }, 27 * kTickMs);
        const auto first = codes();
        world.apply(d2d::game::cmd::CloseTrade{}, 27 * kTickMs);
        world.apply(d2d::game::cmd::OpenTrade{ charsi }, 27 * kTickMs);
        assert(!first.empty() && codes() == first);
        world.apply(d2d::game::cmd::CloseTrade{}, 27 * kTickMs);
        world.apply(d2d::game::cmd::OpenHire{ kashya }, 27 * kTickMs);
        const auto offers = world.hire_offers(0);
        world.apply(d2d::game::cmd::OpenHire{ kashya }, 27 * kTickMs);
        assert(!offers.empty() && world.hire_offers(0).size() == offers.size() && world.hire_offers(0).front().seed == offers.front().seed);
        std::printf("OK: Charsi's stock and Kashya's offers outlast their windows\n");
        // C->S 0x32 names the stock item by its unit id on any tab (FUN_00577830 -> FUN_00552f60): each stock item has
        // one; a bought item moves with it, an id not in the store is refused. 0x36 names the entry (FUN_005770e0).
        world.apply(d2d::game::cmd::OpenTrade{ charsi }, 27 * kTickMs);
        auto& store = world.actor->store;
        std::vector<int> stock_ids;
        for (const auto& tab : store.tabs) for (const auto& item : tab) { assert(item.id >= 0); stock_ids.push_back(item.id); }
        std::ranges::sort(stock_ids);
        assert(std::ranges::adjacent_find(stock_ids) == stock_ids.end());
        const auto last_tab = std::ranges::find_if(store.tabs.rbegin(), store.tabs.rend(), [](const auto& tab) { return !tab.empty(); });
        assert(last_tab != store.tabs.rend());
        const int wanted = std::ranges::find_if(*last_tab, [&](const auto& item) { return !d2d::rules::store_perm(store, item.code); })->id;
        store.tab = 0;
        world.actor->character.stats.values[d2d::d2s::kGold] = 1'000'000;
        world.apply(d2d::game::cmd::Buy{ wanted }, 27 * kTickMs);
        assert(std::ranges::find(world.actor->character.items, wanted, &d2d::d2s::Item::id) != world.actor->character.items.end());
        for (const auto& tab : world.actor->store.tabs) assert(std::ranges::find(tab, wanted, &d2d::d2s::Item::id) == tab.end());
        world.actor->events.clear();
        world.apply(d2d::game::cmd::Buy{ wanted }, 27 * kTickMs);
        assert(std::ranges::any_of(world.actor->events, [](const auto& event) { return std::holds_alternative<d2d::game::ev::TradeResult>(event); }));
        world.apply(d2d::game::cmd::CloseTrade{}, 27 * kTickMs);
        world.apply(d2d::game::cmd::OpenHire{ kashya }, 27 * kTickMs);
        const auto listed = world.hire_offers(0);
        assert(listed.size() >= 2);
        world.apply(d2d::game::cmd::Hire{ listed[1].name }, 27 * kTickMs);
        const auto after = world.hire_offers(0);
        assert(std::ranges::find(after, listed[1].name, &d2d::rules::MercOffer::name) == after.end());
        std::printf("OK: a buy names the stock item by its unit id, a hire the entry by its name\n");
    }
    {   // Leaving town restocks the vendors that a trade stocked (FUN_00537340
        // -> FUN_00537230 -> FUN_00536d10); the stock is kept until then. A
        // gamble list lasts one talk (C->S 0x30 -> FUN_00572f20 ->
        // FUN_00537190), so each talk with Gheed rolls a new one.
        World vendors(&*data, -1, -1);
        vendors.enter(character);
        const auto* camp = vendors.level;
        const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
        const auto index_of = [&](int hc_idx) { return int(std::ranges::find(camp->npcs, hc_idx, &Npc::hc_idx) - camp->npcs.begin()); };
        const int charsi = index_of(d2d::rules::monster_ids::kCharsi), gheed = index_of(d2d::rules::monster_ids::kGheed);
        const auto codes = [&](int npc, bool gamble) {
            vendors.apply(d2d::game::cmd::OpenTrade{ npc, gamble }, 27 * kTickMs);
            std::vector<std::string> out;
            for (const auto& tab : vendors.actor->store.tabs) for (const auto& item : tab) out.push_back(item.code + std::to_string(item.id));
            vendors.apply(d2d::game::cmd::CloseTrade{}, 27 * kTickMs);
            return out;
        };
        const auto away_and_back = [&] {
            vendors.arrive(moor, float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2, "a test");
            vendors.arrive(camp, camp->start.first, camp->start.second, "a test");
        };
        const auto list = codes(gheed, true);
        assert(!list.empty() && codes(gheed, true) != list);              // a new talk, a new list
        const auto stock = codes(charsi, false);
        assert(!stock.empty() && codes(charsi, false) == stock);
        vendors.arrive(camp, camp->start.first, camp->start.second, "a test");   // town to town: not left
        assert(codes(charsi, false) == stock);
        away_and_back();
        assert(codes(charsi, false) != stock);
        // A store left open ends with the trip (here the camp's waypoint, as a
        // player takes it): no deal saves the old stock back.
        const auto stone = std::ranges::find(camp->npcs, d2d::rules::operate_fn::kWaypoint, &Npc::operate_fn);
        assert(stone != camp->npcs.end());
        for (const auto& act_levels : data->waypoint_levels)
            for (const auto& row : act_levels) if (row.level == d2d::rules::level_ids::kColdPlains) vendors.set_waypoint(row.waypoint);
        vendors.apply(d2d::game::cmd::OpenTrade{ charsi, false }, 27 * kTickMs);
        const std::array<std::vector<d2d::d2s::Item>, 4> open = vendors.actor->store.tabs;   // the list before the restock
        vendors.apply(d2d::game::cmd::Waypoint{ int(stone - camp->npcs.begin()), d2d::rules::level_ids::kColdPlains }, 27 * kTickMs);
        assert(vendors.level == data->level(d2d::rules::level_ids::kColdPlains));
        vendors.arrive(camp, camp->start.first, camp->start.second, "a test");
        assert(vendors.actor->store.npc < 0);
        const auto reopened = codes(charsi, false);
        assert(!reopened.empty());
        std::vector<std::string> before;
        for (const auto& tab : open) for (const auto& item : tab) before.push_back(item.code + std::to_string(item.id));
        assert(reopened != before);
        std::printf("OK: leaving town restocks the vendors; each talk with Gheed rolls a new list\n");
    }
    {   // FUN_00572f20 frees the closer's gamble list (FUN_00537190) only when
        // the vendor's talker list is then empty: while another player is still
        // on Gheed's list (rules::NpcTalkers), the list stays and comes back at
        // the next talk.
        World gamblers(&*data, -1, -1);
        gamblers.enter(character);
        const auto& npcs = gamblers.level->npcs;
        const int gheed = int(std::ranges::find(npcs, d2d::rules::monster_ids::kGheed, &Npc::hc_idx) - npcs.begin());
        assert(std::size_t(gheed) < npcs.size());
        auto& talker = gamblers.add_player();
        const auto gamble_list = [&] {
            gamblers.apply(d2d::game::cmd::OpenTrade{ gheed, true }, 27 * kTickMs);
            std::vector<std::string> out;
            for (const auto& tab : gamblers.actor->store.tabs) for (const auto& item : tab) out.push_back(item.code + std::to_string(item.id));
            gamblers.apply(d2d::game::cmd::CloseTrade{}, 27 * kTickMs);
            return out;
        };
        const auto talk_to_gheed = [&](bool joins) {
            auto& talkers = gamblers.npc_talkers[{ gamblers.level->id, gheed }];
            if (joins) {
                const bool joined = talkers.add(talker.id, {}) == d2d::rules::Join::added && talkers.mark(talker.id);
                assert(joined);
            } else {
                const bool ended = talkers.end(talker.id).reset;
                assert(ended);
            }
        };
        talk_to_gheed(true);
        const auto kept = gamble_list();
        assert(!kept.empty() && gamble_list() == kept);
        talk_to_gheed(false);
        assert(gamble_list() == kept);                                   // the kept list once more, freed at this close
        assert(gamble_list() != kept);
        // With split levels the last two leaving one by one (go_alone) free it too.
        talk_to_gheed(true);
        const auto split_kept = gamble_list();
        assert(gamble_list() == split_kept && !gamblers.kept_gambles.empty());
        const Level* gamble_town = gamblers.level;
        const auto* gamble_moor = data->level(d2d::rules::level_ids::kBloodMoor);
        gamblers.split_levels = true;
        for (auto& player : gamblers.players) {
            player->on_level = gamble_town;
            gamblers.act_as(*player);
            gamblers.go_alone(gamble_moor, float(gamble_moor->ds1.width()) / 2, float(gamble_moor->ds1.height()) / 2, "test");
        }
        assert(gamblers.kept_gambles.empty());
        std::printf("OK: a gamble list outlasts its talk while another player talks to Gheed\n");
    }
    {   // Each NPC heeds its own talkers (monster data +0x30, rules::NpcTalkers; the
        // visitor's FUN_00572dc0): two players talking to two NPCs make both stand
        // (FUN_00548b00's hold, AI control +0x14 = 40), and a list kept for another
        // level lists no one here.
        World pair(&*data, -1, -1);
        pair.enter(character);
        const auto& second = pair.add_player();
        std::vector<int> walkers;
        for (std::size_t i = 0; i < pair.level->npcs.size() && walkers.size() < 3; ++i)
            if (const auto& npc = pair.level->npcs[i]; npc.town_ai != TownAi::none && !npc.path.empty()) walkers.push_back(int(i));
        assert(walkers.size() == 3);
        const int town = pair.level->id;
        const bool joined = pair.npc_talkers[{ town, walkers[0] }].add(pair.lead().id, {}) == d2d::rules::Join::added
            && pair.npc_talkers[{ town, walkers[1] }].add(second.id, {}) == d2d::rules::Join::added
            && pair.npc_talkers[{ town + 1, walkers[2] }].add(second.id, {}) == d2d::rules::Join::added;
        assert(joined);
        pair.tick({}, 30 * kTickMs, 29 * kTickMs);
        const auto& first_npc = pair.npc_states[std::size_t(walkers[0])].brain;
        const auto& second_npc = pair.npc_states[std::size_t(walkers[1])].brain;
        assert(first_npc.listed && second_npc.listed && first_npc.held == 40 && second_npc.held == 40);
        assert(!pair.npc_states[std::size_t(walkers[2])].brain.listed);
        pair.drop_talker(second.id);                                     // leaving: off every list
        assert(pair.npc_talkers.size() == 1 && pair.npc_talkers.begin()->second.has(pair.lead().id));
        // A talk started that the client never showed (no Chat{npc}: a partner's
        // window the screen couldn't take) ends with its Chat{-1}; the other's stays.
        const bool started = pair.npc_talkers[{ town, walkers[1] }].add(second.id, {}) == d2d::rules::Join::added;
        assert(started && second.talking[0] < 0);
        pair.tick(std::vector<Order>{ Order{ second.id, cmd::Chat{ -1 } } }, 31 * kTickMs, 30 * kTickMs);
        assert(pair.npc_talkers.size() == 1 && pair.npc_talkers.begin()->second.has(pair.lead().id));
        // The party leaving together (arrive, one screen) takes every talk with it.
        const auto* talk_moor = data->level(d2d::rules::level_ids::kBloodMoor);
        pair.act_as(pair.lead());
        pair.arrive(talk_moor, float(talk_moor->ds1.width()) / 2, float(talk_moor->ds1.height()) / 2, "a test");
        assert(pair.npc_talkers.empty());
        std::printf("OK: two players talking to two NPCs make both stand; another level's talkers don't; unshown talks and trips end\n");
    }
    {   // gold find (FUN_005589a0): the coins times (100 + stat 79) / 100
        auto seed = world.fight.spawning.game;
        d2d::rules::Rng unit{ seed.next() };
        const int coins = d2d::rules::gold_amount(10, 0, unit);
        world.loot.put({ .code = "gld" }, world.actor->player.x, world.actor->player.y, 10, world.fight.spawning.game, 27 * kTickMs, false, 50);
        assert(!world.loot.ground.empty() && world.loot.ground.back().gold == coins * 150 / 100);
        world.loot.ground.pop_back();
    }

    // Gear: a set piece's bonus list 0 is on with two of its set worn;
    // charms in the inventory count, ones in the stash don't.
    {
        const auto& sets = data->rules.sets;
        std::size_t first = 0, second = 1;
        for (; first < sets.size(); ++first) {
            for (second = first + 1; second < sets.size() && sets[second].set != sets[first].set; ++second) {}
            if (second < sets.size()) break;
        }
        assert(second < sets.size());
        auto piece = [](std::size_t set_id, int slot) {
            d2d::d2s::Item worn;
            worn.quality = 5; worn.set_id = int(set_id); worn.location = 1; worn.slot = slot;
            return worn;
        };
        std::vector<d2d::d2s::Item> gear{ piece(first, 1), piece(second, 3), {} };
        gear[0].set_props = { { 0, 0, 15 } }; gear[0].set_lists = 1; gear[0].set_list_sizes = { 1 };
        gear[2].code = "cm1"; gear[2].panel = 1; gear[2].props = { { 80, 0, 20 } };
        auto total = [&](int stat) {
            int sum = 0;
            for (const auto& prop : gear_props(*data, gear)) if (prop.stat == stat) sum += prop.value;
            return sum;
        };
        assert(total(0) == 15 && total(80) == 20);
        assert(wearer(*data, 0, gear, character.stats).str == int(character.stats.get(d2d::d2s::kStr)) + 15);
        gear[1].slot = 0; gear[2].panel = 5;                      // one piece worn, the charm stashed
        assert(total(0) == 0 && total(80) == 0);
    }
    {
        // Charged skills (stat 204: param skill << 6 | level, value max << 8 |
        // left): an entry per worn item and skill with charges left; a
        // socketed item's under its holder's id (FUN_0065c820).
        namespace loc = d2d::d2s::item_location;
        namespace body = d2d::d2s::body_location;
        const int fire_bolt = data->skills.by_name.at("Fire Bolt");
        const auto charges = [&](int level, int left, int most) { return d2d::d2s::ItemProp{ .stat = d2d::d2s::kChargedSkill, .param = fire_bolt << 6 | level, .value = most << 8 | left }; };
        d2d::d2s::Item wand;
        wand.code = "wnd"; wand.location = loc::kEquipped; wand.slot = body::kRightArm; wand.id = 9001;
        wand.props = { charges(4, 2, 2) };
        assert((charged_skills({ wand }) == std::vector<ChargedSkill>{ { 9001, fire_bolt, 4, 2, 2 } }));
        d2d::d2s::Item stored = wand; stored.location = loc::kStored;
        d2d::d2s::Item empty = wand; empty.props = { charges(4, 0, 2) };
        d2d::d2s::Item jewel; jewel.props = { charges(2, 1, 5) };
        d2d::d2s::Item holder = wand; holder.props.clear(); holder.socketed_items = { jewel };
        assert(charged_skills({ stored }).empty() && charged_skills({ empty }).empty());
        assert((charged_skills({ holder }) == std::vector<ChargedSkill>{ { 9001, fire_bolt, 2, 1, 5 } }));
        // A cast from the entry (UseSkill::item) is at its own level, +skills
        // or not, and costs a charge, no mana (FUN_0056bfe0 -> FUN_0056bec0);
        // at 0 the entry's gone and the item turned away.
        auto& caster = *world.actor;
        const std::vector<d2d::d2s::Item> saved_items = caster.character.items;   // kept to put back
        const auto mana = caster.character.stats.values[d2d::d2s::kMana];
        d2d::d2s::Item ring;
        ring.code = "rin"; ring.location = loc::kEquipped; ring.slot = body::kRightRing; ring.id = 9002;
        ring.props = { { .stat = d2d::d2s::kAllSkills, .value = 3 } };
        caster.character.items.push_back(wand);
        caster.character.items.push_back(ring);
        const std::uint32_t cast_ms = 26 * kTickMs;
        const float aim_x = caster.player.x + 2, aim_y = caster.player.y;
        {   // Taken off between the command and the cast: checked where it's paid (FUN_00647840), no cast, nothing spent.
            caster.pmode = -1;
            world.apply(cmd::UseSkill{ fire_bolt, aim_x, aim_y, -1, false, 9001 }, cast_ms);
            auto& worn = caster.character.items[saved_items.size()];
            worn.location = loc::kStored;
            assert(world.fight.cast_level(fire_bolt) == 0 && !world.fight.cast_missile(fire_bolt, aim_x, aim_y, cast_ms));
            assert(worn.props[0].value == (2 << 8 | 2) && caster.character.stats.values[d2d::d2s::kMana] == mana);
            worn.location = loc::kEquipped;
        }
        for (int cast = 0; cast < 2; ++cast) {
            caster.pmode = -1;
            world.apply(cmd::UseSkill{ fire_bolt, aim_x, aim_y, -1, false, 9001 }, cast_ms);   // in town: no cast, the entry taken
            assert(caster.item_charge == (ChargedSkill{ 9001, fire_bolt, 4, 2 - cast, 2 }) && world.fight.skill_level(fire_bolt) == 4);
            assert(world.fight.cast_missile(fire_bolt, aim_x, aim_y, cast_ms));
            assert(caster.character.stats.values[d2d::d2s::kMana] == mana);
            // The cast's over: the entry's level goes with it (the panel and auras read the character's).
            assert(caster.pmode >= 0);
            world.fight.player_modes(false, caster.pmode_until, 0.f);
            assert(caster.pmode == -1 && caster.item_charge.item == -1 && world.fight.skill_level(fire_bolt) == 0);
        }
        assert(caster.character.items[saved_items.size()].props[0].value == (2 << 8 | 0) && charged_skills(caster.character.items).empty());
        caster.pmode = -1;
        caster.attack_mon = 0;                                    // a held attack from the entry: stops with it
        caster.attack_charge = ChargedSkill{ 9001, fire_bolt, 4, 1, 2 };
        world.apply(cmd::UseSkill{ fire_bolt, aim_x, aim_y, -1, false, 9001 }, cast_ms);
        assert(caster.item_charge.item == -1 && world.fight.skill_level(fire_bolt) == 0);
        assert(caster.attack_mon == -1 && caster.attack_charge.item == -1);
        caster.character.items = saved_items;
    }

    // Throw (docs/research/re/throw.md): every class keeps it at level 1
    // (FUN_00647ee0 -> FUN_00647110); the weapon is a separate gate
    // (FUN_00647640: a throwable in hand, or stat 125). Without it the skill
    // is refused (status 2): no swing, the class's impossible_1 (0x711ddc
    // reason 0x13, the class table's +8: amazon 0xb89), once per 75 frames.
    if (const auto throw_id = data->skills.by_name.find("Throw"); throw_id != data->skills.by_name.end()) {
        namespace loc = d2d::d2s::item_location;
        namespace body = d2d::d2s::body_location;
        auto& thrower = *world.actor;
        const std::vector<d2d::d2s::Item> saved_items = thrower.character.items;   // kept to put back
        const int skill = throw_id->second;
        std::erase_if(thrower.character.items, [](const d2d::d2s::Item& item) { return item.location == loc::kEquipped && (item.slot == body::kRightArm || item.slot == body::kLeftArm); });
        assert(skill_base_level(*data, thrower.character, skill) == 1 && skill_refused(*data, thrower.character, skill));
        d2d::d2s::Item axe;
        axe.code = "hax"; axe.location = loc::kEquipped; axe.slot = body::kRightArm; axe.id = 9101; axe.wielded = true;
        thrower.character.items.push_back(axe);
        assert(skill_refused(*data, thrower.character, skill));                        // a weapon, not a throwable
        thrower.character.items.back().props = { { .stat = 125, .value = 1 } };
        assert(!skill_refused(*data, thrower.character, skill));                       // stat 125 lets it throw
        d2d::d2s::Item javelins;
        javelins.code = "jav"; javelins.location = loc::kEquipped; javelins.slot = body::kLeftArm; javelins.id = 9102; javelins.quantity = 5; javelins.wielded = true;
        thrower.character.items.back() = javelins;
        assert(skill_base_level(*data, thrower.character, skill) == 1 && !skill_refused(*data, thrower.character, skill));
        thrower.character.items.back().flags |= 0x100u;                                // a spent magic stack, broken in hand (FUN_0062a4e0)
        assert(skill_refused(*data, thrower.character, skill));
        d2d::d2s::Item shield;
        shield.code = "buc"; shield.location = loc::kEquipped; shield.slot = body::kLeftArm; shield.id = 9103;
        shield.props = { { .stat = 125, .value = 1 } };
        thrower.character.items.back() = shield;
        assert(skill_refused(*data, thrower.character, skill));                        // stat 125 on a non-weapon (FUN_0063c9b0 wants weap)
        thrower.character.items.pop_back();                                            // the last one's gone: a held Throw stops
        const std::uint32_t throw_ms = 30 * kTickMs;
        thrower.pmode = -1;
        thrower.attack_mon = 0;
        thrower.attack_skill = skill;
        world.cues.due.clear();
        assert(Fight::spot_skill(*data->skills.get(skill)));                           // a held Throw goes engage -> cast_missile
        assert(!world.fight.cast_missile(skill, thrower.player.x + 2, thrower.player.y, throw_ms) && thrower.attack_mon == -1 && thrower.pmode == -1);
        static constexpr std::array<const char*, 7> kClass{ "amazon", "sorceress", "necromancer", "paladin", "barbarian", "druid", "assassin" };
        const auto voice = data->sound_index.find(std::format("{}_impossible_1", kClass[std::size_t(std::clamp(thrower.character.character_class, 0, 6))]));
        assert(voice != data->sound_index.end() && world.cues.due.size() == 1 && world.cues.due[0].sound == voice->second);
        thrower.attack_mon = 0;
        assert(!world.fight.cast_missile(skill, thrower.player.x + 2, thrower.player.y, throw_ms + 40) && world.cues.due.size() == 2);
        // The client skips the same class line within 75 frames of the last one played (FUN_004cb9c0);
        // one the hush dropped never became the last.
        Cues client{ &*data };
        assert(world.cues.due[0].hush == Cues::kClassLine && !client.repeat_line(world.cues.due[0], throw_ms));
        assert(client.repeat_line(world.cues.due[1], throw_ms + 75 * 40 - 1) && !client.repeat_line(world.cues.due[1], throw_ms + 75 * 40));
        assert(!client.repeat_line({ .sound = voice->second, .hush = Cues::kHush }, throw_ms + 75 * 40 + 1));
        world.cues.due.resize(1);
        world.display_swing(skill, thrower.player.x + 2, thrower.player.y, throw_ms + 80);   // the host's swing, for show: shown
        assert(thrower.pmode >= 0 && std::ranges::count(world.cues.due, voice->second, &Cues::Cue::sound) == 1);
        thrower.pmode = -1;
        thrower.character.items.push_back(javelins);                                   // javelins back: it throws
        assert(world.fight.cast_missile(skill, thrower.player.x + 2, thrower.player.y, throw_ms + 120) && thrower.pmode >= 0);
        thrower.pmode = -1;
        {   // A dual-wielder (FUN_006235a0): Throw takes the first usable weapon
            // in hand, right then left (FUN_0063c9b0), when it's the wielded
            // one (inventory +0x1c), else the other hand's (FUN_00643d60).
            const auto cls_before = thrower.character.header.cls;
            thrower.character.header.cls = d2d::d2s::kBarbarian;
            auto right_axe = axe;
            right_axe.props.clear();
            thrower.character.items.push_back(right_axe);
            auto& left = thrower.character.items[thrower.character.items.size() - 2];
            auto& right = thrower.character.items.back();
            assert(left.code == "jav" && right.code == "hax");
            left.wielded = false; right.wielded = true;
            assert(skill_refused(*data, thrower.character, skill));                    // the wielded axe isn't a throwable
            left.wielded = true; right.wielded = false;
            assert(!skill_refused(*data, thrower.character, skill));                   // the axe isn't wielded: the javelins
            thrower.character.items.pop_back();
            thrower.character.header.cls = cls_before;
        }
        if (data->patched) assert(data->sound_index.at("amazon_impossible_1") == 0xb89);
        // Utrans 255 (necroskeleton) on a monster that isn't a pet: 0 (FUN_004791b0, 0x46665c).
        Monster skeleton;
        skeleton.npc.utrans = { 255, 255, 255 };
        assert(world.monster_colour(skeleton) == 0);
        // A swing rolls its mode's elements under 100 % on the unit's seed
        // (FUN_005a4f50, 0x5a5223); 100 % takes no roll; the rest stay out.
        {
            Monster swinger;
            swinger.stats.elements[0] = { 0, 100, 1, 2, 0, "A1" };
            swinger.stats.elements[1] = { 1, 50, 1, 2, 0, "A1" };
            swinger.stats.elements[2] = { 2, 50, 1, 2, 0, "A2" };
            swinger.seed = d2d::rules::Rng{ 99 };
            auto expected = swinger.seed;
            const bool second_in = expected(100) < 50;
            set_mode(*data, swinger, "A1", throw_ms);
            assert(swinger.seed.low == expected.low && swinger.element_on[0] && swinger.element_on[1] == second_in && !swinger.element_on[2]);
            const auto swung = swinger.swing_stats();
            assert(swung.elements[0].pct == 100 && (swung.elements[1].type < 0) == !second_in && swung.elements[2].pct == 50);
            // Spectral Hit's element is chosen after the roll: it's on for the swing.
            swinger.boss = d2d::rules::Boss::unique; swinger.mods = { d2d::rules::umod::spectralhit };
            set_mode(*data, swinger, "S1", throw_ms);
            auto spectral = swinger.seed;
            spectral.next();                                     // its element's pick on the unit's own seed (FUN_005a3040)
            attack_starts(*data, swinger, "S1");
            assert(swinger.swing_stats().elements[2].type >= 0 && swinger.swing_stats().elements[2].mode == "S1");
            assert(swinger.seed.low == spectral.low && swinger.seed.high == spectral.high);
        }
        // The weapon switch keeps the current skill when the other set's
        // can't be used (FUN_005616a0 -> FUN_00620190: the skill list's +8).
        {
            auto& header = world.actor->character.header;
            const bool expansion = world.actor->character.expansion;
            const auto left = header.left_skill, left_swap = header.left_swap;
            const auto throw_skill = std::uint32_t(data->skills.by_name.at("Throw")), fire_bolt = std::uint32_t(data->skills.by_name.at("Fire Bolt"));
            world.actor->character.expansion = true;
            header.left_skill = throw_skill; header.left_swap = fire_bolt;
            world.apply(cmd::SwapWeapons{}, throw_ms);
            assert(world.actor->character.character_class == 1 || header.left_skill == throw_skill);
            world.apply(cmd::SwapWeapons{}, throw_ms);
            world.actor->character.expansion = expansion; header.left_skill = left; header.left_swap = left_swap;
        }
        // Taking a corpse (FUN_00562f30): a bow doesn't go on beside a
        // worn shield (FUN_0055f2d0) but into the inventory; a free hand takes it.
        {
            const std::vector<d2d::d2s::Item> kept_items = world.actor->character.items;   // kept to put back
            const auto kept_str = world.actor->character.stats.values[d2d::d2s::kStr], kept_dex = world.actor->character.stats.values[d2d::d2s::kDex];
            auto& items = world.actor->character.items;
            std::erase_if(items, [](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kEquipped; });
            items.push_back({ .code = "buc", .location = d2d::d2s::item_location::kEquipped, .slot = d2d::d2s::body_location::kLeftArm, .identified = true });
            const d2d::d2s::Item sword{ .code = "sbw", .location = d2d::d2s::item_location::kEquipped, .slot = d2d::d2s::body_location::kRightArm, .identified = true };
            world.actor->corpses.push_back({ .level = world.level, .items = { sword } });
            world.actor->character.stats.values[d2d::d2s::kStr] = world.actor->character.stats.values[d2d::d2s::kDex] = 200;
            world.take_corpse_items(world.actor->corpses.size() - 1, throw_ms);
            assert(std::ranges::count_if(items, [](const d2d::d2s::Item& item) { return item.code == "sbw" && item.location == d2d::d2s::item_location::kStored; }) == 1);
            std::erase_if(items, [](const d2d::d2s::Item& item) { return item.code == "sbw" || item.code == "buc"; });
            world.actor->corpses.push_back({ .level = world.level, .items = { sword } });
            world.take_corpse_items(world.actor->corpses.size() - 1, throw_ms);
            assert(std::ranges::count_if(items, [](const d2d::d2s::Item& item) { return item.code == "sbw" && item.location == d2d::d2s::item_location::kEquipped; }) == 1);
            items = kept_items;
            world.actor->character.stats.values[d2d::d2s::kStr] = kept_str; world.actor->character.stats.values[d2d::d2s::kDex] = kept_dex;
        }
        thrower.attack_skill = 0;
        thrower.character.items = saved_items;
    }

    // A healer's / well's cure (FUN_00578d30 / FUN_00585720): poison and the
    // curses go, chill stays; a thawing potion's takes the chill.
    auto& fight = world.fight;
    auto& hero = *world.actor;
    // Jab (cltdofunc 16, FUN_004f4590): the client's do runs on each event
    // frame and plays dosound a on the event-3 ones of the sequence.
    {
        const auto* jab = data->skills.get(10);
        assert(jab && jab->clt_do_func == 16 && jab->do_sound_a == data->sound_index.at("weapon_1ht_1") && jab->do_sound_b == data->sound_index.at("weapon_2ht_1"));
        const int barbarian = hero.character.character_class;
        const std::optional<std::array<std::uint8_t, 32>> look = hero.character.appearance;   // kept to put back
        hero.character.character_class = d2d::d2s::kAmazon;      // her starting javelin: 1ht, which has Jab's sequence
        hero.character.appearance.reset();
        const std::vector<d2d::d2s::Item> kept_items = hero.character.items;   // kept to put back; without a spear Jab swings Attack (FUN_004610c0)
        std::erase_if(hero.character.items, [](const d2d::d2s::Item& item) { return item.location == d2d::d2s::item_location::kEquipped && item.slot == d2d::d2s::body_location::kRightArm; });
        hero.character.items.push_back({ .code = "jav", .location = d2d::d2s::item_location::kEquipped, .slot = d2d::d2s::body_location::kRightArm, .identified = true, .quantity = 5 });
        auto levels = std::move(fight.skill_level);
        const int attack = hero.attack_skill;
        const auto mana = hero.character.stats.values[d2d::d2s::kMana];
        fight.skill_level = [](int) { return 1; };
        hero.attack_skill = 10;
        hero.character.stats.values[d2d::d2s::kMana] = 100 << 8;
        world.cues.due.clear();
        assert(fight.start_swing(2000 * kTickMs) && hero.swing_skill == 10);
        assert(hero.seq.size() == d2d::rules::sequence(1, "1ht").size());
        // SQ (0x12) plays no swing (FUN_004cc5b0): only Jab's start, its stsoundclass (amazon_jab).
        assert(world.cues.due.size() == 1 && world.cues.due[0].sound == jab->st_sound_class);
        world.cues.due.clear();
        const auto sound_frames = std::ranges::count(hero.seq, 3, &d2d::rules::SeqFrame::event);
        assert(sound_frames == 3);
        fight.strike(2000 * kTickMs + std::uint32_t(hero.seq.size()) * hero.seq_frame_ms);
        assert(std::ranges::count(world.cues.due, jab->do_sound_a, &Cues::Cue::sound) == sound_frames);
        fight.strike(2000 * kTickMs + std::uint32_t(hero.seq.size()) * hero.seq_frame_ms);   // once each
        assert(std::ranges::count(world.cues.due, jab->do_sound_a, &Cues::Cue::sound) == sound_frames);
        hero.character.character_class = barbarian;
        hero.character.appearance = look;
        hero.character.items = kept_items;
        fight.skill_level = std::move(levels);
        hero.attack_skill = attack;
        hero.character.stats.values[d2d::d2s::kMana] = mana;
        hero.swing_skill = 0;
        hero.seq = {};
        hero.smove = {};
        hero.pmode = -1;
        world.cues.due.clear();
        std::printf("OK: Jab's dosound a on its %td event-3 frames\n", sound_frames);
    }
    // A monster's Jab: ai.cpp counts its MonSeq's event-3 rows (only Duriel's
    // has them), monster_sounds plays dosound b once each, none once dead.
    // Its sequence is the one in Jab's MonStats slot (seq_durieljab: 2 rows).
    {
        const auto* jab = data->skills.get(10);
        const int row = int(data->mon_bin[std::size_t(d2d::rules::monster_ids::kDuriel)]);
        const auto& duriel_type = data->monsters.types[std::size_t(row)];
        const auto is_jab = [&](const std::string& name) { const auto found = data->skills.by_name.find(name); return found != data->skills.by_name.end() && found->second == 10; };
        const auto jab_slot = std::size_t(std::ranges::find_if(duriel_type.skill, is_jab) - duriel_type.skill.begin());
        assert(jab_slot < duriel_type.skill.size() && data->mon_seqs.contains(duriel_type.sk_mode[jab_slot]));
        const auto sound_rows = std::ranges::count(data->mon_seqs.at(duriel_type.sk_mode[jab_slot]), 3, &GameData::MonSeqFrame::event);
        assert(sound_rows > 0);
        d2d::rules::Rng spawn_rng{ 7 };
        auto duriel = make_monster(*data, row, hero.player.x + 2, hero.player.y, spawn_rng, 0);
        const std::uint32_t start = 3000 * kTickMs;
        set_mode(*data, duriel, "S1", start);                   // Jab's mode (FUN_005db2d0: mode 8)
        duriel.skill = 10;
        std::vector<Foe> foes(1);
        foes[0].alive = false;
        std::vector<Missile> shots;
        const Crowd nobody{};
        monster_update(*data, *world.level, duriel, foes, spawn_rng, start + 60000, 0.04f, nobody, shots);
        assert(duriel.seq_sounds == sound_rows && duriel.seq_sound == jab->do_sound_b);
        duriel.sounded = true;
        duriel.last_mode = duriel.mode;
        world.cues.due.clear();
        fight.monster_sounds(duriel, start + 60000);
        assert(std::ranges::count(world.cues.due, jab->do_sound_b, &Cues::Cue::sound) == sound_rows && duriel.seq_sounds == 0);
        fight.monster_sounds(duriel, start + 60040);            // nothing replays
        assert(std::ranges::count(world.cues.due, jab->do_sound_b, &Cues::Cue::sound) == sound_rows);
        duriel.seq_sounds = 1;                                   // a row on the frame it dies: dropped
        duriel.hit_points = 0;
        fight.monster_sounds(duriel, start + 60080);
        assert(std::ranges::count(world.cues.due, jab->do_sound_b, &Cues::Cue::sound) == sound_rows && duriel.seq_sounds == 0);
        world.cues.due.clear();
        std::printf("OK: Duriel's Jab plays dosound b on its %td event-3 rows\n", sound_rows);
    }
    // A saved character keeps its life and mana on entering a game, exactly
    // (game.exe's FUN_0056b180 -> FUN_0056af80), and starts with full stamina.
    {
        const Character before = hero.character;   // kept to put back
        Character saved = before;
        using namespace d2d::d2s;
        saved.stats.values[kMaxLife] = 91 * 256; saved.stats.values[kLife] = 89 * 256 + 138;   // 89.54
        saved.stats.values[kMaxMana] = 4992;      saved.stats.values[kMana] = 4992;             // 19.5 of 19.5
        saved.stats.values[kMaxStamina] = 102 * 256; saved.stats.values[kStamina] = 50 * 256;
        world.take_character(saved);
        assert(hero.character.stats.values[kLife] == 89 * 256 + 138);
        assert(hero.character.stats.values[kMana] == 4992 && hero.character.stats.values[kMaxMana] == 4992);
        assert(hero.character.stats.values[kStamina] == 102 * 256);
        saved.stats.values[kLife] = 95 * 256; world.take_character(saved);   // above the maximum: kept, as the loader does
        assert(hero.character.stats.values[kLife] == 95 * 256);
        hero.character = before;
        std::printf("OK: a save's life and mana are kept on entering a game\n");
    }
    const auto poisoned = [&] { return std::ranges::any_of(hero.regen, &Fight::Regen::poison); };
    hero.regen.push_back({ -1.0, 0, 1000 * kTickMs, true });
    // A monster's curse on the player is a self state's aurastats: Weaken's
    // damagepercent -33 (par5) comes off the damage %, Amplify Damage's -100 off DR.
    fight.update_fighters(26 * kTickMs);
    const d2d::rules::Fighter uncursed = hero.player_combat;   // kept to compare with the cursed one
    hero.curses[0] = { 72, 1, 1000 * kTickMs };
    fight.update_fighters(26 * kTickMs);
    assert(hero.player_combat.phys_pct == uncursed.phys_pct - 33);
    hero.curses[0] = { 66, 1, 1000 * kTickMs };
    fight.update_fighters(26 * kTickMs);
    assert(hero.player_combat.dr_pct == uncursed.dr_pct - 100 && hero.player_combat.phys_pct == uncursed.phys_pct);
    // Max mana % (item_maxmana_percent 77, op 11): a share of the own maximum
    // plus the items' flat +mana, not of energy's (op 8).
    {
        auto items = std::move(hero.character.items);
        d2d::d2s::Item charm;
        charm.code = "cm1"; charm.panel = 1; charm.identified = true; charm.props = { { d2d::d2s::kMaxMana, 0, 100 }, { d2d::d2s::kEne, 0, 10 }, { d2d::d2s::kMaxManaPercent, 0, 50 } };
        hero.character.items.clear();
        hero.character.items.push_back(std::move(charm));
        fight.update_fighters(26 * kTickMs);
        const std::int64_t own = fight.own_stats().values[d2d::d2s::kMaxMana], flat = own + 100 * 256;
        const auto& gains = data->class_gains[std::size_t(hero.character.header.cls % 7)];
        const std::int64_t energy = 10LL * gains.mana_per_energy / 4 * 256;
        assert(hero.character.stats.values[d2d::d2s::kMaxMana] == flat + flat * 50 / 100 + energy);
        // The next game takes the saved (own) stats: the gear's share comes
        // back, and the save after doesn't lose it.
        {
            auto next_game = hero.character;
            next_game.stats = fight.own_stats();
            world.take_character(next_game);
            fight.update_fighters(26 * kTickMs);
            assert(hero.character.stats.values[d2d::d2s::kMaxMana] == flat + flat * 50 / 100 + energy);
            assert(fight.own_stats().values[d2d::d2s::kMaxMana] == own);
        }
        // Battle Orders' % (a state's 77) adds to the items': one % of the
        // same raw maximum, mana up with it.
        const auto mana = hero.character.stats.values[d2d::d2s::kMana];
        hero.boost = { 0, { { d2d::d2s::kMaxManaPercent, 20 } }, 1000 * kTickMs };
        fight.update_fighters(26 * kTickMs);
        assert(hero.character.stats.values[d2d::d2s::kMaxMana] == flat + flat * 70 / 100 + energy);
        assert(hero.character.stats.values[d2d::d2s::kMana] == std::min(mana + (flat * 70 / 100 - flat * 50 / 100), flat + flat * 70 / 100 + energy));
        hero.boost = {};
        hero.character.items = std::move(items);
        fight.update_fighters(26 * kTickMs);
        assert(hero.character.stats.values[d2d::d2s::kMaxMana] == own);
    }
    hero.chilled = 1000 * kTickMs;
    assert(fight.cure(26 * kTickMs, false) && !poisoned() && hero.curses[0].until == 0 && fight.chill_rate(26 * kTickMs) == -50);
    fight.update_fighters(26 * kTickMs);
    assert(!fight.cure(26 * kTickMs, false));
    hero.regen.push_back({ -1.0, 0, 1000 * kTickMs, true });
    fight.potion("yps", 26 * kTickMs);
    fight.potion("wms", 26 * kTickMs);
    assert(!poisoned() && fight.chill_rate(26 * kTickMs) == 0);

    // The Town Portal reads run in their own world, in the Blood Moor, before the patch-only
    // checks below: they need no D2_PATCH_INSTALLER and are not skipped without it.
    {
        const auto* field = data->level(d2d::rules::level_ids::kBloodMoor);
        assert(field && !field->walk.empty());
        World portal_world(&*data, -1, -1);
        portal_world.enter(character);
        const auto [here_x, here_y] = field->nearest_free(float(field->ds1.width()) / 2, float(field->ds1.height()) / 2);
        portal_world.level = field;
        std::tie(portal_world.actor->player.x, portal_world.actor->player.y) = std::pair{ here_x, here_y };
        portal_world.tick({}, 4590 * kTickMs, 4589 * kTickMs);   // a level's first tick fills in its rooms' walk flags
        {   // A Town Portal read from the pack with an item in hand (FUN_0055e170's
            // FUN_0063c1e0): nothing, the charge kept (tools/emu/tome_use.py).
            auto& reader = *portal_world.actor;
            d2d::d2s::Item tome{ .code = "tbk", .location = d2d::d2s::item_location::kStored, .panel = d2d::d2s::item_panel::kInventory, .quantity = 2 };
            tome.id = 9100;
            reader.character.items.push_back(tome);
            reader.held = d2d::d2s::Item{ .code = "hp1" };
            portal_world.apply(cmd::UseItem{ 9100 }, 4600 * kTickMs);
            assert(reader.pmode == -1 && std::ranges::find(reader.character.items, 9100, &d2d::d2s::Item::id)->quantity == 2);
            reader.held.reset();
            std::erase_if(reader.character.items, [](const d2d::d2s::Item& item) { return item.id == 9100; });
            std::printf("OK: a Town Portal read with an item in hand does nothing\n");
        }
        {   // A Town Portal read from the pack (C->S 0x20: FUN_0055e170 -> FUN_005be290)
            // opens on the use's tick, in a get-hit too, no cast; the next read
            // replaces the pair; the charge goes only with a portal; an empty tome
            // or a dead reader: nothing (tools/emu/tome_use.py for every case).
            auto& reader = *portal_world.actor;
            d2d::d2s::Item tome{ .code = "tbk", .location = d2d::d2s::item_location::kStored, .panel = d2d::d2s::item_panel::kInventory, .quantity = 2 };
            tome.id = 9100;
            reader.character.items.push_back(tome);
            const auto charges = [&] { return std::ranges::find(reader.character.items, 9100, &d2d::d2s::Item::id)->quantity; };
            const auto& pair = portal_world.portal[reader.portal_pair];
            reader.pmode = kModeGH;
            reader.player.mode_ms = 4600 * kTickMs;
            portal_world.apply(cmd::UseItem{ 9100 }, 4600 * kTickMs);
            assert(pair.level == field && pair.born == 4600 * kTickMs && portal_world.portal[reader.portal_pair + 1].level == &data->town);
            assert(reader.pmode == kModeGH && charges() == 1);
            reader.pmode = -1;
            portal_world.apply(cmd::UseItem{ 9100 }, 4601 * kTickMs);
            assert(pair.born == 4601 * kTickMs && charges() == 0 && reader.pmode == -1);
            portal_world.apply(cmd::UseItem{ 9100 }, 4602 * kTickMs);
            std::ranges::find(reader.character.items, 9100, &d2d::d2s::Item::id)->quantity = 1;
            reader.pmode = kModeDT;
            portal_world.apply(cmd::UseItem{ 9100 }, 4603 * kTickMs);
            assert(pair.born == 4601 * kTickMs && charges() == 1);
            reader.pmode = -1;
            std::erase_if(reader.character.items, [](const d2d::d2s::Item& item) { return item.id == 9100; });
            portal_world.portal[reader.portal_pair] = portal_world.portal[reader.portal_pair + 1] = {};
            std::printf("OK: a Town Portal read from the pack opens at once, in a get-hit too\n");
        }
    }

    // Tristram Cain (FUN_00593290 -> FUN_005e7880): the Gibbet opened, he
    // comes out, walks off, opens his portal, walks back in: camp Cain due.
    // (The 1.14d tables: the CD's leave Tristram's presets unplaced.)
    if (!patch) return 0;
    const auto* tristram = data->level(d2d::rules::CainQuest::kTristram);
    d2d::game::populate_level(*data, world.fight.spawning, *tristram);   // its rooms up: the Gibbet made
    const auto gibbet = std::ranges::find(tristram->npcs, 10, &Npc::operate_fn);
    const auto cain_npc = std::ranges::find(tristram->npcs, d2d::rules::monster_ids::kCain, &Npc::hc_idx);
    assert(gibbet != tristram->npcs.end() && cain_npc != tristram->npcs.end());
    const auto cain_index = std::size_t(cain_npc - tristram->npcs.begin());
    const auto* camp = world.level;
    world.level = tristram;
    std::tie(world.actor->player.x, world.actor->player.y) = tristram->nearest_free(gibbet->x + 2, gibbet->y + 2);
    world.swap_npcs(camp);
    assert(world.npc_states[cain_index].hidden);
    world.operate(int(gibbet - tristram->npcs.begin()), 26 * kTickMs);
    assert(world.cain_walk.npc == int(cain_index) && !world.cain.camp_due);
    float cain_moved = 0;
    for (std::uint32_t tick = 27; tick < 27 + 750 && !world.cain.camp_due; ++tick) {
        world.tick({}, tick * kTickMs, (tick - 1) * kTickMs);
        const auto& cain_state = world.npc_states[cain_index];
        if (!cain_state.hidden) cain_moved = std::max(cain_moved, std::hypot(cain_state.x - cain_npc->x, cain_state.y - cain_npc->y));
    }
    assert(world.cain.camp_due && world.cain_walk.npc < 0 && world.npc_states[cain_index].hidden && cain_moved > 0.3f);
    // His portal (object 189, FUN_005943b0) at the subtile he first stood
    // on (FUN_005944b0: the Gibbet's x + 3, y + 3), drawn as a town portal.
    const int spot_x = int(std::floor(cain_npc->x * 5)), spot_y = int(std::floor(cain_npc->y * 5));
    assert(spot_x == int(std::floor(gibbet->x * 5)) + 3 && spot_y == int(std::floor(gibbet->y * 5)) + 3);
    assert(world.cain_portal.level == tristram && world.cain_portal.x == (float(spot_x) + 0.5f) / 5 && world.cain_portal.y == (float(spot_y) + 0.5f) / 5);
    const auto cain_view = world.view();
    assert(std::ranges::count_if(cain_view.portals, [&](const auto& shown) { return shown.which == int(d2d::game::World::kGamePortals) && shown.x == world.cain_portal.x && shown.y == world.cain_portal.y; }) == 1);
    std::printf("OK: Tristram Cain walked %.2f cells and took his portal at subtile (%d, %d)\n", cain_moved, spot_x, spot_y);
    // A spot no room near his holds (FUN_00463740 null): it moves on 3 and
    // no portal opens; he steps in at once, his own spot the target.
    world.cain_portal = {};
    world.npc_states[cain_index].hidden = false;
    world.cain_walk = { .npc = int(cain_index), .stage = 1, .tries = 6, .x = spot_x, .y = spot_y, .spot_x = spot_x + 400, .spot_y = spot_y + 400 };
    for (std::uint32_t tick = 800; tick < 800 + 60 && world.cain_walk.npc >= 0; ++tick) world.tick({}, tick * kTickMs, (tick - 1) * kTickMs);
    assert(world.cain_walk.npc < 0 && world.cain_walk.stage == 3 && world.cain_walk.spot_x == spot_x + 403 && world.cain_walk.spot_y == spot_y + 403 && !world.cain_portal.level);
    std::printf("OK: a spot with no room moves on 3 and opens no portal\n");
    // A second Cain unit, the spot noted already (FUN_005944b0 returns 0): FUN_005944f0, then stat 6 = 0 and mode 0xc
    // (DD) at his spot (FUN_005e77a0), undone to NU by the same think's idle (FUN_005de080): he stands, lifeless, and
    // walks on from the noted spot (tools/emu/quest_cain_first_think.py).
    world.npc_states[cain_index].hidden = false;
    world.npc_states[cain_index].mode = {};
    world.cain_walk = { .npc = int(cain_index) };
    world.tick({}, 900 * kTickMs, 899 * kTickMs);
    assert(world.cain_walk.npc == int(cain_index) && world.cain_walk.lifeless && world.cain_walk.stage == 1);
    assert(world.npc_states[cain_index].mode != "DD" && !world.npc_states[cain_index].hidden);
    std::printf("OK: a second Cain with the spot noted loses his life and stands again\n");

    // Hover text (FUN_0048dd90), top line first, for a level 1 Amazon:
    // a plain short sword and cap.
    if (patch) {
        const d2d::rules::Wearer amazon{ 0, 20, 25, 1 };
        auto text = [&](const d2d::d2s::Item& item, const d2d::rules::Wearer* wearer) {
            std::string joined;
            for (const auto& line : item_lines(*data, item, 1, wearer)) joined += line.text + "|";
            return joined;
        };
        d2d::d2s::Item sword{ .code = "ssd" };
        sword.identified = true; sword.quality = 2; sword.durability = sword.max_durability = 24;
        d2d::d2s::Item cap{ .code = "cap" };
        cap.identified = true; cap.quality = 2; cap.defense = 3; cap.durability = cap.max_durability = 12;
        assert(text(sword, &amazon) == "Short Sword|One-Hand Damage: 2 to 7|Durability: 24 of 24|Sword Class - Fast Attack Speed|");
        assert(text(sword, nullptr) == "Short Sword|One-Hand Damage: 2 to 7|Durability: 24 of 24|");   // no player: no speed line
        assert(text(cap, &amazon) == "Cap|Defense: 3|Durability: 12 of 12|");
        // +50% defense: the number blue after "Defense: ".
        cap.props.push_back({ .stat = 16, .value = 50 });
        const auto cap_lines = item_lines(*data, cap, 1, &amazon);
        assert(cap_lines[1].text == "Defense: " + d2d::tbl::colour_code(kTextBlue) + "4" && cap_lines[1].colour == kTextWhite);
        std::printf("OK: hover text of a short sword and a cap\n");
        // Holy Shield (FUN_00485be0 / FUN_00485d40): skill 0x75's dm56 on a
        // shield's block, and its MinDam..MaxDam on smite. Boots stay put.
        const auto holy = data->skills.by_name.find("Holy Shield");
        assert(holy != data->skills.by_name.end() && holy->second == 0x75);
        const auto* holy_skill = data->skills.get(0x75);
        assert(holy_skill);
        const int added_block = d2d::rules::calc_dm(holy_skill->par[4], holy_skill->par[5], 6);
        const int added_min = d2d::rules::skill_phys(data->skills, *holy_skill, {}, 6, false) >> 8;
        const int added_max = d2d::rules::skill_phys(data->skills, *holy_skill, {}, 6, true) >> 8;
        assert(added_block > 0 && added_max >= added_min);
        d2d::rules::Wearer paladin{ d2d::d2s::kPaladin, 30, 20, 30 };
        d2d::d2s::Item buckler{ .code = "buc" };
        buckler.identified = true;
        auto line_starting = [&](const d2d::rules::Wearer& who, std::string_view prefix) -> std::string {
            for (const auto& hover_line : item_lines(*data, buckler, who.lvl, &who))
                if (hover_line.text.starts_with(prefix)) return hover_line.text;
            return std::string{};
        };
        const auto block_plain = line_starting(paladin, "Chance to Block:");
        const auto smite_plain = line_starting(paladin, "Smite Damage:");
        assert(!block_plain.empty() && !smite_plain.empty());
        paladin.holy_shield = 6;
        const auto block_up = line_starting(paladin, "Chance to Block:");
        const auto smite_up = line_starting(paladin, "Smite Damage:");
        const auto& base = data->rules.item_base.at("buc");
        const int column = base.block + data->class_gains[std::size_t(d2d::d2s::kPaladin)].block;
        const int capped = std::min(column + added_block, 75);
        assert(block_plain.ends_with(std::to_string(std::min(column, 75)) + "%"));
        assert(block_up.ends_with(std::to_string(capped) + "%") && block_up != block_plain);
        assert(smite_plain.ends_with(std::to_string(base.mindam) + " to " + std::to_string(base.maxdam)));
        assert(smite_up.ends_with(std::to_string(base.mindam + added_min) + " to " + std::to_string(base.maxdam + added_max)));
        std::string boots_code;
        for (const auto& [code, info] : data->rules.item_info)
            if (d2d::rules::type_is(data->rules, info.type, "boot") && data->rules.item_base.contains(code)) { boots_code = code; break; }
        assert(!boots_code.empty());
        d2d::d2s::Item boots{ .code = boots_code };
        boots.identified = true;
        d2d::rules::Wearer assassin{ d2d::d2s::kAssassin, 20, 20, 30 };
        auto kick_of = [&](const d2d::rules::Wearer& who) -> std::string {
            for (const auto& hover_line : item_lines(*data, boots, who.lvl, &who))
                if (hover_line.text.starts_with("Kick Damage:")) return hover_line.text;
            return std::string{};
        };
        const auto kick_plain = kick_of(assassin);
        assassin.holy_shield = 6;
        assert(!kick_plain.empty() && kick_of(assassin) == kick_plain);
        std::printf("OK: Holy Shield adds block and smite, not kick\n");
    }

    // A Blood Moor shrine (FUN_00583c70): stamina (row 14) fills stamina,
    // its message overhead, its sound; a resist (row 8) ends it (one
    // shrine state: stamina filled again, FUN_00583a40) for 3600 frames.
    const auto* moor = data->level(2);
    d2d::game::populate_level(*data, world.fight.spawning, *moor);
    const auto shrine = std::ranges::find(moor->npcs, 2, &Npc::operate_fn);
    assert(shrine != moor->npcs.end());
    const auto shrine_index = int(shrine - moor->npcs.begin());
    world.level = moor;
    world.fight.enter(moor);                                     // out of the camp's own list, as a level change does
    world.swap_npcs(tristram);
    auto& stats = world.actor->character.stats.values;
    stats[d2d::d2s::kStamina] = 0;
    world.cues.due.clear();
    world.operate(shrine_index, 900 * kTickMs, 14);
    assert(stats[d2d::d2s::kStamina] == stats[d2d::d2s::kMaxStamina] && world.shrine_code(world.actor->boost.shrine) == 14);
    assert(std::ranges::count(world.cues.due, data->sound_index.at("shrine_recharge"), &Cues::Cue::sound) == 1);
    world.tick({}, 901 * kTickMs, 900 * kTickMs);
    assert(world.npc_states[std::size_t(shrine_index)].says == 3683 + shrine->shrine && world.view().boost_code == 14);
    // OP from its use, then ON at the earlier client counter or shrine server event.
    assert(world.npc_states[std::size_t(shrine_index)].mode == "OP" && world.npc_states[std::size_t(shrine_index)].mode_ms == 900 * kTickMs);
    assert(shrine->loop_from[1] == 0 && shrine->frame_delta[1] > 0);
    const int op_rate = object_frame_delta(*shrine, 1);   // as the client draws OP
    const int client_ticks = ((shrine->frames[1] - 1) * 256 + op_rate - 1) / op_rate;
    const int on_ticks = shrine->mode2 ? std::min(client_ticks, int(shrine->op_frames) + 1) : client_ticks;
    const std::uint32_t on_ms = (900 + std::uint32_t(on_ticks)) * kTickMs;
    world.tick({}, on_ms - kTickMs, 901 * kTickMs);
    assert(world.npc_states[std::size_t(shrine_index)].mode == "OP");
    world.tick({}, on_ms, on_ms - kTickMs);
    assert(world.npc_states[std::size_t(shrine_index)].mode == "ON" && world.npc_states[std::size_t(shrine_index)].mode_ms == on_ms);
    const int fire = world.actor->player_combat.res[0];
    stats[d2d::d2s::kStamina] = 0;
    world.operate(shrine_index, 902 * kTickMs, 8);
    world.tick({}, 903 * kTickMs, 902 * kTickMs);
    assert(stats[d2d::d2s::kStamina] == stats[d2d::d2s::kMaxStamina] && world.view().boost_code == 8);
    assert(world.actor->player_combat.res[0] == std::min(fire + 75, int(world.actor->character.panel.res_cap[0])) && world.actor->boost.until == (902 + 3600) * kTickMs);
    world.tick({}, (902 + 3600) * kTickMs, (901 + 3600) * kTickMs);
    assert(world.actor->boost.shrine == 0 && world.actor->player_combat.res[0] == fire);
    std::printf("OK: shrines: stamina filled, one state at a time, resist fire for 3600 frames\n");
    {
        // A client-only one-frame OP has no transition deadline: it stays OP,
        // -1 not read as a time.
        Level one_frame_moor = *moor;
        auto& one_frame = one_frame_moor.npcs[std::size_t(shrine_index)];
        one_frame.op_frames = 1;
        one_frame.mode2 = false;
        one_frame.frames[1] = 1;
        one_frame.frame_delta[1] = 0;
        world.level = &one_frame_moor;
        world.swap_npcs(moor);
        world.operate(shrine_index, 5000 * kTickMs, 14);
        assert(object_op_ticks(one_frame) == -1);
        world.tick({}, 5001 * kTickMs, 5000 * kTickMs);
        // rooms_up at the end of tick may rebuild the level's NPC vector.
        assert(world.npc_states[std::size_t(shrine_index)].mode == "OP");
        world.level = moor;
        world.swap_npcs(&one_frame_moor);
        world.operated.erase({ &one_frame_moor, shrine_index });
        world.other_npcs.erase(&one_frame_moor);
        world.fight.spawning.levels.erase(&one_frame_moor);     // its rooms' state points at this copy: gone with it
    }
    {   // A converted monster is no target: game.exe's cursor drops a unit the player can't
        // interact with (HitTestScreen: CanInteractWith is !IsAllyOf), so an attack names it only
        // through devctl or the net; World turns that away too and the hero stays put.
        auto& attacker = *world.actor;
        using MonType = decltype(data->monsters.types)::value_type;
        const auto zombie = std::ranges::find(data->monsters.types, std::string_view("zombie1"), &MonType::id);
        assert(zombie != data->monsters.types.end() && !zombie->interact);
        // Conversion's own state on it: each tick's Fight::monster_states makes it align 2 from that.
        const int conversion = data->skills.by_name.at("Conversion");
        const Monster::SkillState converted{ conversion, 1, 0xffffffffu };
        Monster turned;
        turned.type = int(zombie - data->monsters.types.begin());   // a real one: a tick reads its MonStats row
        turned.id = 0x7ffff0;
        turned.hit_points = 100;
        turned.states = { converted };
        turned.align = 2;
        turned.unit.x = attacker.player.x + 2;
        turned.unit.y = attacker.player.y;
        world.fight.monsters.push_back(turned);
        const auto index = int(world.fight.monsters.size() - 1);
        attacker.attack_mon = -1;
        const std::vector<Order> attack{ { attacker.id, cmd::UseSkill{ 0, turned.unit.x, turned.unit.y, turned.id, true } } };
        world.tick(attack, (4502 + 1) * kTickMs, 4502 * kTickMs);
        assert(attacker.attack_mon == -1 && world.fight.monsters[std::size_t(index)].align == 2);
        {   // the client's View carries its side: no hover name, no pad pick there either
            View shown = world.view();
            shown.monsters = { world.fight.monsters[std::size_t(index)] };
            shown.sounds = { { .when_ms = 9, .sound = 3, .unit = 0x100000007ull, .hush = true } };   // a class line keeps its unit and hush
            ViewEncoder encoder;
            View received;
            assert(apply_view(*data, encode_view(*data, shown, encoder), received));
            assert(received.monsters.size() == 1 && received.monsters[0].align == 2 && received.monsters[0].ally_not_interact(*data, world.level->id));
            assert(received.sounds.size() == 1 && received.sounds[0].unit == 0x100000007ull && received.sounds[0].hush);
        }
        world.fight.monsters[std::size_t(index)].states.clear();    // the same monster, hostile: attacked
        world.fight.monsters[std::size_t(index)].align = 0;
        world.tick(attack, (4502 + 2) * kTickMs, (4502 + 1) * kTickMs);
        assert(attacker.attack_mon == index && attacker.pmode < 0);   // still walking up to it
        // Converted while the button is held: the walk-up drops it, no swing.
        world.fight.monsters[std::size_t(index)].states = { converted };   // as Conversion's hit sets both
        world.fight.monsters[std::size_t(index)].align = 2;
        world.tick({}, (4502 + 3) * kTickMs, (4502 + 2) * kTickMs);
        assert(attacker.attack_mon == -1 && attacker.pmode < 0);
        world.fight.monsters.pop_back();
        // A town NPC is align 2 as well (MonStats Align 1): in town nothing is refused for that;
        // outside town only alSel (cain1) passes one of the player's side (FUN_00465c60).
        const auto akara = std::ranges::find(data->monsters.types, std::string_view("akara"), &MonType::id);
        const auto cain = std::ranges::find(data->monsters.types, std::string_view("cain1"), &MonType::id);
        assert(akara != data->monsters.types.end() && cain != data->monsters.types.end() && cain->al_sel);
        turned.type = int(akara - data->monsters.types.begin());
        assert(!turned.ally_not_interact(*data, d2d::rules::level_ids::kRogueEncampment));
        assert(turned.ally_not_interact(*data, d2d::rules::level_ids::kBloodMoor));
        turned.type = int(cain - data->monsters.types.begin());
        assert(!turned.ally_not_interact(*data, d2d::rules::level_ids::kBloodMoor));
        // A joined game's host converts with its state (town.cpp net_overlay): Conversion's aura target.
        const auto* conversion_row = data->skills.get(conversion);
        assert(conversion_row && conversion_row->auratarget == "conversion" && std::ranges::contains(data->state_names, std::string("conversion")));
        std::printf("OK: a converted monster isn't attacked\n");
    }

    // A row with no Skill (Meteor's fire): its EDmgSymPerCalc, skill('Inferno'.blvl) * 3, adds
    // that percent to EMin + brackets before HitShift (FUN_0064b100 / FUN_0064b1d0).
    {
        const auto& meteor_fire = data->missiles.at("meteorfire");
        const int inferno = data->skills.by_name.at("Inferno");
        const d2d::rules::CalcEnv none{ [](int) { return 0; }, [](int) { return 0; }, [](int) { return 0; }, 1, nullptr };
        const d2d::rules::CalcEnv twenty{ [&](int id) { return id == inferno ? 20 : 0; }, [](int) { return 0; }, [](int) { return 0; }, 1, nullptr };
        const int meteor = data->skills.by_name.at("Meteor");   // the skill that cast it
        const auto plain = world.fight.row_damage(meteor_fire, 10, none, meteor), synergy = world.fight.row_damage(meteor_fire, 10, twenty, meteor);
        const int base_lo = plain.elo >> meteor_fire.hitshift, base_hi = plain.ehi >> meteor_fire.hitshift;
        assert(plain.elo > 0 && synergy.elo == (base_lo + base_lo * 60 / 100) << meteor_fire.hitshift && synergy.ehi == (base_hi + base_hi * 60 / 100) << meteor_fire.hitshift);
        std::printf("OK: Meteor's fire takes Inferno's synergy in the fight\n");
        // Its physical too: MinDamage / MaxDamage with brackets and DmgSymPerCalc (FUN_0064b860 -> FUN_0064af20 / FUN_0064aff0).
        assert(plain.phys_lo == missile_phys(*data, meteor_fire, none, meteor, 10, false)
               && plain.phys_hi == std::max(missile_phys(*data, meteor_fire, none, meteor, 10, true), plain.phys_lo));
        // A row with physical columns 2..4, no brackets, Meteor's fire's synergy (60 % at Inferno 20) as its DmgSymPerCalc:
        // (2 + 1) << 8 and (4 + 2) << 8 with it, 2 << 8 and 4 << 8 without.
        auto physical_row = meteor_fire;
        physical_row.min = 2;
        physical_row.max = 4;
        physical_row.min_lev = {};
        physical_row.max_lev = {};
        physical_row.hitshift = 8;
        physical_row.dmg_sym = meteor_fire.edmg_sym;
        const auto bare = world.fight.row_damage(physical_row, 10, none, meteor), boosted = world.fight.row_damage(physical_row, 10, twenty, meteor);
        assert(bare.phys_lo == 512 && bare.phys_hi == 1024 && boosted.phys_lo == 768 && boosted.phys_hi == 1536);

        // Meteor's centre (14) and Immolation Arrow (9) leave fire burning its own row (no fixed
        // damage) for Param3 + (lvl - 1) x Param4 / SHitCalc1 frames (FUN_0059fa30's flag 0x8000).
        const auto burst_fires = [&](const char* row, const char* skill_name, int lvl, bool own_row = true) {
            const auto& skill_row = *data->skills.get(data->skills.by_name.at(skill_name));
            world.fight.pending.clear();
            auto shot = world.fight.launch(data->missiles.at(row), skill_row, lvl, world.actor->player.x + 3, world.actor->player.y, 0, 0, 1, 5000 * kTickMs);
            world.fight.pending.clear();
            world.fight.burst(shot, 5000 * kTickMs);
            std::vector<std::uint32_t> lives;
            for (const auto& flame : world.fight.pending)
                if (flame.info->name == data->missiles.at(row).hit_sub) { assert(!own_row || flame.fixed == -1); lives.push_back((flame.dies - flame.born) / kTickMs); }
            world.fight.pending.clear();
            return lives;
        };
        const auto& meteor_row = *data->skills.get(meteor);
        const auto meteor_fires = burst_fires("meteorcenter", "Meteor", 3);
        assert(!meteor_fires.empty() && std::ranges::all_of(meteor_fires, [&](auto life) { return life == std::uint32_t(meteor_row.par[2] + 2 * meteor_row.par[3]); }));
        const auto immolation_fires = burst_fires("immolationarrow", "Immolation Arrow", 1);
        assert(!immolation_fires.empty() && std::ranges::all_of(immolation_fires, [](auto life) { return life == 100u; }));
        std::printf("OK: Meteor's and Immolation Arrow's fire last their own frames, burning their row\n");
        // Molten Boulder's (47, FUN_005ac550): its fire lasts the burst's radius (sHitPar1, else
        // aurarange); Armageddon's (56, FUN_005acc50): one fire on the spot, its row's length.
        const auto& boulder_row = *data->skills.get(data->skills.by_name.at("Molten Boulder"));
        const int boulder_radius = std::max(d2d::rules::eval_calc(data->skills, boulder_row.aurarange, world.fight.calc_env(), boulder_row.id, 2), 1);
        const auto boulder_fires = burst_fires("moltenboulder", "Molten Boulder", 2, false);
        assert(!boulder_fires.empty() && std::ranges::all_of(boulder_fires, [&](auto life) { return life == std::uint32_t(boulder_radius); }));
        const auto& geddon_fire = data->missiles.at(data->missiles.at("armageddoncontrol").hit_sub);
        const auto geddon_fires = burst_fires("armageddoncontrol", "Armageddon", 1, false);
        assert(geddon_fires.size() == 1 && geddon_fires[0] == std::uint32_t(geddon_fire.range + geddon_fire.lev_range));
        std::printf("OK: Molten Boulder's fire lasts its radius, Armageddon's control lays one fire\n");
    }

    // A chest's trap springs at its event 4, 35 frames after it opened
    // (FUN_00582510 -> FUN_005817a0); its trap monster's first think, two
    // frames on, fires; in act 1 a lightning trap (1) is a firebolt (2).
    const auto missiles_named = [&](std::string_view name) {
        return std::ranges::count_if(world.fight.missiles, [&](const auto& missile) { return missile.info && missile.info->name == name; });
    };
    world.fight.missiles.clear();
    world.arm_trap(1, world.actor->player.x + 1, world.actor->player.y, 1, 4600 * kTickMs);
    world.tick({}, (4600 + 34) * kTickMs, (4600 + 33) * kTickMs);
    assert(world.fight.missiles.empty() && world.traps.size() == 1);
    world.tick({}, (4600 + 35) * kTickMs, (4600 + 34) * kTickMs);
    assert(world.fight.missiles.empty() && world.traps.size() == 1);    // the think, pending
    world.tick({}, (4600 + 37) * kTickMs, (4600 + 36) * kTickMs);
    assert(world.traps.empty() && missiles_named("trapfirebolt") == 1 && missiles_named("chainlightning") == 0);
    std::printf("OK: a chest's trap springs 35 frames on and fires 2 later, lightning a firebolt in act 1\n");

    // The Moldy Tome (FUN_00594e70): its message 127 for the player
    // (S->C 0x27); heard back (cmd::QuestMessage), the Forgotten Tower starts.
    const auto* tower_level = data->level(d2d::rules::level_ids::kStonyField);
    d2d::game::populate_level(*data, world.fight.spawning, *tower_level);
    const auto tome = std::ranges::find(tower_level->npcs, d2d::rules::operate_fn::kMoldyTome, &Npc::operate_fn);
    assert(tome != tower_level->npcs.end());
    const int tome_index = int(tome - tower_level->npcs.begin());
    world.level = tower_level;
    world.swap_npcs(moor);
    world.actor->events.clear();
    world.operate(tome_index, 4700 * kTickMs);
    assert(world.tower.state == 0 && world.actor->events.size() == 1);
    const auto* told = std::get_if<d2d::game::ev::Speech>(&world.actor->events[0]);
    assert(told && told->npc == tome_index && told->string == d2d::rules::TowerQuest::kTome);
    world.apply(d2d::game::cmd::QuestMessage{ tome_index, d2d::rules::TowerQuest::kTome }, 4701 * kTickMs);
    assert(world.tower.state == 2);
    std::printf("OK: the Moldy Tome's message 127, heard, starts the Forgotten Tower\n");

    // Charsi's imbue (FUN_00579d60): every rare it can make survives its
    // save form, which the View carries too (replication.hpp wire::items).
    if (data->item_tables) {
        int checked = 0;
        for (std::uint32_t seed = 0; seed < 500; ++seed) {
            d2d::rules::Rng imbue_rng{ seed };
            d2d::d2s::Item axe;
            axe.code = "hax"; axe.quality = 2; axe.identified = true; axe.ilvl = 8;
            const auto imbued = d2d::rules::imbue_item(data->rules, axe, 8, imbue_rng);
            d2d::d2s::detail::BitWriter writer;
            d2d::d2s::detail::write_item(writer, imbued, *data->item_tables);
            d2d::d2s::detail::Bits bits{ std::span<const std::byte>(writer.out), 0 };
            try {
                const auto back = d2d::d2s::detail::item(bits, *data->item_tables);
                assert(back.code == "hax" && back.quality == 6);
                std::map<std::pair<int, int>, std::int64_t> sent, read;   // what's saved, summed by (stat, param)
                for (const auto& prop : imbued.props)
                    if (prop.stat >= 0 && std::size_t(prop.stat) < data->item_tables->stats.size() && data->item_tables->stats[std::size_t(prop.stat)].save_bits)
                        sent[{ prop.stat, prop.param }] += prop.value;
                for (const auto& prop : back.props) read[{ prop.stat, prop.param }] += prop.value;
                assert(read == sent);
            } catch (const std::exception& error) {
                std::printf("imbue seed %u: %s; props:", seed, error.what());
                for (const auto& prop : imbued.props) std::printf(" %d:%d:%d", prop.stat, prop.param, prop.value);
                std::printf("\n");
                assert(false);
            }
            ++checked;
        }
        std::printf("OK: %d imbued rares round-trip their save form\n", checked);
    }
    // Sets.txt (FUN_00660120): Hsarus' Defense (row 1, 3 pieces) — two worn
    // give its partial thorns 5, all three its full bonuses (lightning 25).
    if (data->rules.set_bonuses.size() > 1 && data->rules.set_bonuses[1].pieces == 3) {
        std::vector<d2d::d2s::Item> worn;
        for (std::size_t row = 0; row < data->rules.sets.size() && worn.size() < 3; ++row)
            if (data->rules.sets[row].set == 1) {
                d2d::d2s::Item piece;
                piece.code = data->rules.sets[row].code; piece.quality = 5; piece.set_id = int(row);
                piece.location = d2d::d2s::item_location::kEquipped; piece.slot = std::uint8_t(d2d::d2s::body_location::kHead + int(worn.size()));
                worn.push_back(std::move(piece));
            }
        auto total = [&](int stat) {
            std::int64_t sum = 0;
            for (const auto& prop : set_props(*data, worn)) if (prop.stat == stat) sum += prop.value;
            return sum;
        };
        assert(total(41) == 25 && total(78) == 5);
        worn.pop_back();
        assert(total(41) == 0 && total(78) == 5);
        worn.pop_back();
        assert(set_props(*data, worn).empty());
        std::printf("OK: Sets.txt partial and full bonuses\n");
    }
    // A waypoint used right after a level change travels: game.exe's 10 s
    // refusal (FUN_0054c5d0) counts from a hostile declaration, which a
    // level change is not. To the current level or an inactive one it stays.
    {
        World traveller(&*data, -1, -1);
        traveller.enter(character);
        const Level* encampment = &data->town;
        const Level* plains = data->level(d2d::rules::level_ids::kColdPlains);
        const auto stone = std::ranges::find(encampment->npcs, d2d::rules::operate_fn::kWaypoint, &Npc::operate_fn);
        assert(plains && plains->ds1.width() > 0 && stone != encampment->npcs.end());
        const int npc = int(stone - encampment->npcs.begin());
        int index = -1;
        for (const auto& act_levels : data->waypoint_levels)
            for (const auto& row : act_levels) if (row.level == d2d::rules::level_ids::kColdPlains) index = row.waypoint;
        traveller.now = 50'000;
        traveller.arrive(encampment, encampment->start.first, encampment->start.second, "a test");
        traveller.apply(cmd::Waypoint{ npc, d2d::rules::level_ids::kColdPlains }, traveller.now);
        assert(traveller.level == encampment);                              // not active yet
        traveller.set_waypoint(index);
        traveller.apply(cmd::Waypoint{ npc, d2d::rules::level_ids::kRogueEncampment }, traveller.now);
        assert(traveller.level == encampment);                              // the level it's on
        traveller.apply(cmd::Waypoint{ npc, d2d::rules::level_ids::kColdPlains }, traveller.now);
        assert(traveller.level == plains);
        std::printf("OK: a waypoint travels at once after a level change, not to its own level or an inactive one\n");
    }
    // Local co-op (docs/design/local-coop.md): a second player joins beside
    // the first and moves on their own orders; each one's View shows the
    // other; a level change takes the party; the Blood Moor's monsters go at
    // whoever is near; the second leaves.
    {
        World coop(&*data, -1, -1);
        coop.enter(character);
        auto second_character = character;
        second_character.name = "Second";
        auto& second = coop.join(second_character);
        assert(coop.players.size() == 2 && second.id == 2 && coop.actor == &coop.lead() && coop.fight.heroes.size() == 2);
        assert(std::hypot(second.player.x - coop.lead().player.x, second.player.y - coop.lead().player.y) < 3);
        {
            ViewEncoder encoder;
            View received;
            assert(apply_view(*data, encode_view(*data, coop.view(), encoder), received));
            assert(received.others.size() == 1 && received.others[0].name == "Second" && received.others[0].id == 2);
        }
        const float lead_x = coop.lead().player.x, lead_y = coop.lead().player.y;
        const auto [goal_x, goal_y] = coop.level->nearest_free(second.player.x + 4, second.player.y);
        const float start_gap = std::hypot(goal_x - second.player.x, goal_y - second.player.y);
        const std::vector<Order> walk{ { second.id, cmd::Move{ goal_x, goal_y, true } } };
        for (std::uint32_t tick = 1; tick <= 50; ++tick) coop.tick(tick == 1 ? std::span<const Order>(walk) : std::span<const Order>{}, tick * kTickMs, (tick - 1) * kTickMs);
        assert(coop.lead().player.x == lead_x && coop.lead().player.y == lead_y);
        assert(std::hypot(goal_x - second.player.x, goal_y - second.player.y) < start_gap / 2);

        const auto* blood_moor = data->level(d2d::rules::level_ids::kBloodMoor);
        coop.arrive(blood_moor, float(blood_moor->ds1.width()) / 2, float(blood_moor->ds1.height()) / 2, "a test");
        assert(coop.level == blood_moor && !blood_moor->unit_blocked(second.player.x, second.player.y));
        assert(std::hypot(second.player.x - coop.lead().player.x, second.player.y - coop.lead().player.y) < 3);
        // The second by a monster, the first 20 cells off: it's the second who's hit.
        std::uint32_t now_ms = 60 * kTickMs;
        for (int warm = 0; warm < 5; ++warm, now_ms += kTickMs) coop.tick({}, now_ms + kTickMs, now_ms);
        const auto prey = std::ranges::find_if(coop.fight.monsters, [&](const Monster& monster) {
            return monster.alive() && !blood_moor->unit_blocked(monster.unit.x + 1, monster.unit.y); });
        assert(prey != coop.fight.monsters.end());
        const int prey_id = prey->id, prey_type = prey->type;
        std::tie(second.player.x, second.player.y) = blood_moor->nearest_free(prey->unit.x + 1, prey->unit.y);
        second.target_x = second.player.x; second.target_y = second.player.y;
        std::tie(coop.lead().player.x, coop.lead().player.y) = blood_moor->nearest_free(prey->unit.x + 20, prey->unit.y);
        coop.lead().target_x = coop.lead().player.x; coop.lead().target_y = coop.lead().player.y;
        const auto full = second.character.stats.get(d2d::d2s::kMaxLife);   // `prey` may move as monsters are born: by id from here
        for (int frame = 0; frame < 250 && second.character.stats.get(d2d::d2s::kLife) >= full; ++frame, now_ms += kTickMs) coop.tick({}, now_ms + kTickMs, now_ms);
        assert(second.character.stats.get(d2d::d2s::kLife) < full);
        {   // As it first shows (FUN_004cc380) a live monster plays its Init; a
            // corpse (a joined game's monster already dead) plays none.
            const auto with_init = std::ranges::find_if(data->monsters.types, [&](const auto& type) {
                const auto found = data->mon_sounds.find(d2d::rules::boss_sound(type, d2d::rules::Boss::none, {}));
                return found != data->mon_sounds.end() && found->second.init > 0; });
            assert(with_init != data->monsters.types.end());
            const int init = data->mon_sounds.at(d2d::rules::boss_sound(*with_init, d2d::rules::Boss::none, {})).init;
            const auto shows = [&](int hit_points) {
                Monster shown;
                shown.type = int(with_init - data->monsters.types.begin());
                shown.hit_points = hit_points;
                coop.cues.due.clear();
                coop.fight.monster_sounds(shown, now_ms);
                return std::ranges::count(coop.cues.due, init, &Cues::Cue::sound);
            };
            assert(shows(1) == 1 && shows(0) == 0);
            coop.cues.due.clear();
        }

        // Player-count rules (net-host.md section 2). Life and experience +50 %
        // a player past the first (FUN_00573cb0, tables 0x6e1590 / 0x6e15b4).
        {
            d2d::rules::Rng alone{ 99 }, pair{ 99 };
            const auto one = d2d::rules::monster_stats(data->monsters, prey_type, 0, alone);
            const auto two = d2d::rules::monster_stats(data->monsters, prey_type, 0, pair, 0, 2);
            assert(two.hit_points == one.hit_points + one.hit_points / 2 && two.exp == one.exp + one.exp / 2);
            assert(d2d::rules::player_life_pct(8) == 350 && d2d::rules::player_life_pct(10) == 400 && d2d::rules::player_exp_pct(10) == 360);
        }
        // The party's share of a kill (FUN_0057e6c0): 100 + 100 x 89 / 256 =
        // 134 over levels 10 + 20, 4.4666665 a level.
        assert((d2d::rules::party_shares(100, std::vector{ 10, 20 }) == std::vector<std::int64_t>{ 44, 89 }));
        assert((d2d::rules::party_shares(100, std::vector{ 7 }) == std::vector<std::int64_t>{ 100 }));
        // Both near a kill: both gain.
        std::tie(coop.lead().player.x, coop.lead().player.y) = blood_moor->nearest_free(second.player.x + 1, second.player.y);
        second.character.stats.values[d2d::d2s::kLife] = second.character.stats.values[d2d::d2s::kMaxLife];
        const auto lead_exp = coop.lead().character.stats.get(d2d::d2s::kExp), second_exp = second.character.stats.get(d2d::d2s::kExp);
        assert(coop.fight.monster_index(prey_id) >= 0);
        const auto prey_index = std::size_t(coop.fight.monster_index(prey_id));
        // A MonProp thorns monster's flat value back on a pet that hits it
        // (FUN_005bf670), through the pet's physical resist; none on a miss.
        {
            d2d::rules::Rng pet_rng{ 5 };
            Fight::Pet pet{ .monster = make_monster(*data, prey_type, second.player.x, second.player.y, pet_rng, 0) };
            const int life = pet.monster.hit_points, resist = pet.monster.target(*data).res[0];
            coop.fight.monsters[prey_index].props.thorns = 40;
            coop.fight.pet_strike(pet, prey_index, { .hit = false }, now_ms);
            assert(pet.monster.hit_points == life);
            coop.fight.pet_strike(pet, prey_index, { .hit = true }, now_ms);
            assert(pet.monster.hit_points == std::max(life - d2d::rules::resisted(40, resist), 0));   // dead is 0 (0057c86c)
            // Life is kept in 256ths (0057c852): two half points are one, and
            // a life under one point after a hit is dead (0057c865).
            {
                // The pet the thorns may have killed, put back in a living mode.
                const auto living = [&pet] { Monster copy = pet.monster; copy.mode = "NU"; return copy; };
                Monster fine = living();
                fine.hit_points = 3;
                fine.life_frac = 0;
                assert(!hurt(*data, fine, 0, now_ms, 128) && fine.hit_points == 3 && fine.life_frac == 128);
                assert(!hurt(*data, fine, 0, now_ms, 128) && fine.hit_points == 2 && fine.life_frac == 0);
                assert(!hurt(*data, fine, 0, now_ms, 1) && fine.hit_points == 2 && fine.life_frac == 1);
                assert(hurt(*data, fine, 1, now_ms, 0) && !fine.alive() && fine.hit_points == 0 && fine.life_frac == 0);   // dead is 0 (0057c86c)
                // A heal (FUN_0057a980) adds whole points under the cap and keeps the
                // 256ths taken off; one the cap cuts is full life.
                fine = living();
                fine.stats.hit_points = 5;
                fine.hit_points = 5;
                hurt(*data, fine, 1, now_ms, 128);
                heal(fine, 1);
                assert(fine.hit_points == 5 && fine.life_frac == 128);
                heal(fine, 1);
                assert(fine.hit_points == 5 && fine.life_frac == 0);
                fine.hit_points = 4;
                fine.max_life_frac = 64;
                heal(fine, 1);
                assert(fine.max_life_fine() == 1216 && fine.hit_points == 5 && fine.life_frac == 64);
                heal(fine, 1);
                assert(fine.hit_points == 5 && fine.life_frac == 64);
                // A pet or a monster takes its blows one record at a time (Fight::world): two class-2 blows of 6
                // on 64 life are each under max / 8, no get-hit; the one blow of 32 is sure (FUN_0057cb00).
                fine = living();
                fine.stats.hit_points = fine.hit_points = 64;
                const auto mode = fine.mode;
                for (int blow = 0; blow < 2; ++blow) hurt(*data, fine, 6, now_ms, 0, 2, false);
                assert(fine.hit_points == 52 && fine.mode == mode);
                hurt(*data, fine, 32, now_ms, 0, 2, false);
                assert(fine.mode == "GH");
            }
            // None from a converted monster: no blow lands on it (FUN_00554200).
            const int align = std::exchange(coop.fight.monsters[prey_index].align, 2);
            coop.fight.pet_strike(pet, prey_index, { .hit = true }, now_ms);
            assert(pet.monster.hit_points == std::max(life - d2d::rules::resisted(40, resist), 0));
            assert(!coop.fight.land(prey_index, { .hit = true }, true, now_ms, -1));
            coop.fight.monsters[prey_index].align = align;
            // The striker is kept even when the blow misses (FUN_0057c6c0 →
            // FUN_00621d50 before the result's flags); a pet's is its id.
            assert(coop.fight.monsters[prey_index].alive() && coop.fight.monsters[prey_index].struck_by == pet.monster.id);
            assert(!coop.fight.land(prey_index, { .hit = false }, true, now_ms, -4));
            assert(coop.fight.monsters[prey_index].struck_by == -4);
            // And on the player's melee blow (the strike's and Dragon
            // Flight's kick), through flat DR then % DR in 256ths (FUN_0057c1e0): the
            // whole hero's, a weapon's DR too, even for a kick (pf_kick has
            // the weapon's stats off; FUN_0057c1e0 reads the unit's).
            const auto combat = coop.fight.actor->player_combat, kick = coop.fight.actor->pf_kick;
            coop.fight.actor->player_combat.dr_pct = 20; coop.fight.actor->player_combat.dr_flat = 3;
            coop.fight.actor->pf_kick.dr_pct = 0; coop.fight.actor->pf_kick.dr_flat = 0;
            const auto hurt = coop.fight.actor->self_hurt;
            const auto want_thorns = std::int64_t(d2d::rules::reduce_fine(40 << 8, 20, 3));
            coop.fight.player_thorns(prey_index, { .hit = false });
            assert(coop.fight.actor->self_hurt == hurt);
            coop.fight.player_thorns(prey_index, { .hit = true });
            assert(coop.fight.actor->self_hurt == hurt + want_thorns);
            coop.fight.actor->self_hurt = hurt;
            // Dragon Flight through Fight::spot: beside the prey, the kick, and on
            // a landed kick the thorns through the whole hero's DR. The kick rolls
            // to hit, so a few casts: each one's thorns are none or exactly these.
            const auto* flight = data->skills.get(data->skills.by_name.at("Dragon Flight"));
            assert(flight && flight->srvdofunc == d2d::rules::ServerDoFunction::kDragonFlight);
            const auto at_x = coop.fight.actor->player.x, at_y = coop.fight.actor->player.y;
            int landed = 0;
            for (int cast = 0; cast < 40; ++cast) {
                auto& prey_now = coop.fight.monsters[prey_index];
                prey_now.hit_points = prey_now.stats.hit_points * 100;
                std::tie(coop.fight.actor->player.x, coop.fight.actor->player.y) = blood_moor->nearest_free(prey_now.unit.x + 2, prey_now.unit.y);
                coop.fight.actor->attack_mon = int(prey_index);
                const auto before = coop.fight.actor->self_hurt;
                coop.fight.spot(*flight, now_ms, { .level = 1, .target = int(prey_index) });
                const auto taken = coop.fight.actor->self_hurt - before;
                assert(taken == 0 || taken == want_thorns);
                landed += taken != 0;
            }
            assert(landed > 0);
            coop.fight.actor->self_hurt = hurt;
            coop.fight.actor->player.x = at_x; coop.fight.actor->player.y = at_y;
            coop.fight.actor->player_combat = combat; coop.fight.actor->pf_kick = kick;
            coop.fight.monsters[prey_index].props.thorns = 0;
            // A summon's cast (a Shadow's Mind Blast) is struck by the summon,
            // not its owner (FUN_00621d50 keeps the casting unit).
            const auto* blast = data->skills.get(data->skills.by_name.at("Mind Blast"));
            assert(blast && blast->srvdofunc == d2d::rules::ServerDoFunction::kMindBlast);
            auto& prey_now = coop.fight.monsters[prey_index];
            prey_now.hit_points = prey_now.stats.hit_points * 100;
            coop.fight.spot(*blast, now_ms, { .x = prey_now.unit.x, .y = prey_now.unit.y, .level = 1, .target = int(prey_index),
                                              .to_x = prey_now.unit.x, .to_y = prey_now.unit.y, .pet = true, .unit_id = 777 });
            assert(prey_now.struck_by == 777);
        }
        coop.fight.monsters[prey_index].hit_points = 0;
        coop.fight.killed(prey_index, now_ms);
        assert(coop.lead().character.stats.get(d2d::d2s::kExp) > lead_exp && second.character.stats.get(d2d::d2s::kExp) > second_exp);
        // Gold picked up is shared (FUN_00540900): 100 between two, 50 each.
        const auto lead_gold = coop.lead().character.stats.get(d2d::d2s::kGold), second_gold = second.character.stats.get(d2d::d2s::kGold);
        coop.loot.put({ .code = "gld", .gold = 100 }, coop.lead().player.x, coop.lead().player.y, 1, coop.fight.spawning.game, now_ms);
        coop.loot.ground.back().gold = 100;
        coop.loot.take(coop.loot.ground.size() - 1, now_ms);
        assert(coop.lead().character.stats.get(d2d::d2s::kGold) == lead_gold + 50 && second.character.stats.get(d2d::d2s::kGold) == second_gold + 50);
        // A player's own dropped gold isn't (FUN_0055c850: an owned pile goes whole to the picker).
        coop.loot.put({ .code = "gld", .gold = 100 }, coop.lead().player.x, coop.lead().player.y, 1, coop.fight.spawning.game, now_ms);
        coop.loot.ground.back().gold = 100; coop.loot.ground.back().owner = second.id;
        coop.loot.take(coop.loot.ground.size() - 1, now_ms);
        assert(coop.lead().character.stats.get(d2d::d2s::kGold) == lead_gold + 150 && second.character.stats.get(d2d::d2s::kGold) == second_gold + 50);
        // A quest step's bits reach the partner who hasn't done that quest.
        {
            namespace quest = d2d::rules::quest;
            auto& theirs = second.character.header.quests[std::size_t(second.character.header.active_difficulty())];
            quest::set(theirs, 6, 0);                                     // done Sisters to the Slaughter already
            coop.credit_party([&] {
                auto& mine = coop.quests();
                quest::set(mine, 7, 13); quest::set(mine, 7, 1);
                quest::set(mine, 6, 13);
                quest::set(mine, 5, 13);                                  // the Tower credits each player itself (World::kOwnCredit)
            });
            assert(quest::bit(theirs, 7, 13) && quest::bit(theirs, 7, 1) && !quest::bit(theirs, 6, 13) && !quest::bit(theirs, 5, 13));
        }

        // Death in co-op (local-coop.md): a ghost with its body where it fell,
        // the gear kept; it walks, monsters pass it by; a partner's Resurrect
        // channel raises it there in 10 s (two in 5); a move ends one's.
        {
            auto& lead = coop.lead();
            const auto die = [&](World::Player& who) {
                coop.act_as(who);
                who.character.stats.values[d2d::d2s::kLife] = 0;
                coop.fight.set_pmode(kModeDT, now_ms);
                coop.act_as(coop.lead());
                for (int frame = 0; frame < 100 && !who.ghost; ++frame, now_ms += kTickMs) coop.tick({}, now_ms + kTickMs, now_ms);
            };
            std::tie(second.player.x, second.player.y) = blood_moor->nearest_free(lead.player.x + 1, lead.player.y);
            const auto items = second.character.items.size();
            assert(!second.character.header.died());
            die(second);
            assert(second.ghost && second.body && second.character.items.size() == items && second.corpses.empty());
            assert(second.character.header.died() && !second.character.header.hardcore());   // softcore too (FUN_00580ec0)
            const float body_x = second.body->x, body_y = second.body->y;
            const auto [step_x, step_y] = blood_moor->nearest_free(body_x + 2, body_y);
            const std::vector<Order> float_on{ { second.id, cmd::Move{ step_x, step_y, true } } };
            for (int frame = 0; frame < 25; ++frame, now_ms += kTickMs) coop.tick(frame == 0 ? std::span<const Order>(float_on) : std::span<const Order>{}, now_ms + kTickMs, now_ms);
            assert(std::hypot(second.player.x - body_x, second.player.y - body_y) > 0.5f && second.body->x == body_x);   // the ghost walked, the body stayed
            const std::vector<Order> raise{ { lead.id, cmd::UseSkill{ kResurrectSkill, body_x, body_y, second.id } } };
            int frames = 0;
            for (; frames < 400 && second.ghost; ++frames, now_ms += kTickMs) coop.tick(frames == 0 ? std::span<const Order>(raise) : std::span<const Order>{}, now_ms + kTickMs, now_ms);
            assert(!second.ghost && !second.body && second.pmode < 0 && second.character.stats.get(d2d::d2s::kLife) > 0);
            assert(frames >= 250 && frames < 330);              // 10 s of channel (250 frames), after the walk up
            assert(std::hypot(second.player.x - body_x, second.player.y - body_y) < 0.01f);   // up where it fell
            // A move ends the channel: the share done is lost.
            die(second);
            const std::vector<Order> start{ { lead.id, cmd::UseSkill{ kResurrectSkill, second.body->x, second.body->y, second.id } } };
            for (int frame = 0; frame < 120; ++frame, now_ms += kTickMs) coop.tick(frame == 0 ? std::span<const Order>(start) : std::span<const Order>{}, now_ms + kTickMs, now_ms);
            assert(second.body && second.body->raised > 0.1f);
            const std::vector<Order> walk_off{ { lead.id, cmd::Move{ lead.player.x + 3, lead.player.y, true } } };
            coop.tick(walk_off, now_ms + kTickMs, now_ms); now_ms += kTickMs;
            coop.tick({}, now_ms + kTickMs, now_ms); now_ms += kTickMs;
            assert(second.body && second.body->raised == 0 && lead.raising < 0);
            // Two channelling: twice as fast.
            auto third_character = std::move(character);
            third_character.name = "Third";
            auto& third = coop.join(third_character);
            std::tie(third.player.x, third.player.y) = blood_moor->nearest_free(second.body->x - 1, second.body->y);
            third.target_x = third.player.x; third.target_y = third.player.y;
            const std::vector<Order> both{ { lead.id, cmd::UseSkill{ kResurrectSkill, second.body->x, second.body->y, second.id } },
                                           { third.id, cmd::UseSkill{ kResurrectSkill, second.body->x, second.body->y, second.id } } };
            frames = 0;
            for (; frames < 400 && second.ghost; ++frames, now_ms += kTickMs) coop.tick(frames == 0 ? std::span<const Order>(both) : std::span<const Order>{}, now_ms + kTickMs, now_ms);
            assert(!second.ghost && frames >= 125 && frames < 200);
            assert(coop.leave(third.id) == "no character store");
            die(second);
            // In a town the ghosts are up again.
            coop.arrive(&data->town, data->town.start.first, data->town.start.second, "a test");
            coop.tick({}, now_ms + kTickMs, now_ms); now_ms += kTickMs;
            assert(!second.ghost && !second.body);
            // Hardcore (FUN_0054c0e0): the ghost stays one, in town too; its Resurrect takes it out of the game.
            second.character.header.status |= 0x04;
            die(second);
            coop.tick({}, now_ms + kTickMs, now_ms); now_ms += kTickMs;
            assert(second.ghost && second.character.header.died() && !second.out);
            const std::vector<Order> give_up{ { second.id, cmd::Resurrect{} } };
            for (int frame = 0; frame < 50 && !second.out; ++frame, now_ms += kTickMs) coop.tick(frame == 0 ? std::span<const Order>(give_up) : std::span<const Order>{}, now_ms + kTickMs, now_ms);
            assert(second.out && second.ghost);
            second.out = false;
        }

        assert(coop.leave(second.id) == "no character store" && coop.players.size() == 1 && coop.fight.heroes.size() == 1);
        assert(coop.leave(coop.lead().id) == "the last player stays");
        std::printf("OK: two players: their own orders, the other in the View, the party arrives together, monsters go at the near one; scaling, party experience, gold, quest credit\n");
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
