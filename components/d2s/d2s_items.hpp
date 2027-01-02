// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp .d2s item-list parser (1.10+ saves, versions 92..96).
//
// The player's items follow the header/quest/waypoint/stat/skill sections
// as "JM" <u16 count>, then `count` items. Each item is an LSB-first
// bitstream starting with its own "JM", padded to a byte; items with
// filled sockets are followed by those socketed items (not counted).
// The layout, as game.exe reads a save's item (FUN_0062cbe0, compact items
// FUN_0062a970; docs/research/re/d2s-items.md), checked on 19 real 1.14d
// saves (every list ends exactly on the next "JM" — test_d2s):
//   16 "JM" | 32 flags (bit 4 identified, 11 socketed, 16 ear, 21 simple,
//   22 ethereal, 24 personalized, 26 runeword) | 10 version | 3 location
//   (0 stored, 1 equipped, 2 belt, 4 cursor, 6 socketed) | 4 body slot |
//   4 column | 4 row | 3 panel (1 inventory, 4 cube, 5 stash) |
//   32 code (4 chars) | 3 filled sockets
//   extended (not simple): 32 seed | 7 ilvl | 4 quality | 1(+3) picture |
//   1(+11) class affix | quality data (normal: a charm's 1 + 11, a body
//   part's 10, a tome's 5) | runeword 16 |
//   name 7-bit chars to 0 | 1 realm flag (+3 words) | armour: 11
//   defence-10 | armour/weapon: 8 maxdur (+9 durability when non-zero; 8
//   before save version 0x60) |
//   stackable: 9 qty | socketed: 4 | set: 5 list flags | property
//   list(s), each ending in 0x1ff.
// Property widths come from ItemStatCost.txt (Save Param Bits, Save Bits,
// Save Add); some stats pull the next ones along (17/18 enhanced damage,
// elemental min/max/length runs).
#pragma once

#include <txt.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace d2d::d2s {

struct ItemProp { int stat = 0, param = 0, value = 0; };

// Item::location, the save's 3 bits: where the item is.
namespace item_location {
inline constexpr int kStored = 0;      // in a grid: Item::panel says which
inline constexpr int kEquipped = 1;    // worn: Item::slot says where
inline constexpr int kBelt = 2;        // Item::column is the belt box
inline constexpr int kGround = 3;
inline constexpr int kCursor = 4;
inline constexpr int kSocketed = 6;
}  // namespace item_location

// Item::panel, the save's 3 bits: the grid a stored item is in.
namespace item_panel {
inline constexpr int kInventory = 1;
inline constexpr int kTrade = 3;       // a player's own offer in a trade (page 2); never in a save
inline constexpr int kCube = 4;
inline constexpr int kStash = 5;
}  // namespace item_panel

// Item::slot, the save's 4 bits: where an equipped item is worn
// (BodyLocs.txt's rows: head, neck, tors, rarm, larm, rrin, lrin, belt,
// feet, glov), then the weapon switch's two hands.
namespace body_location {
inline constexpr int kHead = 1;
inline constexpr int kNeck = 2;
inline constexpr int kTorso = 3;
inline constexpr int kRightArm = 4;
inline constexpr int kLeftArm = 5;
inline constexpr int kRightRing = 6;
inline constexpr int kLeftRing = 7;
inline constexpr int kBelt = 8;
inline constexpr int kFeet = 9;
inline constexpr int kGloves = 10;
inline constexpr int kRightArmSwitch = 11;
inline constexpr int kLeftArmSwitch = 12;
inline constexpr int kFirst = kHead;      // the body's slots, kFirst..kLast
inline constexpr int kLast = kGloves;
}  // namespace body_location

