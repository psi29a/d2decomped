// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// GameData's tables from the MPQs (D2_MPQ_DIR; the 1.14d ones with
// D2_PATCH_INSTALLER) against game.exe: states, MonProp rows, sounds,
// collision shapes, every level's monster region, Act 1's drops.

#include <ai.hpp>
#include <ai/units.hpp>
#include <character.hpp>
#include <d2s_items.hpp>
#include <drops.hpp>
#include <fs.hpp>
#include <gamedata.hpp>
#include <gamedata/tables/screen_layouts.hpp>
#include <gamedata_load.hpp>
#include <item_gen.hpp>
#include <item_text.hpp>
#include <level.hpp>
#include <monster_ids.hpp>
#include <monsters.hpp>
#include <montypes.hpp>
#include <rules.hpp>
#include <set_list.hpp>
#include <skills.hpp>
#include <sound_ids.hpp>
#include <spawning.hpp>
#include <uniques.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <map>
#include <span>
#include <string>
#include <string_view>
#include <thread>
#include <tuple>
#include <utility>
#include <vector>

using namespace d2d::game;

int main() try {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!fs::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s (the checks above ran)\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");

    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, 0x1234);
    assert(data && data->town.id == 1 && !data->town.walk.empty());
    {
        // The camp's room seeds (a merc's teleport rolls on them, fight/merc.cpp
        // room_teleport): one per level_room, each a DRLG room's.
        Spawning::LevelState camp;
        bool kept = false;
        for (int tries = 0; tries < 200 && !(kept = keep_camp_seeds(*data, data->town, camp)); ++tries) std::this_thread::sleep_for(std::chrono::milliseconds(10));
        assert(kept && !camp.room_seeds.empty() && level_room(data->town, camp.room_seeds.size() - 1) && !level_room(data->town, camp.room_seeds.size()));
        assert(std::ranges::all_of(camp.room_seeds, [](const d2d::rules::Rng& seed) { return seed.low != 0; }));
        std::printf("OK: the camp keeps %zu room seeds\n", camp.room_seeds.size());
    }
    {
        // inventory.txt's and belts.txt's two halves (FUN_0065c1f0 record + 0x10, FUN_00660cb0 row + 7, by the
        // resolution flag): the 640x480 panels sit 0x50 left and 0x3c up of the 800x600 ones, the belt 0x50 left
        // and 0x78 up, the same grids.
        const ScreenLayouts& small = data->small_screen;
        const ScreenLayouts& large = *data;
        for (std::size_t cls = 0; cls < 7; ++cls) {
            const auto& small_inv = small.inv_layout[cls];
            const auto& large_inv = large.inv_layout[cls];
            assert(small_inv.panel_x == 320 && small_inv.panel_y == 0 && large_inv.panel_x == 400 && large_inv.panel_y == 60);
            assert(small_inv.grid_x == large_inv.grid_x - 0x50 && small_inv.grid_y == large_inv.grid_y - 0x3c && small_inv.cols == large_inv.cols && small_inv.rows == large_inv.rows);
            assert(small_inv.slots[1][0] == large_inv.slots[1][0] - 0x50 && small_inv.slots[1][1] == large_inv.slots[1][1] - 0x3c);
            assert(small.belts[cls].boxes == large.belts[cls].boxes);
            assert(small.belts[cls].box[0][0] == large.belts[cls].box[0][0] - 0x50 && small.belts[cls].box[0][2] == large.belts[cls].box[0][2] - 0x78);
        }
        for (std::size_t bank = 0; bank < 2; ++bank)
            assert(small.stash_layout[bank].grid_x == large.stash_layout[bank].grid_x - 0x50 && small.stash_layout[bank].rows == large.stash_layout[bank].rows);
        assert(small.cube_layout.grid_y == large.cube_layout.grid_y - 0x3c && small.trade_layout[1].grid_y == large.trade_layout[1].grid_y - 0x3c);
        std::printf("OK: inventory.txt and belts.txt's 640x480 rows load beside the 800x600 ones\n");
    }
    if (data->patched) {
        // The antidote's and thawing's states (misc.txt pSpell 6, FUN_005beda0): +50 resist, +10 max,
        // for len 750, as calcs (FUN_00631530), and the states they end and put on.
        assert(data->rules.potions.at("yps").ticks == 750 && data->rules.potions.at("wms").ticks == 750);
        using StatValue = std::pair<int, int>;
        const d2d::rules::CalcEnv no_unit{};
        for (const auto& [code, ends, state, stats] : { std::tuple{ "yps", std::array<std::string, 2>{ "poison", "" }, "antidote", std::vector<StatValue>{ { 45, 50 }, { 46, 10 } } },
                                                        std::tuple{ "wms", std::array<std::string, 2>{ "freeze", "cold" }, "thawing", std::vector<StatValue>{ { 43, 50 }, { 44, 10 } } } }) {
            const auto& spell = data->state_spells.at(code);
            assert(spell.ends == ends && spell.state == state && d2d::rules::eval_item_calc(data->skills, spell.length, no_unit) == 750);
            std::vector<StatValue> values;
            for (const auto& [id, calc] : spell.stats) values.emplace_back(id, d2d::rules::eval_item_calc(data->skills, calc, no_unit));
            assert(values == stats);
        }
        std::printf("OK: the antidote's and thawing's state stats\n");
    }
    if (data->patched) {
        // Skills.txt InGame and reqstr / reqint / reqdex / reqvit (FUN_00644920): every 1.14d class skill is in
        // the game, none asks for a stat.
        for (const auto& list : data->rules.class_skills)
            for (const auto& class_skill : list) assert(class_skill.in_game && class_skill.req_stat == (std::array<int, 4>{}));
        std::printf("OK: every class skill is InGame with no stat requirement\n");
    }
    if (data->patched) {
        // Runes whose gems.txt mods go through Properties funcs 8, 2 and 20:
        // Shael's swing2 (IAS 93) in a weapon, Pul's ac% (16) in a helm,
        // Zod's indestructible (152) anywhere.
        using d2d::d2s::ItemProp;
        const auto has = [&](const char* code, int slot, int stat, int value) {
            const auto& props = data->rules.gem_props.at(code)[std::size_t(slot)];
            return std::ranges::any_of(props, [&](const ItemProp& prop) { return prop.stat == stat && prop.value == value; });
        };
        assert(has("r13", 0, 93, 20) && has("r21", 1, d2d::d2s::kArmorPercent, 30) && has("r33", 2, d2d::d2s::kIndestructible, 1));
        std::printf("OK: Shael, Pul and Zod's socket bonuses\n");
    }
    {
        // MonProp knock and crush on a monster foe (FUN_005bf960, FUN_005bffc0):
        // MonStats2 small / large, a hireling's 10, a boss's or superunique's 8, +50 % a player past one.
        const auto row = [&](std::string_view id) { return int(data->monsters.by_id.at(std::string(id))); };
        const auto props_of = [&](int type, d2d::rules::Boss boss, int players) {
            Monster monster; monster.type = type; monster.boss = boss; monster.players = players;
            Foe foe; monster_foe_props(*data, monster, foe);
            return std::pair{ foe.knock_under, foe.crush_divisor };
        };
        const int zombie = row("zombie1"), quill = row("quillrat1");
        assert(!data->monsters.types[std::size_t(zombie)].small && !data->monsters.types[std::size_t(zombie)].large);
        assert(props_of(zombie, d2d::rules::Boss::none, 1) == std::pair(0x40, 4) && props_of(zombie, d2d::rules::Boss::champion, 1).second == 4);
        assert(props_of(zombie, d2d::rules::Boss::unique, 1).second == 4 && props_of(zombie, d2d::rules::Boss::superunique, 3).second == 16);
        assert(props_of(zombie, d2d::rules::Boss::none, 2).second == 6 && props_of(row("andariel"), d2d::rules::Boss::none, 1).second == 8);
        assert(props_of(row("roguehire"), d2d::rules::Boss::none, 4).second == 10 && row("roguehire") == 0x10f);
        assert(data->monsters.types[std::size_t(quill)].small == (props_of(quill, d2d::rules::Boss::none, 1).first == 0x80));
        assert(std::ranges::any_of(data->monsters.types, &d2d::rules::MonType::large) && std::ranges::any_of(data->monsters.types, &d2d::rules::MonType::small));
        std::printf("OK: MonProp knock and crush on monster foes\n");
    }
    if (data->patched) {                                          // the 1.14d tables (the CD's may differ)
        // MonProp rows as game.exe compiled them (tools/emu/monprop_rows.py: the
        // emulator's DataTables +0xc30), per MonStats row and difficulty;
        // every other row has none.
        struct Case { int row, difficulty; std::string_view code; int min, max; };
        static constexpr Case kCases[] = {
            { 295, 0, "fade", 1, 1 }, { 295, 1, "fade", 2, 2 }, { 295, 2, "fade", 2, 2 },
            { 242, 1, "cast2", 15, 15 }, { 242, 1, "swing2", 15, 15 }, { 242, 2, "cast2", 30, 30 }, { 242, 2, "swing2", 30, 30 },
            { 704, 1, "cast2", 15, 15 }, { 704, 1, "swing2", 15, 15 }, { 704, 2, "cast2", 30, 30 }, { 704, 2, "swing2", 30, 30 },
            { 186, 1, "crush", 15, 15 }, { 186, 2, "crush", 25, 25 }, { 187, 1, "crush", 15, 15 }, { 187, 2, "crush", 25, 25 },
            { 188, 1, "crush", 15, 15 }, { 188, 2, "crush", 25, 25 }, { 189, 1, "crush", 15, 15 }, { 189, 2, "crush", 25, 25 },
            { 618, 1, "crush", 15, 15 }, { 618, 2, "crush", 25, 25 }, { 619, 1, "crush", 15, 15 }, { 619, 2, "crush", 25, 25 },
            { 345, 1, "extra-fire", 40, 40 }, { 345, 2, "extra-fire", 100, 100 }, { 346, 1, "extra-fire", 40, 40 }, { 346, 2, "extra-fire", 100, 100 },
            { 347, 1, "extra-fire", 40, 40 }, { 347, 2, "extra-fire", 100, 100 }, { 557, 1, "extra-fire", 60, 60 }, { 557, 2, "extra-fire", 120, 120 },
            { 267, 2, "knock", 1, 1 },
            { 605, 1, "thorns", 15, 20 }, { 605, 2, "thorns", 30, 40 }, { 606, 1, "thorns", 15, 20 }, { 606, 2, "thorns", 30, 40 },
            { 607, 1, "thorns", 15, 20 }, { 607, 2, "thorns", 30, 40 },
            { 419, 0, "stupidity", -1, -1 }, { 419, 1, "stupidity", -1, -1 }, { 419, 2, "stupidity", -1, -1 },
        };
        std::size_t slots = 0;
        for (const auto& type : data->monsters.types)
            for (const auto& per_difficulty : type.props) slots += per_difficulty.size();
        assert(slots == std::size(kCases));
        std::array<std::array<std::size_t, 3>, 800> seen{};
        for (const auto& entry : kCases) {
            const auto& slot = data->monsters.types.at(std::size_t(entry.row)).props[std::size_t(entry.difficulty)].at(seen[std::size_t(entry.row)][std::size_t(entry.difficulty)]++);
            assert(slot.code == entry.code && slot.min == entry.min && slot.max == entry.max && slot.chance == 0);
        }
        // What they come to: Mephisto's Hell IAS and FCR, a Hell quill rat's
        // thorns drawn on its seed, Blunderbore's crush.
        d2d::rules::Rng seed(1234);
        const auto mephisto = d2d::rules::monster_props(data->rules, data->monsters.types[242], 2, seed);
        assert(mephisto.ias == 30 && mephisto.fcr == 30 && seed.low == 1234);       // min == max: no draw
        auto drawn = seed;
        const auto quill = d2d::rules::monster_props(data->rules, data->monsters.types[607], 2, seed);
        assert(quill.thorns == drawn.range(30, 40) && quill.thorns >= 30 && quill.thorns <= 40);
        assert(d2d::rules::monster_props(data->rules, data->monsters.types[189], 2, seed).crush == 25);
        assert(d2d::rules::monster_props(data->rules, data->monsters.types[267], 1, seed).knock == 0);
        assert(d2d::rules::monster_props(data->rules, data->monsters.types[267], 2, seed).knock == 1);
        std::printf("OK: MonProp rows match game.exe's (%zu slots)\n", slots);
    }
    // Every monster's MissA1 / MissA2 / MissS1 / MissC row is loaded: the Wills o' the Wisp 5..8 cast
    // willowisplightningbolt2, which no skill names.
    for (const auto& type : data->monsters.types)
        for (const auto* fired : { &type.miss_a1, &type.miss_a2, &type.miss_s1, &type.miss_c })
            assert(fired->empty() || data->missiles.contains(*fired));
    // Skill and missile sounds (unit-sounds.md): Fire Bolt's cast, Bash's grunt (the
    // Barbarian's own), its swing held back; the fire bolt's flight and impact.
    if (const auto* fire_bolt = data->skills.get(36); fire_bolt && data->missiles.contains("firebolt")) {
        assert(fire_bolt->st_sound == data->sound_index.at("sorceress_cast_fire"));
        const auto* bash = data->skills.get(126);
        assert(bash && bash->st_sound_class == data->sound_index.at("barbarian_grunt_small_1") && bash->st_sound_delay && bash->hit_class == 112);
        const auto& bolt = data->missiles.at("firebolt");
        // Missiles.txt HitClass is a number (FUN_00661b20: type 4, +0x94): an arrow's bow class
        // is the struck player's impact_arrow, and a later block's block_arrow.
        const int arrow = data->missiles.at("arrow").hit_class;
        assert(arrow == 10 && data->missiles.at("javelin").hit_class == 6);
        if (const auto spit = data->missiles.find("goospit1"); spit != data->missiles.end()) assert(spit->second.hit_class == 0xb0);
        assert(d2d::rules::sound_ids::impact(arrow, false).impact == 347 && d2d::rules::sound_ids::block(arrow) == 401);
        assert(std::ranges::any_of(data->monsters.types, [](const auto& type) { return type.id == "zombie1" && type.hit_class == 12; }));
        const auto& zombie = data->mon_sounds.at("zombie");   // its Neutral every 300 ticks at most, two light steps a walk
        assert(zombie.neutral == data->sound_index.at("zombie_neutral_1") && zombie.neutral_time == 300 && zombie.footstep == data->sound_index.at("light_walk_dirt_1") && zombie.fs_count == 2);
        assert(data->states.at("amplifydamage").on_sound == data->sound_index.at("necromancer_amplifydamage") && data->states.at("wolf").off_sound > 0);
        // Bone Armor's overlay1..4 and castoverlay as Overlay.txt rows, its "null" delays too (FUN_004d8b90's row),
        // and their Frames / AnimRate / 1ofN (rules::ArmorOverlays).
        if (data->patched) {                                      // 1.14d's Overlay.txt rows
            assert((data->states.at("bonearmor").rows == std::array{ 0x8d, 0x8e, 0x8f, 0x90, 0x8c }) && data->states.at("bonearmor").set_func == 6);
            assert((data->overlay_timing.at(0x8f) == std::array{ 2, 4, 1 }) && (data->overlay_timing.at(0x8c) == std::array{ 12, 16, 1 }));
        }
        assert(bolt.travel_sound == data->sound_index.at("sorceress_firebolt_1") && bolt.hit_sound == data->sound_index.at("sorceress_firebolt_impact_1"));
    }
    // Collision shapes (FUN_006484e0): the Rogue merc stamps 0x2000 and
    // opens doors, Akara 0x1000; a player walks through the merc, not back.
    if (data->mon_npc.size() > 0x10f) {                  // MonStats: the patch's
        const auto rogue = data->mon_npc[0x10f].shape, akara = data->mon_npc[std::size_t(d2d::rules::monster_ids::kAkara)].shape;
        assert(rogue.bit() == 0x2000 && rogue.mask == 0x3401 && akara.bit() == 0x1000);
        UnitState player{ .x = Fine(10.1f), .y = Fine(10.1f) }, merc{ .x = Fine(10.3f), .y = Fine(10.1f), .shape = rogue };
        const Crowd crowd{ { &player, &merc } };
        assert(!crowd.at(player.x, player.y, &player) && crowd.at(merc.x, merc.y, &merc));
        assert(!crowd.at(10.5f, 10.1f, &merc));          // two subtiles off: clear of the player's subtile
        // SizeX 0 (the chicken): no footprint, its own subtile tested; a pet's 1 → 3.
        const auto chicken_row = std::ranges::find(data->monsters.types, std::string("chicken"), &d2d::rules::MonType::id) - data->monsters.types.begin();
        const auto chicken = data->mon_npc[std::size_t(chicken_row)].shape;
        assert(chicken.pattern == 0 && !chicken.stamps() && akara.owned().bit() == 0x2000);
        UnitState bird{ .x = Fine(10.1f), .y = Fine(10.3f), .shape = chicken };
        const Crowd yard{ { &player, &bird } };
        assert(!yard.at(player.x, player.y, &player) && yard.at(bird.x, 10.1f, &bird) && !yard.at(bird.x, bird.y, &bird));
    }
    // A server's GameData keeps the tiles' walk flags, not their pixels.
    for (const auto& archive : data->town.dt1s)
        for (const auto& tile : archive->tiles()) assert(tile.pixels.empty());

    // Every level's monster region, as game.exe makes them at game start
    // (tools/emu regions.py 0x1234 prints the same lines): seed 0x1234, normal.
    std::string regions;
    d2d::rules::Rng region_seed{ d2d::rules::Rng{ 0x1234 }.next() };
    for (std::size_t id = 1; id < data->level_mon.size(); ++id) {
        const auto region = d2d::rules::monster_region(data->monsters, data->level_mon[id], 0, region_seed);
        if (region.types.empty()) continue;
        regions += std::to_string(id);
        for (std::size_t i = 0; i < region.types.size(); ++i) {
            regions += " " + std::to_string(region.types[i].first) + ":";
            for (std::size_t set = 0; set < region.components[i].size(); ++set) {
                if (set) regions += "/";
                for (const auto layer : region.components[i][set]) { char hex[3]; std::snprintf(hex, sizeof hex, "%02x", layer); regions += hex; }
            }
        }
        regions += "\n";
    }
    std::uint64_t hash = 0xcbf29ce484222325;                      // FNV-1a of game.exe's lines
    for (const char letter : regions) hash = (hash ^ std::uint8_t(letter)) * 0x100000001b3;
    if (patch) {                                                  // the 1.14d tables (the CD's differ)
        if (hash != 0x69b556c850c6632eull) std::printf("%s", regions.c_str());
        assert(hash == 0x69b556c850c6632eull);
    }

    // Act 1's drops as game.exe rolls them (tools/emu drops.py act1 prints
    // the same lines): its classes sorted, the jobs of drops.py jobs().
    std::vector<std::string> act1;
    for (const auto& [name, treasure] : data->rules.treasure)
        if (name.starts_with("Act 1 ") || name.starts_with("Andariel") || name.starts_with("Countess") || name.starts_with("Cow")) act1.push_back(name);
    std::sort(act1.begin(), act1.end());
    std::string drops;
    for (std::uint32_t job = 1; job <= 3000; ++job) {
        const std::string& name = act1[job % act1.size()];
        const int level = int(job * 37 % 100), ilvl = int(1 + job * 13 % 99), players = int(1 + job % 8);
        const int magic_find = std::array{ 0, 0, 0, 50, 110, 250, 600, -100 }[job / 8 % 8];
        const auto mixed = std::uint32_t(std::uint64_t{ job } * 0x9E3779B1u);   // the golden-ratio mix, wrapped to 32 bits
        d2d::rules::Rng seed{ mixed };
        const auto moved = d2d::rules::tc_upgrade(data->rules, name, level);
        std::vector<d2d::rules::Drop> dropped;
        d2d::rules::roll_drops(data->rules, moved, ilvl, seed, dropped, players, magic_find);
        char text[128];
        std::snprintf(text, sizeof text, "%08x %s@%d>%s i%d p%d m%d:", mixed, name.c_str(), level, moved.c_str(), ilvl, players, magic_find);
        drops += text;
        for (const auto& drop : dropped) drops += " " + drop.code + ":" + std::to_string(drop.quality) + (drop.mul ? "*" + std::to_string(drop.mul) : "");
        std::snprintf(text, sizeof text, " -> %08x\n", seed.low);
        drops += text;
    }
    std::uint64_t drops_hash = 0xcbf29ce484222325;
    for (const char letter : drops) drops_hash = (drops_hash ^ std::uint8_t(letter)) * 0x100000001b3;
    if (patch) {
        if (drops_hash != 0x86f78a5cf5373648ull) std::printf("%s%016llx\n", drops.c_str(), (unsigned long long)drops_hash);
        assert(drops_hash == 0x86f78a5cf5373648ull);
    }

    {
        // Tomb Reaver's reanimate (stat 155, descfunc 23, descval 1; FUN_004e4d80 case 0x17):
        // the value, "%", " ", its descstr, " ", MonStats row param's NameStr.
        const auto lines = prop_lines(*data, { { .stat = 155, .param = 1, .value = 10 } }, 1);
        const auto& returned = data->mon_npc[1].title;
        assert(!returned.empty() && lines.size() == 1 && lines[0] == "10% Reanimate as: " + returned);
        std::printf("OK: %s\n", lines[0].c_str());
    }
    {
        // Sets.txt's min / max are the property's own (FUN_00660120 -> FUN_0065fe10): Vidala's
        // Rig full set adds 15-20 cold damage, not 15-15.
        std::vector<d2d::d2s::Item> worn;
        for (std::size_t row = 0; row < data->rules.sets.size(); ++row)
            if (data->rules.sets[row].set == 5) {
                d2d::d2s::Item piece{ .code = "cap" };
                piece.quality = 5; piece.set_id = int(row);
                piece.location = d2d::d2s::item_location::kEquipped; piece.slot = d2d::d2s::body_location::kFirst;
                worn.push_back(std::move(piece));
            }
        const auto bonus = set_props(*data, worn);
        auto value = [&](int stat) { const auto found = std::ranges::find(bonus, stat, &d2d::d2s::ItemProp::stat); return found != bonus.end() ? found->value : -1; };
        assert(worn.size() == 4 && value(d2d::d2s::kColdMinDamage) == 15 && value(d2d::d2s::kColdMaxDamage) == 20);
        std::printf("OK: Vidala's Rig's full set, 15-20 cold\n");
    }
    {
        // A set's mods go by the piece whose stats went on last (FUN_00660120's ESI ->
        // FUN_0065fe10 -> FUN_0065ecf0 / FUN_0065ee80): Hsarus' Defense (row 1, all armour)
        // FCode1 dmg-max on the one-hand, two-hand and thrown max; Death's Disguise (row 12)
        // FCode2 dmg-min on all three with the gloves or belt last, one-hand with Death's
        // Touch (a war sword) last. tools/emu/set_list.py, tests/test_set_list.cpp.
        auto set_worn = [&](int set) {
            std::vector<d2d::d2s::Item> worn;
            for (std::size_t row = 0; row < data->rules.sets.size(); ++row)
                if (data->rules.sets[row].set == set) {
                    d2d::d2s::Item piece{ .code = data->rules.sets[row].code };
                    piece.quality = 5; piece.set_id = int(row);
                    piece.location = d2d::d2s::item_location::kEquipped;
                    piece.slot = std::uint8_t(d2d::d2s::body_location::kFirst + int(worn.size()));
                    worn.push_back(std::move(piece));
                }
            return worn;
        };
        auto value = [&](const std::vector<d2d::d2s::Item>& worn, int stat) {
            int sum = 0;
            for (const auto& prop : set_props(*data, worn)) if (prop.stat == stat) sum += prop.value;
            return sum;
        };
        assert(data->rules.set_bonuses.size() > 12 && data->rules.set_bonuses[1].full[0].code == "dmg-max"
               && data->rules.set_bonuses[12].full[1].code == "dmg-min");
        const auto hsarus = set_worn(1);
        const int most = value(hsarus, d2d::d2s::kMaxDamage);
        assert(hsarus.size() == 3 && most > 0 && value(hsarus, d2d::d2s::kSecondaryMaxDamage) == most
               && value(hsarus, d2d::d2s::kThrowMaxDamage) == most);
        auto death = set_worn(12);
        const auto sword = std::ranges::find_if(death, [&](const d2d::d2s::Item& piece) { return data->rules.item_info.at(piece.code).kind == 2; });
        assert(death.size() == 3 && sword != death.end());
        for (auto& piece : death) if (&piece != &*sword) d2d::rules::stats_on(death, piece);
        const int least = value(death, d2d::d2s::kMinDamage);
        assert(least > 0 && value(death, d2d::d2s::kSecondaryMinDamage) == least && value(death, d2d::d2s::kThrowMinDamage) == least);
        d2d::rules::stats_on(death, *sword);
        assert(value(death, d2d::d2s::kMinDamage) == least && value(death, d2d::d2s::kSecondaryMinDamage) == 0
               && value(death, d2d::d2s::kThrowMinDamage) == 0);
        std::printf("OK: Hsarus' +%d max damage on all three hands; Death's Disguise's +%d min by the last piece on\n", most, least);
    }
    {
        // FUN_0062b5b0: an affix of the wearer's class takes its classlevelreq
        // (MagicSuffix "of Lightning": 18, a Sorceress 9); an other class's
        // skill (stat 97) needs its reqlevel + 6, the wearer's own class's not.
        d2d::d2s::Item wand{ .code = "wnd", .identified = true };
        wand.quality = 4; wand.suffix = 438;
        assert(data->suffix_class_req.at(438) == std::pair(1, 9));
        assert(d2d::game::required_level(*data, wand) == 18 && d2d::game::required_level(*data, wand, 1) == 9 && d2d::game::required_level(*data, wand, 0) == 18);
        const int blizzard = int(data->skills.by_name.at("Blizzard"));
        d2d::d2s::Item amulet{ .code = "amu", .identified = true };
        amulet.props = { { .stat = 97, .param = blizzard, .value = 1 } };
        assert(d2d::game::required_level(*data, amulet, 1) == 24 && d2d::game::required_level(*data, amulet, 0) == 30 && d2d::game::required_level(*data, amulet) == 30);
        amulet.props = { { .stat = d2d::d2s::kSingleSkill, .param = blizzard, .value = 1 } };
        assert(d2d::game::required_level(*data, amulet, 0) == 24);
        std::printf("OK: classlevelreq and the +skill stats' reqlevel in the required level\n");
    }
    if (data->patched) {
        // FUN_0062b5b0: magic and rare count the class automod (data +0x36,
        // AutoMagic "Bowyer's", row 1, levelreq 30); crafted and normal don't.
        assert(data->automagic_req.at(1) == 30);
        d2d::d2s::Item bow{ .code = "am1", .identified = true };
        bow.class_affix = 2;
        bow.quality = 4;
        assert(d2d::game::required_level(*data, bow) == 30);
        bow.quality = 6;
        assert(d2d::game::required_level(*data, bow) == 30);
        bow.quality = 2;
        assert(d2d::game::required_level(*data, bow) < 30);
        bow.quality = 8;
        assert(d2d::game::required_level(*data, bow) < 30);
        std::printf("OK: the class automod's levelreq in magic and rare items' required level\n");
    }
    {
        // The rare name rolls count the rows the hover names (FUN_00633f40's one
        // list, RareSuffix then RarePrefix): 1.14d's 155 suffixes put a first
        // name at 156 and up.
        const auto& rules = data->rules;
        assert(std::size_t(rules.rare_suffixes) == data->item_names.rare_suf.size() && rules.rare_suffix_names.size() == data->item_names.rare_suf.size());
        assert(std::size_t(rules.rare_prefixes) == data->item_names.rare_pre.size() && rules.rare_prefix_names.size() == data->item_names.rare_pre.size());
        assert(!data->patched || rules.rare_suffixes == 155);
        std::printf("OK: the rare name rolls and the hover count the same rows\n");
    }
    if (data->patched) {   // ROP (H)'s "Annihilus" is a unique by name (FUN_00654440): flag 1, its row, the small charm.
        const auto& rop = data->rules.treasure.at("ROP (H)");
        const auto entry = std::ranges::find(rop.items, std::string("cm1"), &std::pair<std::string, int>::first);
        assert(entry != rop.items.end());
        const auto slot = std::size_t(entry - rop.items.begin());
        assert(rop.entry_flags[slot] == 1 && data->rules.uniques[std::size_t(rop.entry_index[slot])].index == "Annihilus");
        // Uber Diablo's drop is ilvl 110 (FUN_00628220 floors at 1, no cap): the row (lvl 110) fits and wins.
        d2d::rules::Rng seed{ 5 };
        const auto charm = d2d::rules::generate_item(data->rules, "cm1", 110, 7, seed, nullptr, nullptr, false, 2, rop.entry_index[slot] + 1);
        assert(charm.ilvl == 110 && charm.quality == 7 && charm.unique_id == rop.entry_index[slot]);
        std::printf("OK: ROP (H) names Annihilus, unique row %d, made at ilvl 110\n", rop.entry_index[slot]);
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
