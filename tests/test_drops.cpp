// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: rules
// Drops over hand-made tables: auto weapN classes, gold (and its
// multiplier), NoDrop odds and players, quality rolls (rings at least
// magic, potions plain), the 6-item cap, TC upgrades.
#include <d2s_items.hpp>
#include <drops.hpp>
#include <item_gen.hpp>
#include <monsters.hpp>
#include <object_ids.hpp>
#include <object_sounds.hpp>
#include <rules.hpp>
#include <shrines.hpp>
#include <sound_ids.hpp>

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

using namespace d2d::rules;

int main() try {
    Tables tables;
    tables.item_info["hax"] = { .type = "axe", .kind = 2 };
    tables.item_info["big"] = { .type = "axe", .kind = 2 };
    tables.item_info["rin"] = { .type = "ring", .kind = 0 };
    tables.item_info["hp1"] = { .type = "hpot", .kind = 0 };
    tables.types["ring"].always_magic = true;
    tables.types["hpot"].always_normal = true;
    tables.types["axe"] = { .equiv = { "weap", "" }, .rarity = 3 };
    tables.types["weap"].treasure_class = true;
    tables.item_base["hax"] = { .level = 1, .normcode = "hax" };
    tables.item_base["big"] = { .level = 5 };
    tables.item_base["rin"].level = 1;
    tables.item_base["hp1"].level = 1;
    tables.quality_ratio[0] = { { { 400, 1, 6400 }, { 160, 2, 5600 }, { 100, 2, 3200 }, { 34, 3, 192 }, { 12, 8, 0 }, { 2, 2, 0 } } };
    d2d::rules::add_auto_treasure(tables, { "axe", "weap" }, { { "hax", "axe", "", 1 }, { "big", "axe", "", 5 }, { "old", "axe", "", 0 } });
    assert(tables.treasure.at("weap3").items.size() == 1 && tables.treasure.at("weap6").items[0].first == "big" && tables.treasure.at("weap6").items[0].second == 3);
    assert(tables.treasure.at("weap96").items.empty() && !tables.treasure.contains("axe3"));
    tables.treasure["Gold"] = { .items = { { "gld", 1 } } };
    tables.treasure["Rich"] = { .items = { { "gld,mul=1280", 1 } } };
    tables.treasure["Half"] = { .nodrop = 1, .items = { { "weap3", 1 } } };
    tables.treasure["Two"] = { .picks = 2, .items = { { "rin", 1 }, { "hp1", 1 } } };
    Rng rng{ 11 };
    int dropped = 0, magic = 0;
    for (int i = 0; i < 1000; ++i) {
        std::vector<Drop> out;
        roll_drops(tables, "Gold", 1, rng, out);
        assert(out.size() == 1 && out[0].code == "gld" && out[0].gold == 0 && out[0].mul == 0);
        const int coins = gold_amount(1, 0, rng);                          // ilvl + rand(5 ilvl)
        assert(coins >= 1 && coins <= 5);
        out.clear();
        roll_drops(tables, "Rich", 2, rng, out);
        const int rich = gold_amount(2, out[0].mul, rng);
        assert(out[0].mul == 1280 && rich >= 10 && rich <= 55);              // (2 + 0..9) x 5
        out.clear();
        roll_drops(tables, "Half", 1, rng, out);
        for (const auto& x : out) { assert(x.code == "hax" && x.quality >= 1 && x.quality <= 7); ++dropped; magic += x.quality >= 4; }
        out.clear();
        roll_drops(tables, "Two", 1, rng, out);
        assert(out.size() == 2);
        for (const auto& x : out) assert(x.code == "rin" ? x.quality >= 4 : x.quality == 2);   // rings magic+, potions plain
    }
    assert(dropped > 400 && dropped < 600 && magic > 0);
    {   // A monster dropper caps the NoDrop players at its monster_playercount (stat 100).
        int eight = 0, capped = 0, alone = 0;
        Rng seed_a{ 5 }, seed_b{ 5 }, seed_c{ 5 };
        for (int i = 0; i < 200; ++i) {
            std::vector<Drop> out_a, out_b, out_c;
            roll_drops(tables, "Half", 1, seed_a, out_a, 8, 0, 6, 0, 8);
            roll_drops(tables, "Half", 1, seed_b, out_b, 8, 0, 6, 0, 8, 1);
            roll_drops(tables, "Half", 1, seed_c, out_c);
            eight += int(out_a.size()); capped += int(out_b.size()); alone += int(out_c.size());
        }
        assert(capped == alone && eight > alone);
    }
    // Quality (FUN_00558640): one draw per step off the dropper's seed; a
    // 1024 modifier makes the odds 0, so that quality wins without a draw.
    {
        Rng seed{ 3 }, copy = seed;
        assert(roll_quality(tables, "hax", 1, { 1024, 0, 0, 0 }, seed) == 7 && seed.low == copy.low);
        assert(roll_quality(tables, "hp1", 1, {}, seed) == 2 && seed.low == copy.low);
        roll_quality(tables, "rin", 1, {}, seed);
        copy.next(); copy.next(); copy.next();                              // unique, set, rare lost: magic
        assert(seed.low == copy.low);
    }
    // A forced quality (a chest round's, FUN_00585b90) replaces the roll.
    {
        std::vector<Drop> out;
        roll_drops(tables, "Two", 1, rng, out, 1, 0, 6, 4);
        assert(out.size() == 2 && out[0].quality == 4 && out[1].quality == 4);
    }
    // FUN_0055a6d0 step 4: a unique entry (flag 1) is quality 7 and a set
    // entry (flag 2) is quality 5, neither drawing, even with a forced
    // quality (a chest's). The unique / set index (entry +0xa; 29 is Cow
    // King's Leathers) goes on the drop as row + 1 (struct +0x40) and does
    // not draw: set 29 is chosen only later, from a Hell Bovine (flag 1 on
    // the made item). A zero flag modifier (bin +0x30 / +0x32) does not
    // change the roll: the seed matches the quality roll alone.
    {
        const auto gold_cell = treasure_entry("gld,mul=1280");
        assert(gold_cell.code == "gld,mul=1280" && gold_cell.flags == 0 && gold_cell.index == 0);
        assert(treasure_entry("\"rin,cu=4\"").code == "rin");
        tables.treasure["Uni"] = { .items = { { "rin", 1 } }, .entry_flags = { 1 }, .entry_index = { 4 } };
        tables.treasure["SetItem"] = { .items = { { "hax", 1 } }, .entry_flags = { 2 }, .entry_index = { 29 } };
        tables.treasure["UniOther"] = { .items = { { "rin", 1 } }, .entry_flags = { 1 }, .entry_index = { 0 } };
        Rng unique_seed{ 11 }, set_seed{ 11 }, other_seed{ 11 }, pick_only{ 11 };
        pick_only(1);                                                                    // the pick (NoDrop + total is 1); no quality draw
        std::vector<Drop> unique_out, set_out, other_out;
        roll_drops(tables, "Uni", 1, unique_seed, unique_out);
        roll_drops(tables, "SetItem", 1, set_seed, set_out);
        roll_drops(tables, "UniOther", 1, other_seed, other_out);
        assert(unique_out.size() == 1 && unique_out[0].code == "rin" && unique_out[0].quality == 7 && unique_out[0].special == 5 && unique_seed.low == pick_only.low);
        assert(set_out.size() == 1 && set_out[0].code == "hax" && set_out[0].quality == 5 && set_out[0].special == 30 && set_seed.low == pick_only.low);
        assert(other_out.size() == 1 && other_out[0].quality == 7 && other_out[0].special == 1 && other_seed.low == unique_seed.low);
        unique_out.clear();
        pick_only(1);
        roll_drops(tables, "Uni", 1, unique_seed, unique_out, 1, 0, 6, 4);
        assert(unique_out.size() == 1 && unique_out[0].quality == 7 && unique_seed.low == pick_only.low);
        tables.treasure["Plain"] = { .picks = -1, .items = { { "hax", 1 } } };
        tables.treasure["ZeroFlag"] = { .picks = -1, .items = { { "hax", 1 } }, .flag_mod = { 0, 0 } };
        Rng plain_seed{ 21 }, zero_seed{ 21 }, quality_seed{ 21 };
        const int rolled = roll_quality(tables, "hax", 8, {}, quality_seed);
        std::vector<Drop> plain_out, zero_out;
        roll_drops(tables, "Plain", 8, plain_seed, plain_out);
        roll_drops(tables, "ZeroFlag", 8, zero_seed, zero_out);
        assert(plain_out.size() == 1 && zero_out.size() == 1 && plain_out[0].quality == rolled && zero_out[0].quality == rolled);
        assert(plain_seed.low == quality_seed.low && zero_seed.low == quality_seed.low);
    }
    // At most 6 items (FUN_0055a6d0's max) however many picks.
    tables.treasure["Lots"] = { .picks = 9, .items = { { "hp1", 1 } } };
    {
        std::vector<Drop> out;
        roll_drops(tables, "Lots", 1, rng, out);
        assert(out.size() == 6);
    }
    // A chest round places each drop as it's rolled (FUN_0055a550): one refused
    // isn't made or counted, and the round's first quality is the first made one's.
    {
        tables.treasure["Chest A"] = { .picks = -2, .items = { { "hax", 1 }, { "rin", 1 } } };
        Rng chest_seed{ 31 };
        std::vector<Drop> out;
        int asked = 0;
        const int first = chest_round(tables, "Chest A", chest_seed, out, 2, [&](const Drop&, int) { return ++asked != 1; });
        assert(asked == 2 && out.size() == 1 && out[0].code == "rin" && first == made_quality(tables, "rin", 2));
    }
    // More players: NoDrop 1 of 2 at /players 3 (n = 2) is 1 * 1/4 / (3/4)
    // = 0, so every pick drops.
    for (int i = 0; i < 50; ++i) {
        std::vector<Drop> out;
        roll_drops(tables, "Half", 1, rng, out, 3);
        assert(out.size() == 1);
    }
    // Levels move a class on within its group (FUN_00654e00).
    tables.treasure["G A"] = { .group = 7, .level = 1, .next = "G B" };
    tables.treasure["G B"] = { .group = 7, .level = 10, .next = "G C" };
    tables.treasure["G C"] = { .group = 7, .level = 20 };
    assert(tc_upgrade(tables, "G A", 0) == "G A" && tc_upgrade(tables, "G A", 9) == "G A" && tc_upgrade(tables, "G A", 10) == "G B");
    assert(tc_upgrade(tables, "G A", 99) == "G C" && tc_upgrade(tables, "G B", 5) == "G B");
    // Negative picks (the Countess): each entry in turn by its weight, no
    // NoDrop, never past the weights' total.
    tables.treasure["Countess"] = { .picks = -4, .nodrop = 5, .items = { { "Gold", 1 }, { "hp1", 2 }, { "rin", 1 } } };
    tables.treasure["Cpot"] = { .picks = -2, .items = { { "hp1", 1 } } };
    {
        std::vector<Drop> out;
        roll_drops(tables, "Countess", 1, rng, out);
        assert(out.size() == 4 && out[0].code == "gld" && out[1].code == "hp1" && out[2].code == "hp1" && out[3].code == "rin");
        out.clear();
        roll_drops(tables, "Cpot", 1, rng, out);
        assert(out.size() == 1);
    }
    // Chests: act 1's A below a third of the way from the Blood Moor (1)
    // to Catacombs 4 (11), B below two thirds, else C.
    assert(chest_tc(0, 0, 1, 1, 11) == "Act 1 Chest A" && chest_tc(0, 1, 4, 1, 11) == "Act 1 (N) Chest B");
    assert(chest_tc(0, 2, 7, 1, 11) == "Act 1 (H) Chest C");
    // Shrines: the exchanges come back as boosts; LevelMin holds rows back.
    std::vector<ShrineRow> rows(6);
    for (int row = 1; row < 6; ++row) rows[std::size_t(row)] = { .code = row, .effectclass = row == 4 ? 2 : row == 5 ? 3 : 4, .level_min = row == 3 ? 99 : 1 };
    rows[2].effectclass = 2;
    for (int i = 0; i < 200; ++i) {
        Rng object_rng{ std::uint32_t(i) };
        assert(roll_shrine(rows, 1, 2, object_rng) == 2);                                // health: 2, or 4 -> 2
        const int any = roll_shrine(rows, 0, 2, object_rng);
        assert(any >= 1 && any <= 3);
    }
    // Preset shrines 574..579 (FUN_0054f0d0): low + rand(high - low) on the
    // unit seed, 4 / 5 as 2; a one-kind row draws nothing.
    for (std::uint32_t seed = 1; seed < 300; ++seed) {
        Rng unit_seed{ seed };
        const int kind = preset_shrine(574, unit_seed);
        assert(kind == 2 || kind == 3);
        assert(unit_seed.low != seed);
        Rng other{ seed };
        const int ranged = preset_shrine(576, other);
        assert(ranged >= 8 && ranged <= 10);
        Rng fixed{ seed };
        assert(preset_shrine(579, fixed) == 14 && fixed.low == seed);
        Rng low_row{ seed };
        const int healing = preset_shrine(578, low_row);
        assert(healing >= 1 && healing <= 3);
    }
    Rng first{ 1 }, second{ 1 };                           // low 1791398751: & 3 = 3, % 3 = 0
    assert(preset_shrine(574, first) == 2 && preset_shrine(576, second) == 8);
    Rng none{ 1 };
    assert(preset_shrine(573, none) == -1 && preset_shrine(580, none) == -1);
    // Recharges set to max (over-max life comes down); the skill shrine's
    // +2 whatever its Arg0; sounds, states and resets by Code.
    std::int64_t shrine_life = 900, shrine_mana = 10;
    shrine_recharge({ .code = 1 }, shrine_life, 800, shrine_mana, 50);
    assert(shrine_life == 800 && shrine_mana == 50);
    assert((shrine_boost({ .code = 12, .arg0 = 5 }, 0) == std::vector<std::pair<int, int>>{ { 127, 2 } }));
    assert((shrine_boost({ .code = 7, .arg0 = 200, .arg1 = 200 }, 150) == std::vector<std::pair<int, int>>{ { 19, 300 }, { 25, 200 } }));
    assert(shrine_sound(1) == "shrine_refill" && shrine_sound(10) == "shrine_resistlightning" && shrine_sound(20) == "shrine_portal" && shrine_sound(23).empty());
    assert(shrine_state(8) == "shrine_resist_fire" && shrine_state(14) == "shrine_stamina" && shrine_state(5).empty() && shrine_state(16).empty());
    assert(shrine_reset_frames(5) == 6001 && shrine_reset_frames(0) == 0);
    // Chests: traps and locks by the classic area level, a unit seed of
    // 1..0xfffe; a locked chest drops twice, others are empty a quarter of
    // the time; a sparkling one tries up to 11 rounds for a magic item.
    int traps = 0, locks = 0, empty = 0;
    for (int i = 0; i < 4000; ++i) {
        Rng chest_rng{ std::uint32_t(i) };
        const auto chest = roll_chest(1, true, chest_rng);                              // 5 % traps, 8 % locks at MonLvl1 1
        assert(chest.trap >= 0 && chest.trap <= 8 && chest.seed >= 1 && chest.seed <= 0xfffe);
        traps += chest.trap > 0; locks += chest.locked;
        int rounds = 0;
        open_container(4, 5, true, false, chest_rng, [&](int) { ++rounds; return 2; });
        assert(rounds == 2);
        rounds = 0;
        open_container(4, 5, false, false, chest_rng, [&](int) { ++rounds; return 2; });
        empty += rounds == 0;
        rounds = 0;
        open_container(4, 455, false, true, chest_rng, [&](int forced) { assert(forced == 4 || forced == 6); ++rounds; return 2; });
        assert(rounds == 11);
    }
    assert(traps > 120 && traps < 290 && locks > 220 && locks < 430 && empty > 850 && empty < 1150);
    Rng shelf_rng{ 1 };
    const auto shelf = open_container(26, 179, false, false, shelf_rng, [](int) { return 0; });
    assert(shelf.extra.size() == 1 && (shelf.extra[0] == "tsc" || shelf.extra[0] == "isc" || shelf.extra[0] == "tbk" || shelf.extra[0] == "ibk"));
    // Trap 8's undead: zombies (mummies in act 2) or a skeleton family by
    // its first id; else a flying scimitar, nothing in act 1.
    assert(trap_undead({ 19, 7, 2 }, 0) == 5);                           // fallen1, zombie3 first
    assert(trap_undead({ 19, 172 }, 0) == 170 && trap_undead({ 98 }, 1) == 96 && trap_undead({ 7 }, 1) == 234);
    assert(trap_undead({ 19 }, 0) == -1 && trap_undead({}, 2) == 234);
    // The trap event's swaps (FUN_005817a0): act 1 has no lightning / nova
    // trap, poison only in the Tower Cellar 5; undead to firebolt from act 4.
    assert(trap_on_level(1, 2) == 2 && trap_on_level(4, 39) == 2 && trap_on_level(4, 40) == 4 && trap_on_level(3, 8) == 2);
    assert(trap_on_level(3, 25) == 3 && trap_on_level(8, 74) == 8 && trap_on_level(8, 75) == 2 && trap_on_level(5, 2) == 5);
    // An object's blast (FUN_005dfa00; tools/emu/blast.py has game.exe's
    // word on these): life (256ths), level, dexterity, defense, the object's
    // seed, the damage (0 a miss).
    {
        struct Case { std::int64_t life; int level, dex, defense; std::uint32_t low, high; int damage; };
        static constexpr Case kBlasts[] = {
            { 9, 33, 7, 120, 0x18072e8cu, 0x7ce42c82u, 0 },
            { 468611, 56, 16, 1090, 0x9755d4c1u, 0xf1fd42a2u, 18408 },
            { 472863, 4, 28, 138, 0xf8130c42u, 0x6c0fd4f5u, 35715 },
            { 61, 54, 0, 161, 0xbe3edc0au, 0x552b82f6u, 14 },
            { 378521, 65, 12, 2045, 0x96c8da19u, 0xda711448u, 29909 },
            { 3, 96, 227, 1503, 0x1622bd79u, 0x705fca16u, 46 },
            { 322593, 83, 101, 0, 0x678a5aa3u, 0x83868a29u, 36687 },
            { 499623, 59, 295, 186, 0x84c81999u, 0xc7038069u, 0 },
            { 107989, 8, 201, 818, 0x7c240d49u, 0xd037cdffu, 9586 },
        };
        for (const auto& blast : kBlasts) {
            Rng seed{ blast.low };
            seed.high = blast.high;
            assert(object_blast(blast.life, blast.level, blast.dex, blast.defense, seed) == blast.damage);
        }
        assert(blast_taken(10000, 10, 50) == 3720 && blast_taken(1000, 10, 0) == 0 && blast_taken(1000, 0, -50) == 1500 && blast_taken(1000, 0, 100) == 0);
    }
    // The gem shrine: the first gem with a better grade gives it (FUN_00582c40); with none, a chipped one.
    tables.item_base["gcv"].better_gem = "gfv";
    tables.item_base["gpv"].better_gem = "non";
    std::vector<d2d::d2s::Item> inv(2);
    inv[0].code = "gpv"; inv[1].code = "gcv"; inv[0].panel = inv[1].panel = 1;
    Rng gold_rng{ 5 };
    const auto raised = gem_shrine(tables, inv, gold_rng, [](const std::string&) { return true; });
    assert(raised.code == "gfv" && raised.taken == 1);
    inv.pop_back();
    const auto chipped = gem_shrine(tables, inv, gold_rng, [](const std::string&) { return true; });
    assert(chipped.code.starts_with("gc") && !chipped.taken);
    // Doors (FUN_00581d40): closed opens; open closes, or sticks while occupied.
    assert(door_mode(0, true) == 2 && door_mode(2, false) == 0 && door_mode(2, true) == 5);
    assert(door_mode(5, true) == -1 && door_mode(5, false) == 0 && door_mode(1, false) == -1);
    // An 0x8000 object in the doorway: 4, for good; locked (6) opens only with a key.
    assert(door_mode(2, false, true) == 4 && door_mode(5, true, true) == 4 && door_mode(4, false) == -1);
    assert(door_mode(6, false) == -1 && door_mode(6, false, false, true) == 2);
    assert(object_sound(15, 2) == 2568 && object_sound(13, 0) == 2564 && object_sound(15, 1) == 0 && object_loop(37, 0) > 0 && object_loop(12, 3) > 0);   // object_door_wood_open, object_door_metal_close; a torch, a fountain loop
    // The Gibbet's call (FUN_004cb460): FUN_006416d0's range, less the half sizes (the Gibbet's 3, a
    // player's 2), the smaller plus twice the larger, halved; under 0x14, in mode 0, once.
    assert(unit_range(0, 0, 3, 2) == 0 && unit_range(10, 4, 3, 2) == 9 && unit_range(-4, 10, 3, 2) == 9 && unit_range(-30, 0, 3, 2) == 28);
    assert(unit_range(21, 0, 3, 2) == 19 && unit_range(22, 0, 3, 2) == 20);
    const int gibbet = object_ids::kGibbet;
    assert(object_call(gibbet, 0, 19, false) == sound_ids::kCainHelp && object_call(gibbet, 0, 20, false) == 0);
    assert(object_call(gibbet, 0, 0, true) == 0 && object_call(gibbet, 1, 0, false) == 0 && object_call(gibbet + 1, 0, 0, false) == 0);
    // A well: half the maxima back, capped; nothing short, no drink.
    std::int64_t life = 10, mana = 100, stamina = 0;
    assert(well_drink(life, 100, mana, 100, stamina, 40) && life == 60 && mana == 100 && stamina == 20);
    life = 100; stamina = 40;
    assert(!well_drink(life, 100, mana, 100, stamina, 40));
    // A stand's item: a base up to its level; a rack's with bitfield1 & 2
    // if one of 6 tries finds it.
    tables.item_base["lea"].level = 3; tables.item_base["gth"].level = 60;
    tables.item_base["big"].bitfield1 = 2;
    tables.stand_bases[0] = { "lea", "gth" };
    tables.stand_bases[1] = { "hax", "big" };
    Rng stand_rng{ 9 };
    assert(stand_item(tables, false, 5, stand_rng) == "lea" && stand_item(tables, false, 2, stand_rng).empty() && stand_item(tables, true, 5, stand_rng) == "big");
    int trapped = 0;
    for (int i = 0; i < 1000; ++i) { Rng trap_rng{ std::uint32_t(i) }; trapped += roll_trap(40, trap_rng) > 0; }   // 10 % at MonLvl1 40
    assert(trapped > 60 && trapped < 140);
    // FUN_00558200: the player's own level, at least 1. The +4 past 5 is
    // Charsi's imbue (FUN_00579d60), not the scroll's ilvl.
    assert(player_ilvl(0) == 1 && player_ilvl(5) == 5 && player_ilvl(6) == 6 && player_ilvl(8) == 8);
    // Charsi's imbue (FUN_00579d60): a normal / superior / low item of a
    // base with bitfield1 & 1 comes back rare, ilvl clvl + 4 past 5.
    tables.item_base["hax"].bitfield1 = 1;
    // A rare takes its names and affixes off the own seed (FUN_005c1bf0), so the tables need some.
    tables.prefixes = { {}, { .level = 1, .group = 1, .frequency = 1, .spawnable = true, .rare = true, .itypes = { "axe" } } };
    tables.suffixes = { {}, { .level = 1, .group = 2, .frequency = 1, .spawnable = true, .rare = true, .itypes = { "axe" } } };
    tables.rare_prefix_names = { { .itypes = { "axe" } } };
    tables.rare_suffix_names = { { .itypes = { "axe" } } };
    d2d::d2s::Item axe{ .code = "hax", .quality = 2 };
    assert(imbuable(tables, axe));
    // Made as a drop (FUN_00558d90 -> FUN_00555230): two game seed steps, the first its unit seed (the fingerprint).
    auto two_steps = rng;
    const auto fingerprint = two_steps.next();
    two_steps.next();
    const auto imbued = imbue_item(tables, axe, 8, rng);
    assert(imbued.code == "hax" && imbued.quality == 6 && imbued.ilvl == 12 && !imbuable(tables, imbued));
    assert(rng.low == two_steps.low && rng.high == two_steps.high && imbued.uid == fingerprint);
    Rng imbue_low{ 1 };
    assert(imbue_item(tables, axe, 5, imbue_low).ilvl == 5);
    {   // Its record's +0x80 (FUN_00579d60): 2 for a plain item, no ethereal draw; 4 for an ethereal one, ethereal
        // with its stats (FUN_00556ca0), not the flag copied onto a plain roll (CodeRabbit on #815).
        auto tough = tables;
        tough.item_base["hax"].durability = 40;
        int plain_eth = 0;
        for (std::uint32_t seed = 1; seed <= 400; ++seed) {
            Rng game_seed{ seed };
            const auto made = imbue_item(tough, axe, 30, game_seed);
            plain_eth += made.ethereal || made.max_durability < 40;      // no ethereal stats either (its halved 21)
        }
        assert(plain_eth == 0);
        auto eth_axe = axe;
        eth_axe.ethereal = true;
        for (std::uint32_t seed = 1; seed <= 50; ++seed) {
            Rng game_seed{ seed };
            const auto made = imbue_item(tough, eth_axe, 30, game_seed);
            assert(made.ethereal && made.max_durability == 40 / 2 + 1);
        }
    }
    {   // A class item's staff mods (FUN_005c1260 -> FUN_005c0f90): the record's +0x80 bit 0x20, which the imbue sets (0x57a047),
        // makes the item level the percent add. The count roll starts that much higher (a zero count becomes one) and each skill
        // level roll half of it, so an imbued wand always has a class skill and mostly high ones; a drop of the same level has
        // none three times in ten. tools/emu/imbue_oracle.py (FUN_00579d60 from its entry) agrees
        // with this rule on the class-item imbues it was run on; the numbers here pin d2d's arithmetic, not the game's.
        auto wands = tables;
        wands.item_info["wnd"].type = "wand";
        wands.item_info["wnd"].kind = 2;
        wands.item_base["wnd"].level = 1;
        wands.item_base["wnd"].durability = 15;
        wands.item_base["wnd"].bitfield1 = 1;
        wands.types["wand"].staff_mods = 2;
        wands.types["wand"].equiv = { "weap", "" };
        wands.class_first_skill[2] = 66;
        wands.prefixes[1].itypes.push_back("wand");
        wands.suffixes[1].itypes.push_back("wand");
        wands.rare_prefix_names[0].itypes.push_back("wand");
        wands.rare_suffix_names[0].itypes.push_back("wand");
        const d2d::d2s::Item wand{ .code = "wnd", .quality = 2 };
        // One wand, 600 seeds, a drop and an imbue of the same item level: how many roll no class skill, how many
        // class skills and how many of them are level 3.
        struct Tally { int none = 0, skills = 0, top = 0; };
        auto tally = [&](int clvl, Tally& drop, Tally& imbue) {
            for (std::uint32_t seed = 1; seed <= 600; ++seed) {
                auto count = [](const d2d::d2s::Item& made, Tally& into) {
                    int skills = 0;
                    for (const auto& prop : made.props)
                        if (prop.stat == d2d::d2s::kSingleSkill) { ++skills; into.top += prop.value == 3; }
                    into.skills += skills;
                    into.none += skills == 0;
                };
                Rng drop_game{ seed }, imbue_game{ seed };
                Rng drop_unit{ drop_game.next() }, drop_own{ drop_game.next() };
                const auto imbue_made = imbue_item(wands, wand, clvl, imbue_game);
                const auto drop_made = generate_item(wands, "wnd", imbue_made.ilvl, 6, drop_own, &drop_unit, nullptr, false, 0, 0, false, kNoEthereal);
                assert(drop_made.ilvl == imbue_made.ilvl);
                count(drop_made, drop); count(imbue_made, imbue);
            }
        };
        Tally drop_all, imbue_all;
        tally(56, drop_all, imbue_all);                                  // ilvl 56 + 4 = 60
        std::printf("wand staff mods over 600 seeds: drop none %d skills %d top %d; imbue none %d skills %d top %d\n", drop_all.none,
                    drop_all.skills, drop_all.top, imbue_all.none, imbue_all.skills, imbue_all.top);
        assert(drop_all.none > 120 && imbue_all.none == 0);              // 31 % of drops roll no staff mod; a +60 add makes every imbue roll one
        assert(imbue_all.skills > drop_all.skills && imbue_all.top > drop_all.top * 2);
        // The exact tallies pin the arithmetic: a level roll that adds the whole item level, not half, gives far more level 3s.
        assert(imbue_all.skills == 1557 && imbue_all.top == 610);
        // A low item level: the add is small, so rand(100) + add still falls to 30 or below now and then, and the game's rule
        // (0x5c0ffa) lifts that zero count to one because the add is not 0. A drop has no add and keeps it.
        Tally low_drop, low_imbue;
        for (int clvl : { 1, 3, 5 }) tally(clvl, low_drop, low_imbue);
        std::printf("wand staff mods at clvl 1, 3, 5: drop none %d skills %d; imbue none %d skills %d top %d\n", low_drop.none, low_drop.skills,
                    low_imbue.none, low_imbue.skills, low_imbue.top);
        assert(low_drop.none > 100 && low_imbue.none == 0);
        assert(low_imbue.skills == 2547 && low_imbue.top == 279);
    }
    axe.quality = 4;
    assert(!imbuable(tables, axe));
    // FUN_0062c590: flag 0x1000 refused; a throwable type only in a classic game.
    axe.quality = 2;
    axe.flags = kItemNoService;
    assert(!imbuable(tables, axe));
    axe.flags = 0;
    tables.item_info["hax"].type = "taxe";
    tables.types["taxe"].throwable = true;
    assert(imbuable(tables, axe, true) && !imbuable(tables, axe, false));
    tables.item_info["hax"].type.clear();
    // FUN_0062c770 / FUN_0062c6a0: broken, flag 0x1000 or item_numsockets refuse.
    tables.item_base["hax"].gem_sockets = 3;
    tables.item_info["hax"].type = "axe";
    tables.types["axe"].max_sock = { 3, 3, 3 };
    tables.item_base["hax"].nameable = true;
    assert(socketable(tables, axe) && nameable(tables, axe));
    axe.flags = 0x100;
    assert(!socketable(tables, axe) && !nameable(tables, axe));
    axe.flags = kItemNoService;
    assert(!socketable(tables, axe) && !nameable(tables, axe));
    axe.flags = 0;
    axe.props = { { 194, 0, 2 } };
    assert(!socketable(tables, axe) && nameable(tables, axe));
    std::printf("half drops: %d of 1000, %d magic or better\n", dropped, magic);
    std::puts("ok");
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