struct Item {
    std::string code;                  // "hax", "ear" for ears
    int  location = 0, slot = 0, column = 0, row = 0, panel = 0;   // item_location, body_location, grid cell, item_panel
    bool identified = false, socketed = false, ethereal = false,
         personalized = false, runeword = false, simple = false;
    int  quality = 2;                  // 1 low .. 8 crafted; 2 = normal
    int  ilvl = 0, defense = -1, quantity = -1, sockets = 0;
    int  durability = 0, max_durability = 0;   // max 0: indestructible / none
    int  set_id = -1, unique_id = -1;
    int  qsub = 0;                     // low (0 crude..3) / superior subtype; a normal body part's 10 bits (FUN_00629df0)
    // 0x6283f0: its picture read.
    int  picture = -1;                 // ItemTypes InvGfx index (rings, charms, jewels ...)
    int  prefix = 0, suffix = 0;       // magic: MagicPrefix/MagicSuffix row (0 = none)
    int  rare1 = 0, rare2 = 0;         // rare/crafted name: RarePrefix/RareSuffix IDs
    std::array<int, 6> affixes{};      // rare/crafted: prefix, suffix, prefix, ... (0 = none)
    int  runeword_id = -1;
    // 0x628340, 0x628370: its owner read and set.
    std::string owner;                 // personalized
    std::uint32_t uid = 0;                    // the item's seed (FUN_0062cbe0 seeds the unit with it); 0 in a packet
    std::vector<ItemProp> props;       // main list, runeword list appended
    std::vector<ItemProp> set_props;   // set bonus lists (active by pieces worn)
    std::vector<Item>     socketed_items;
    // What the writer needs to put the item back bit for bit (d2s_write.hpp):
    // the flag word as read (the named flags above win over it), the item
    // version, the class-specific affix (-1 none), the runeword's 4 extra
    // bits, a tome's 5 bits (-1 none), the set's list flags, where the runeword list starts in
    // `props` and how long each set list is; an ear's class, level and name.
    int id = -1;                       // the game's unit id while it's in play (not saved)
    bool wielded = false;              // the inventory's wielded id (+0x1c) is this item's (not saved)
    bool charm_short = false;          // an inventory charm short of its requirements at the last settle (not saved)
    int set_on = 0;                    // its set lists switched on (bit = list), as FUN_00663a20 last set them while worn; 0 as made or loaded (not saved)
    bool lists_worn = false;           // worn at the last requirements pass: a piece not is going on (set_lists_going_on; not saved)
    bool fresh = false;                // made this game, not loaded since: a low weapon's base damage is FUN_005c2d40's (not saved)
    int ethereal_mods = 0;             // an ethereal weapon's extra x1.5s, one per cube mod (FUN_00660240 -> FUN_0065e4d0; not saved)
    std::uint32_t set_stamp = 0;       // the order its stats last went on, its set's list rebuilt with it (rules::stats_on; not saved)
    bool set_list_freed = false;       // its set's list freed by a piece's break, till a piece's stats go on again (rules::free_set_list; not saved)
    int  replenish_in = 0;             // frames to its timer 3 (FUN_00562d30: a replenishing item's next point), 0 none (not saved)
    // Its unit seed (+0x20) as its making in play left it (rules::item_seed),
    // not saved: a loaded item's starts again from uid (FUN_0062cbe0 at 0x62cd16).
    std::uint32_t seed_low = 0, seed_high = 0;
    bool seed_kept = false;
    std::uint32_t flags = 0;
    // 0x627f50: the class affix read.
    int version = 101, class_affix = -1, rw_extra = 0, tome = -1, set_lists = 0;
    bool charm_prefix = false;         // a normal charm's 1 bit: its 11 are the prefix (set) or the suffix
    std::size_t main_props = 0;
    std::vector<std::size_t> set_list_sizes;
    // 0x6283d0: the ear level read.
    int ear_class = 0, ear_level = 0;
    // A compact questdiffcheck item's difficulty (stat 0x164, -1 none) and
    // the realm data a save may give an item (2 or 3 words).
    int quest_difficulty = -1;
    std::vector<std::uint32_t> realm;
};

// An item's stat 0x164 (questitemdifficulty: the difficulty a questdiffcheck
// quest item was made in, FUN_00557ab0): a compact item's field, else its
// props'; -1 none.
[[nodiscard]] inline int quest_difficulty_of(const Item& item) {
    if (item.quest_difficulty >= 0) return item.quest_difficulty;
    for (const auto& prop : item.props) if (prop.stat == 356) return prop.value;
    return -1;
}

// What the parser needs from the excel tables.
struct ItemTables {
    // save_bits_109 / save_add_109: the "1.09-Save Bits" / "1.09-Save Add"
    // columns (record +0x1a / +0x20), what a save below version 0x5d reads.
    struct Stat { int save_bits = 0, save_add = 0, param_bits = 0, csv_bits = 0, save_bits_109 = 0, save_add_109 = 0, csv_param = 0; bool csv_signed = false; };
    std::vector<Stat> stats;                        // by ItemStatCost ID
    std::unordered_set<std::string> armor, weapons, stackable;
    std::unordered_set<std::string> compact;        // misc.txt compactsave: written short (simple)
    std::unordered_set<std::string> quest_difficulty;   // quest and questdiffcheck (ItemsTxt +0x12a / +0x12b)
    // Normal quality's extra bits (FUN_0062cbe0, by FUN_00629bb0 on the
    // item's type then its type2): ItemTypes row 13 (charm), and row 40
    // (body part) but not row 7 (a player's), and rows 22 (scroll) or 18
    // (book): their 5 bits. Empty without ItemTypes.
    std::unordered_set<std::string> charms, body_parts, books;
    std::unordered_set<std::string> pictured;       // whose ItemTypes row has VarInvGfx (+0x23): a picture is written
    static constexpr int kCharmType = 13, kBodyPartType = 40, kPlayerBodyPartType = 7, kScrollType = 22, kBookType = 18;
    int max_level = 99;   // Experience.txt MaxLvl's Amazon: the most a written skill byte holds (write_save)

    static ItemTables from(const txt::Table& isc, const txt::Table& armor_t,
                           const txt::Table& weapons_t, const txt::Table& misc_t,
                           const txt::Table* itemtypes = nullptr) {
        ItemTables item_tables;
        // ItemTypes rows by Code and each row's Equiv1 / Equiv2; a type "is
        // a" row when it is it or a parent is (at most 64 steps, as D2's walk).
        std::unordered_map<std::string, int> type_rows;
        std::vector<std::array<int, 2>> type_parents;
        if (itemtypes) {
            const auto c_code = itemtypes->col("Code"), c_equiv1 = itemtypes->col("Equiv1"), c_equiv2 = itemtypes->col("Equiv2");
            for (std::size_t type_row = 0; type_row < itemtypes->size(); ++type_row)
                if (const auto type_code = itemtypes->get(type_row, c_code); !type_code.empty()) type_rows.emplace(std::string(type_code), int(type_row));
            type_parents.resize(itemtypes->size());
            for (std::size_t type_row = 0; type_row < itemtypes->size(); ++type_row) {
                const auto equiv1 = type_rows.find(std::string(itemtypes->get(type_row, c_equiv1)));
                const auto equiv2 = type_rows.find(std::string(itemtypes->get(type_row, c_equiv2)));
                type_parents[type_row] = { equiv1 == type_rows.end() ? -1 : equiv1->second, equiv2 == type_rows.end() ? -1 : equiv2->second };
            }
        }
        const auto is_a = [&](std::string_view type_code, int ancestor) {
            const auto found = type_rows.find(std::string(type_code));
            if (found == type_rows.end()) return false;
            std::vector<int> pending{ found->second };
            for (std::size_t next = 0; next < pending.size() && next < 64; ++next) {
                if (pending[next] == ancestor) return true;
                for (const int parent : type_parents[std::size_t(pending[next])]) if (parent >= 0) pending.push_back(parent);
            }
            return false;
        };
        const auto c_id = isc.col("ID"), c_b = isc.col("Save Bits"),
                   c_a = isc.col("Save Add"), c_p = isc.col("Save Param Bits"),
                   c_c = isc.col("CSvBits"), c_old_bits = isc.col("1.09-Save Bits"), c_old_add = isc.col("1.09-Save Add"),
                   c_csv_param = isc.col("CSvParam"), c_csv_signed = isc.col("CSvSigned");
        auto num = [](std::string_view text) { return text.empty() ? 0 : std::stoi(std::string(text)); };
        for (std::size_t row = 0; row < isc.size(); ++row) {
            const auto id = isc.get(row, c_id);
            if (id.empty()) continue;
            const auto stat_id = std::size_t(num(id));
            if (stat_id >= item_tables.stats.size()) item_tables.stats.resize(stat_id + 1);
            item_tables.stats[stat_id] = { num(isc.get(row, c_b)), num(isc.get(row, c_a)), num(isc.get(row, c_p)),
                           num(isc.get(row, c_c)), num(isc.get(row, c_old_bits)), num(isc.get(row, c_old_add)),
                           num(isc.get(row, c_csv_param)), num(isc.get(row, c_csv_signed)) != 0 };
        }
        auto codes = [&](const txt::Table& tab, auto& into) {
            for (std::size_t row = 0; row < tab.size(); ++row) {
                const std::string code(tab.get(row, "code"));
                into.insert(code);
                if (tab.get(row, "stackable") == "1") item_tables.stackable.insert(code);
                if (tab.get(row, "compactsave") == "1") item_tables.compact.insert(code);
                if (!tab.get(row, "quest").empty() && tab.get(row, "quest") != "0" && !tab.get(row, "questdiffcheck").empty()
                    && tab.get(row, "questdiffcheck") != "0")
                    item_tables.quest_difficulty.insert(code);
                const auto type = tab.get(row, "type"), type2 = tab.get(row, "type2");
                const auto item_is = [&](int ancestor) { return is_a(type, ancestor) || is_a(type2, ancestor); };
                if (const auto type_row = type_rows.find(std::string(type)); type_row != type_rows.end()
                    && num(itemtypes->get(std::size_t(type_row->second), "VarInvGfx")) != 0) item_tables.pictured.insert(code);
                if (item_is(kCharmType)) item_tables.charms.insert(code);
                if (item_is(kBodyPartType) && !item_is(kPlayerBodyPartType)) item_tables.body_parts.insert(code);
                if (item_is(kScrollType) || item_is(kBookType)) item_tables.books.insert(code);
            }
        };
        std::unordered_set<std::string> misc;
        codes(armor_t, item_tables.armor); codes(weapons_t, item_tables.weapons); codes(misc_t, misc);
        return item_tables;
    }
};

// ItemStatCost rows: 0..15 the character's own (Stats::values), the rest
// the ones d2d reads off items, skills and states (the Stat column in
// words; the row's name where it isn't obvious).
enum StatId { kStr = 0, kEne = 1, kDex = 2, kVit = 3, kStatPts = 4, kSkillPts = 5,
              kLife = 6, kMaxLife = 7, kMana = 8, kMaxMana = 9, kStamina = 10,
              kMaxStamina = 11, kLevel = 12, kExp = 13, kGold = 14, kGoldBank = 15,
              kArmorPercent = 16,                    // item_armor_percent: enhanced defense
              kMaxDamagePercent = 17, kMinDamagePercent = 18,   // item_maxdamage_percent, item_mindamage_percent
              kToHit = 19, kToBlock = 20,
              kMinDamage = 21, kMaxDamage = 22, kSecondaryMinDamage = 23, kSecondaryMaxDamage = 24,   // one-handed, two-handed
              kDamagePercent = 25, kManaRecovery = 26,
              kManaRecoveryBonus = 27, kStaminaRecoveryBonus = 28, kLastExperience = 29, kNextExperience = 30,
              kArmorClass = 31, kArmorClassVsMissile = 32, kArmorClassVsHandToHand = 33,
              kNormalDamageReduction = 34, kMagicDamageReduction = 35, kDamageResist = 36, kMagicResist = 37, kMaxMagicResist = 38,
              kFireResist = 39, kLightningResist = 41, kColdResist = 43, kPoisonResist = 45,
              kFireMinDamage = 48, kFireMaxDamage = 49, kLightningMinDamage = 50, kLightningMaxDamage = 51,
              kMagicMinDamage = 52, kMagicMaxDamage = 53, kColdMinDamage = 54, kColdMaxDamage = 55, kColdLength = 56,
              kPoisonMinDamage = 57, kPoisonMaxDamage = 58, kPoisonLength = 59,
              kLifeDrainMinDamage = 60, kManaDrainMinDamage = 62,   // life / mana steal
              kStunLength = 66, kVelocityPercent = 67, kAttackRate = 68, kOtherAnimRate = 69,
              kQuantity = 70, kDurability = 72, kMaxDurability = 73,
              kHitPointRegeneration = 74,           // hpregen: replenish life
              kMaxDurabilityPercent = 75, kMaxLifePercent = 76, kMaxManaPercent = 77,
              kAttackerTakesDamage = 78,
              kGoldFind = 79, kMagicFind = 80,      // item_goldbonus, item_magicbonus
              kKnockback = 81, kAddExperience = 85, kReducedPrices = 87, kLightRadius = 89,
              kRequirementPercent = 91, kLevelRequirement = 92,   // item_req_percent, item_levelreq
              kFasterAttackRate = 93, kFasterMoveVelocity = 96, kFasterGetHitRate = 99,
              kPoisonOverrideLength = 101,          // skill_poison_override_length: Venom replaces poison length
              kFasterBlockRate = 102,
              kFasterCastRate = 105,
              kSingleSkill = 107,                   // item_singleskill: +n to one skill (param)
              kBypassUndead = 103, kBypassDemons = 104, kBypassBeasts = 106,   // skill_bypass_*: the blow's record flags 0x100 / 0x200 / 0x400
              kCurseResistance = 109,               // curse_resistance (Fade's): a curse's length less that %, none at 100
              kPoisonLengthReduction = 110,         // item_poisonlengthresist
              kNormalDamage = 111, kStupidity = 113,
              kIgnoreTargetDefense = 115,           // item_ignoretargetac
              kTargetDefensePercent = 116,          // item_fractionaltargetac: -n% target defense
              kPreventHeal = 117, kHalfFreezeDuration = 118, kToHitPercent = 119,
              kDemonDamagePercent = 121,            // item_demondamage_percent
              kUndeadDamagePercent = 122,           // item_undeaddamage_percent
              kDemonToHit = 123, kUndeadToHit = 124,   // item_demon_tohit, item_undead_tohit
              kAllSkills = 127, kAttackerTakesLightningDamage = 128, kThornsPercent = 131,
              kBoneArmor = 132, kBoneArmorMax = 133,
              kOpenWounds = 135, kCrushingBlow = 136, kKickDamage = 137, kDeadlyStrike = 141,
              kAbsorbFirePercent = 142, kAbsorbFire = 143, kAbsorbLightningPercent = 144, kAbsorbLightning = 145,
              kAbsorbMagicPercent = 146, kAbsorbMagic = 147, kAbsorbColdPercent = 148, kAbsorbCold = 149,
              kItemSlow = 150,                      // item_slow: a slow on the unit it strikes or that strikes it (aura event 19 / 27)
              kIndestructible = 152, kCannotBeFrozen = 153, kStaminaDrainPercent = 154,
              kReanimate = 155,                     // item_reanimate: param the MonStats row a kill rises as, value its chance
              kItemPierce = 156, kItemMagicArrow = 157, kItemExplosiveArrow = 158,
              kThrowMinDamage = 159, kThrowMaxDamage = 160, kHandOfAthena = 161,   // skill_handofathena: Slow Missiles' % of a CanSlow missile's velocity
              kSkillStaminaPercent = 162, kPassiveStaminaPercent = 163,   // skill_staminapercent (a state's), skill_passive_staminapercent: op 1 onto maxstamina
              kSkillConcentration = 164,            // skill_concentration (the Concentration aura's): % a swing isn't cut by a hit
              kSkillPierce = 166,
              kSkillArmorPercent = 171, kFade = 181, kArmorOverridePercent = 182,
              kChargedSkill = 204,                  // item_charged_skill: param skill << 6 | level, value charges << 8 | left
              kArmorPerLevel = 214, kMaxDamagePerLevel = 218, kMaxDamagePercentPerLevel = 219, kToHitPerLevel = 224,
              kDeadlyStrikePerLevel = 250,          // the per-level ones in eighths
              kPoisonCount = 326, kPierceIndex = 328,   // pierce_idx: a player's skill commands counted, the seed of its missiles' pierce charges
              kPassiveFireMastery = 329, kPassiveLightningMastery = 330, kPassiveColdMastery = 331, kPassivePoisonMastery = 332,   // EType order
              kPassiveFirePierce = 333, kPassiveLightningPierce = 334, kPassiveColdPierce = 335, kPassivePoisonPierce = 336,
              kPassiveCriticalStrike = 337, kPassiveDodge = 338, kPassiveAvoid = 339, kPassiveEvade = 340,
              kPassiveMasteryMeleeToHit = 342, kPassiveMasteryMeleeDamage = 343, kPassiveMasteryMeleeCritical = 344,
              kPassiveMasteryThrowToHit = 345, kPassiveMasteryThrowDamage = 346, kPassiveMasteryThrowCritical = 347,
              kPassiveWeaponBlock = 348,
              kQuestItemDifficulty = 356, kPassiveMagicMastery = 357 };

namespace detail {
struct Bits {
    std::span<const std::byte> bytes;
    std::size_t pos = 0;   // in bits
    // The save's version (header +4), what game.exe's version checks read
    // (FUN_0062cbe0's last argument); a client reads packets as 0x60.
    // 0x62e410: a packet's header at 0x60.
    std::uint32_t file_version = 0x60;
    std::uint32_t read(int count) {
        std::uint32_t value = 0;
        for (int i = 0; i < count; ++i, ++pos) {
            if ((pos >> 3) >= bytes.size()) throw std::runtime_error("d2s items: read past end");
            value |= std::uint32_t((std::uint8_t(bytes[pos >> 3]) >> (pos & 7)) & 1) << i;
        }
        return value;
    }
};

// A stat's widths in this save (FUN_0062cbe0 / FUN_0062ac80): the record's
// +0x19 + n save bits, +0x1c + 4n save add and +0x24 + 4n param bits, n 1
// below version 0x5d (the 1.09 columns; +0x28 is no column, 0 in every row).
struct Width { int bits = 0, add = 0, param = 0; };
[[nodiscard]] inline Width width(const ItemTables::Stat& stat, std::uint32_t file_version) {
    if (file_version < 0x5d) return { stat.save_bits_109, stat.save_add_109, 0 };
    return { stat.save_bits, stat.save_add, stat.param_bits };
}
// The item fields FUN_0062cbe0 reads with a stat row's widths, not a fixed
// count: defence (row 31), max durability (73), durability (72, 8 bits
// below version 0x60, its add still the row's) and the socket count (194,
// no add). 1.14d's rows give 11 less 10, 8, 9 and 4.
// A row the table lacks, or with no Save Bits, falls back to 1.14d's.
inline constexpr int kNumSocketsRow = 194;   // item_numsockets
[[nodiscard]] inline Width field_width(const ItemTables& item_tables, int row, std::uint32_t file_version) {
    const Width vanilla = row == kArmorClass ? Width{ file_version < 0x5d ? 10 : 11, 10 } : row == kMaxDurability ? Width{ 8, 0 } : row == kDurability ? Width{ 9, 0 } : Width{ 4, 0 };
    Width read = std::size_t(row) < item_tables.stats.size() ? width(item_tables.stats[std::size_t(row)], file_version) : Width{};
    if (!read.bits) read = vanilla;
    if (row == kDurability && file_version < 0x60) read.bits = 8;
    if (row == kNumSocketsRow) read.add = 0;
    return read;
}
// FUN_0062ac80 below version 0x5d: a stat read under its own record's widths
// is kept as its 1.10 neighbour (0x5c / 0x5e as 0x5d, 0x5f / 0x61 as 0x60,
// 0x62 / 100 as 99, 0x65 / 0x67 as 0x66, 0x68 / 0x6a as 0x69). Its
// version < 0x5a / 0x58 cases never run: FUN_0056a090 takes 0x5c up.
[[nodiscard]] inline int stat_109(int stat, std::uint32_t file_version) {
    if (file_version >= 0x5d) return stat;
    switch (stat) {
        case 0x5c: case 0x5e: return 0x5d;
        case 0x5f: case 0x61: return 0x60;
        case 0x62: case 100:  return 99;
        case 0x65: case 0x67: return 0x66;
        case 0x68: case 0x6a: return 0x69;
        default: return stat;
    }
}

inline void props(Bits& bits, const ItemTables& item_tables, std::vector<ItemProp>& out) {
    for (;;) {
        const int id = int(bits.read(9));
        if (id == 0x1ff) return;
        // Stats that carry the next ones with them.
        int run = 1;
        if (id == kMaxDamagePercent || id == kFireMinDamage || id == kLightningMinDamage || id == kMagicMinDamage) run = 2;
        if (id == kColdMinDamage || id == kPoisonMinDamage) run = 3;
        for (int stat = id; stat < id + run; ++stat) {
            if (std::size_t(stat) >= item_tables.stats.size() || item_tables.stats[std::size_t(stat)].save_bits == 0)
                throw std::runtime_error("d2s items: unknown stat " + std::to_string(stat));
            const auto read = width(item_tables.stats[std::size_t(stat)], bits.file_version);
            const int param = read.param ? int(bits.read(read.param)) : 0;
            out.push_back({ stat_109(stat, bits.file_version), param, int(bits.read(read.bits)) - read.add });
        }
    }
}

// `net`: the item as a game.exe host sends it (0x9c / 0x9d, FUN_0062e430
// with is_save 0; net-packets.md "The item bitstream on the wire"): no JM,
// ground items (modes 3 / 5) at x 16, y 16 bits in place of the grid
// fields, no seed, no realm flag after the name, no stat lists while
// unidentified, gold's amount right after a simple gld's code (1 bit: 32
// or 12; no socket count, FUN_0062a970), its
// socketed items in packets of their own. Ground x / y go to `ground`.
struct NetPlace { int x = -1, y = -1, gold = 0; };
// The save's version (header +4); 0x60 (1.14d) when it's too short to say.
inline std::uint32_t save_version(std::span<const std::byte> save) {
    if (save.size() < 8) return 0x60;
    return std::uint32_t(std::uint8_t(save[4])) | std::uint32_t(std::uint8_t(save[5])) << 8
         | std::uint32_t(std::uint8_t(save[6])) << 16 | std::uint32_t(std::uint8_t(save[7])) << 24;
}
// A save's realm data: a bit, then 2 words past save version 86, a third
// past 93 (FUN_0062cbe0, FUN_0062a970).
inline void realm(Bits& bits, Item& parsed) {
    if (bits.file_version > 86 && bits.read(1))
        for (std::uint32_t word = 0; word < (bits.file_version > 93 ? 3u : 2u); ++word) parsed.realm.push_back(bits.read(32));
}
inline Item item(Bits& bits, const ItemTables& item_tables, NetPlace* net = nullptr, int depth = 0) {
    if (!net && (bits.pos % 8 || bits.read(16) != 0x4d4a)) throw std::runtime_error("d2s items: missing JM");
    // 0x62ae20: the header read once more for its code and place.
    Item parsed;
    const std::uint32_t flags = bits.read(32);
    parsed.flags = flags;
    parsed.identified   = flags >> 4 & 1;  parsed.socketed = flags >> 11 & 1;
    const bool ear  = flags >> 16 & 1; parsed.simple   = flags >> 21 & 1;
    parsed.ethereal     = flags >> 22 & 1; parsed.personalized = flags >> 24 & 1;
    parsed.runeword     = flags >> 26 & 1;
    parsed.version = int(bits.read(10));          // item data +0x30 (FUN_0062a970 -> FUN_0062a6c0)
    parsed.location = int(bits.read(3));
    // FUN_0062cbe0 puts either pair on the item's static path: FUN_00620470 x, FUN_006204c0 y
    // (0x62cc7b / 0x62cc8a for the 16-bit pair, 0x62cc3e / 0x62cc4d for column and row).
    if (net && (parsed.location == 3 || parsed.location == 5)) {
        net->x = int(bits.read(16)); net->y = int(bits.read(16));
    } else {
        parsed.slot = int(bits.read(4));
        parsed.column = int(bits.read(4)); parsed.row = int(bits.read(4)); parsed.panel = int(bits.read(3));
    }
    int filled = 0;
    if (ear) {
        parsed.code = "ear";
        parsed.ear_class = int(bits.read(3)); parsed.ear_level = int(bits.read(7));
        while (const auto letter = bits.read(7)) parsed.owner.push_back(char(letter));
    } else {
        for (int i = 0; i < 4; ++i) {
            const char letter = char(bits.read(8));
            if (letter != ' ' && letter != '\0') parsed.code.push_back(letter);
        }
        if (parsed.simple && net && parsed.code == "gld") net->gold = int(bits.read(bits.read(1) ? 32 : 12));
    }
    // A compact item (FUN_0062a970, ears included) has no socket count:
    // after the ear fields or 4-byte code (+ net gold), a questdiffcheck
    // quest item carries its difficulty (save version > 92), then the
    // realm data (is_save and save version > 86).
    if (parsed.simple || ear) {
        if (bits.file_version > 92 && item_tables.quest_difficulty.contains(parsed.code) && item_tables.stats.size() > kQuestItemDifficulty) {
            const auto& stat = item_tables.stats[kQuestItemDifficulty];
            parsed.quest_difficulty = int(bits.read(stat.save_bits)) - stat.save_add;
        }
        if (!net) realm(bits, parsed);
    } else {
        filled = int(bits.read(3));
        if (!net) parsed.uid = bits.read(32);
        parsed.ilvl = int(bits.read(7)); parsed.quality = int(bits.read(4));
        if (bits.read(1)) parsed.picture = int(bits.read(3));
        if (bits.read(1)) parsed.class_affix = int(bits.read(11));   // class-specific auto affix
        const bool named = !net || parsed.identified;                 // else the host leaves the names out (FUN_0062cbe0 cases 4..9)
        switch (parsed.quality >= 1 && parsed.quality <= 9 ? parsed.quality : 2) {
            case 1: case 3: parsed.qsub = int(bits.read(3)); break;
            case 4: if (named) { parsed.prefix = int(bits.read(11)); parsed.suffix = int(bits.read(11)); } break;
            case 5: if (named) parsed.set_id = int(bits.read(12)); break;
            case 7: if (named) parsed.unique_id = int(bits.read(12)); break;
            case 6: case 8:
                if (named) { parsed.rare1 = int(bits.read(8)); parsed.rare2 = int(bits.read(8)); }
                for (auto& affix : parsed.affixes) affix = bits.read(1) ? int(bits.read(11)) : 0;
                break;
            case 9: if (named) { parsed.rare1 = int(bits.read(8)); parsed.rare2 = int(bits.read(8)); } break;
            case 2:   // a charm (identified, or a save's): 1 bit, then 11; a body part not a player's: 10; a book or scroll: 5
                if (item_tables.charms.contains(parsed.code) && named) {
                    parsed.charm_prefix = bits.read(1) != 0;
                    (parsed.charm_prefix ? parsed.prefix : parsed.suffix) = int(bits.read(11));
                    }
                    if (item_tables.body_parts.contains(parsed.code)) parsed.qsub = int(bits.read(10));
                    if (item_tables.books.contains(parsed.code)) parsed.tome = int(bits.read(5));
                    break;
                default: break;
            }
            if (parsed.runeword) { parsed.runeword_id = int(bits.read(12)); parsed.rw_extra = int(bits.read(4)); }
            if (parsed.personalized) while (const auto letter = bits.read(7)) parsed.owner.push_back(char(letter));
            if (!net) realm(bits, parsed);
            // Defence, max durability, durability, socket count: the rows' widths (field_width).
            if (item_tables.armor.contains(parsed.code)) {
                const auto read = field_width(item_tables, kArmorClass, bits.file_version);
                parsed.defense = int(bits.read(read.bits)) - read.add;
            }
            if (item_tables.armor.contains(parsed.code) || item_tables.weapons.contains(parsed.code)) {
                const auto max_read = field_width(item_tables, kMaxDurability, bits.file_version);
                if ((parsed.max_durability = int(bits.read(max_read.bits)) - max_read.add)) {   // max, then current when max isn't 0
                    const auto read = field_width(item_tables, kDurability, bits.file_version);
                    parsed.durability = int(bits.read(read.bits)) - read.add;
                }
            }
            if (item_tables.stackable.contains(parsed.code)) parsed.quantity = int(bits.read(9));
            if (parsed.socketed) parsed.sockets = int(bits.read(field_width(item_tables, kNumSocketsRow, bits.file_version).bits));
            if (net && !parsed.identified) return parsed;            // no stat lists
            int lists = 0;
            if (parsed.quality == 5) { parsed.set_lists = int(bits.read(5)); for (auto set_list = parsed.set_lists; set_list; set_list &= set_list - 1) ++lists; }
            props(bits, item_tables, parsed.props);
            parsed.main_props = parsed.props.size();
            for (int i = 0; i < lists; ++i) {
                const auto props_before = parsed.set_props.size();
                props(bits, item_tables, parsed.set_props);
                parsed.set_list_sizes.push_back(parsed.set_props.size() - props_before);
            }
            if (parsed.runeword) props(bits, item_tables, parsed.props);
    }
    if (net) return parsed;                                         // its sockets' items come apart
    bits.pos = (bits.pos + 7) & ~std::size_t(7);
    if (filled > 0 && depth > 0) throw std::runtime_error("d2s items: a socketed item with items in it");   // a joiner's save: no chain to run the stack out
    for (int i = 0; i < filled; ++i) parsed.socketed_items.push_back(item(bits, item_tables, nullptr, depth + 1));
    return parsed;
}
}  // namespace detail

// An item from a game.exe host's 0x9c (from +8) or 0x9d (from +13): the
// item, where it lies when on the ground (act subtiles), gold's amount.
// nullopt when the bits run out (a layout d2d doesn't know yet).
struct NetItem { Item item; int x = -1, y = -1, gold = 0; };
inline std::optional<NetItem> parse_net_item(std::span<const std::byte> bits_bytes, const ItemTables& item_tables) {
    detail::Bits bits{ bits_bytes, 0 };
    detail::NetPlace place;
    try {
        auto parsed = detail::item(bits, item_tables, &place);
        if (bits.pos > bits_bytes.size() * 8) return std::nullopt;
        return NetItem{ std::move(parsed), place.x, place.y, place.gold };
    } catch (const std::runtime_error&) {
        return std::nullopt;
    }
}

// Character attributes — the "gf" section at 0x2FD: 9-bit stat id, value
// of ItemStatCost CSvBits width, until 0x1ff; then "if" + 30 skill bytes,
// then the items. Life/mana/stamina (6..11) are 8.8 fixed point.
struct Stats {
    // The save stores ids 0..15; live rules also keep stat 29 (lastexp).
    std::array<std::int64_t, 30> values{};
    std::size_t items_at = 0;           // byte offset of the item list's "JM"
    std::array<std::uint8_t, 30> skills{};   // "if": the class's 30 skills in Skills.txt order, base levels
    // Returns a live stat value, or zero for an id d2d does not keep.
    [[nodiscard]] std::int64_t get(int id) const { return id >= 0 && std::size_t(id) < values.size() ? values[std::size_t(id)] : 0; }
    [[nodiscard]] std::int64_t fixed(int id) const { return get(id) >> 8; }   // life/mana/stamina
};

inline Stats parse_stats(std::span<const std::byte> save, const ItemTables& item_tables) {
    constexpr std::size_t kGf = 0x2FD;
    if (save.size() < kGf + 2 || save[kGf] != std::byte{'g'} || save[kGf + 1] != std::byte{'f'})
        throw std::runtime_error("d2s: no stats section");
    Stats stats;
    detail::Bits bits{ save, (kGf + 2) * 8 };
    for (;;) {   // 0x56a4f0
        const int id = int(bits.read(9));
        if (id == 0x1ff) break;
        if (std::size_t(id) >= item_tables.stats.size() || item_tables.stats[std::size_t(id)].csv_bits == 0)
            throw std::runtime_error("d2s: unknown character stat " + std::to_string(id));
        const auto val = bits.read(item_tables.stats[std::size_t(id)].csv_bits);
        if (id < 16) stats.values[std::size_t(id)] = val;
    }
    const std::size_t items_at = (bits.pos + 7) / 8;              // "if" + 30 bytes follow
    if (items_at + 32 > save.size() || save[items_at] != std::byte{'i'} || save[items_at + 1] != std::byte{'f'})
        throw std::runtime_error("d2s: skills section not after stats");
    for (std::size_t i = 0; i < 30; ++i) stats.skills[i] = std::uint8_t(save[items_at + 2 + i]);
    stats.items_at = items_at + 32;
    return stats;
}

// The player's item list. Throws on anything that doesn't parse cleanly.
inline std::vector<Item> parse_items(std::span<const std::byte> save, const ItemTables& item_tables) {
    // Exactly after the stats + skills sections; the fixed-width scan is
    // only a fallback for tables without CSvBits (unit tests).
    std::size_t offset = 0x2FD;
    try { offset = parse_stats(save, item_tables).items_at; } catch (const std::runtime_error&) {
        for (; offset + 4 <= save.size(); ++offset)
            if (save[offset] == std::byte{'J'} && save[offset + 1] == std::byte{'M'}) break;
    }
    if (offset + 4 > save.size()) throw std::runtime_error("d2s items: no item list");
    const int count = int(std::uint8_t(save[offset + 2])) | int(std::uint8_t(save[offset + 3])) << 8;
    detail::Bits bits{ save, (offset + 4) * 8, detail::save_version(save) };
    std::vector<Item> out;
    for (int i = 0; i < count; ++i) out.push_back(detail::item(bits, item_tables));
    return out;
}

// The corpse list after the player's items (PlrSave2.cpp; read back by
// FUN_00533850): "JM" <u16 corpses>, then per corpse 12 bytes (u32 ?,
// u32 x, u32 y) and its own "JM" item list. `end`: the byte after it.
// A save has at most one corpse.
struct CorpseList { std::size_t begin = 0, end = 0; std::vector<Item> items; bool has = false; };
inline CorpseList parse_corpse(std::span<const std::byte> save, const ItemTables& item_tables) {
    CorpseList corpse;
    const auto items_at = parse_stats(save, item_tables).items_at;
    const int count = int(std::uint8_t(save[items_at + 2])) | int(std::uint8_t(save[items_at + 3])) << 8;
    detail::Bits bits{ save, (items_at + 4) * 8, detail::save_version(save) };
    for (int i = 0; i < count; ++i) detail::item(bits, item_tables);
    corpse.begin = corpse.end = bits.pos / 8;
    if (corpse.begin + 4 > save.size() || save[corpse.begin] != std::byte{'J'} || save[corpse.begin + 1] != std::byte{'M'}) return corpse;
    const int corpses = int(std::uint8_t(save[corpse.begin + 2])) | int(std::uint8_t(save[corpse.begin + 3])) << 8;
    std::size_t corpse_offset = corpse.begin + 4;
    for (int k = 0; k < corpses; ++k) {
        corpse_offset += 12;
        if (corpse_offset + 4 > save.size() || save[corpse_offset] != std::byte{'J'}) throw std::runtime_error("d2s: corpse without items");
        const int item_count = int(std::uint8_t(save[corpse_offset + 2])) | int(std::uint8_t(save[corpse_offset + 3])) << 8;
        detail::Bits corpse_bits{ save, (corpse_offset + 4) * 8, detail::save_version(save) };
        for (int i = 0; i < item_count; ++i) corpse.items.push_back(detail::item(corpse_bits, item_tables));
        corpse_offset = corpse_bits.pos / 8;
        corpse.has = true;
    }
    corpse.end = corpse_offset;
    return corpse;
}

// The merc's items (LoD, after the corpse list; PlrSave2.cpp, written by
// FUN_005699a0, read by FUN_0056ac10): "jf", then with a hired merc (the
// player's hireling pet, FUN_00574ec0(7)) "JM" <u16 count> and its items (what
// it wears: head, torso, the hands). `has`: the "jf" is there; `end`: the byte after the
// section (the golem's "kf").
struct MercList { std::size_t begin = 0, end = 0; std::vector<Item> items; bool has = false; };
inline MercList parse_merc(std::span<const std::byte> save, const ItemTables& item_tables) {
    MercList merc;
    const std::size_t start = parse_corpse(save, item_tables).end;
    merc.begin = merc.end = start;
    if (start + 2 > save.size() || save[start] != std::byte{'j'} || save[start + 1] != std::byte{'f'}) return merc;
    merc.has = true;
    merc.end = start + 2;
    if (start + 6 > save.size() || save[start + 2] != std::byte{'J'} || save[start + 3] != std::byte{'M'}) return merc;
    const int count = int(std::uint8_t(save[start + 4])) | int(std::uint8_t(save[start + 5])) << 8;
    detail::Bits bits{ save, (start + 6) * 8, detail::save_version(save) };
    for (int i = 0; i < count; ++i) merc.items.push_back(detail::item(bits, item_tables));
    merc.end = bits.pos / 8;
    return merc;
}

// The Iron Golem's item (LoD, last, after the merc's: FUN_00569a00 writes it, FUN_0056ae50 reads it): "kf", then 1 and
// the item, or 0. `has`: the "kf" is there; `end`: the byte after the section. An item that doesn't parse throws.
struct GolemItem { std::size_t begin = 0, end = 0; std::optional<Item> item; bool has = false; };
inline GolemItem parse_golem(std::span<const std::byte> save, const ItemTables& item_tables) {
    GolemItem golem;
    const auto merc = parse_merc(save, item_tables);
    golem.begin = golem.end = merc.end;
    if (!merc.has || merc.end + 3 > save.size() || save[merc.end] != std::byte{ 'k' } || save[merc.end + 1] != std::byte{ 'f' }) return golem;
    golem.has = true;
    golem.end = merc.end + 3;
    if (save[merc.end + 2] == std::byte{ 0 }) return golem;
    detail::Bits bits{ save, golem.end * 8, detail::save_version(save) };
    golem.item = detail::item(bits, item_tables);
    golem.end = bits.pos / 8;
    return golem;
}

// Its items alone; empty without the section or a merc.
inline std::vector<Item> parse_merc_items(std::span<const std::byte> save, const ItemTables& item_tables) {
    return parse_merc(save, item_tables).items;
}

}  // namespace d2d::d2s
