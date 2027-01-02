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
#include <string>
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
[[nodiscard]] int quest_difficulty_of(const Item& item);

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
                           const txt::Table* itemtypes = nullptr);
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
    std::uint32_t read(int count);
};

// A stat's widths in this save (FUN_0062cbe0 / FUN_0062ac80): the record's
// +0x19 + n save bits, +0x1c + 4n save add and +0x24 + 4n param bits, n 1
// below version 0x5d (the 1.09 columns; +0x28 is no column, 0 in every row).
struct Width { int bits = 0, add = 0, param = 0; };
[[nodiscard]] Width width(const ItemTables::Stat& stat, std::uint32_t file_version);
// The item fields FUN_0062cbe0 reads with a stat row's widths, not a fixed
// count: defence (row 31), max durability (73), durability (72, 8 bits
// below version 0x60, its add still the row's) and the socket count (194,
// no add). 1.14d's rows give 11 less 10, 8, 9 and 4.
// A row the table lacks, or with no Save Bits, falls back to 1.14d's.
inline constexpr int kNumSocketsRow = 194;   // item_numsockets
[[nodiscard]] Width field_width(const ItemTables& item_tables, int row, std::uint32_t file_version);
// FUN_0062ac80 below version 0x5d: a stat read under its own record's widths
// is kept as its 1.10 neighbour (0x5c / 0x5e as 0x5d, 0x5f / 0x61 as 0x60,
// 0x62 / 100 as 99, 0x65 / 0x67 as 0x66, 0x68 / 0x6a as 0x69). Its
// version < 0x5a / 0x58 cases never run: FUN_0056a090 takes 0x5c up.
[[nodiscard]] int stat_109(int stat, std::uint32_t file_version);

void props(Bits& bits, const ItemTables& item_tables, std::vector<ItemProp>& out);

// `net`: the item as a game.exe host sends it (0x9c / 0x9d, FUN_0062e430
// with is_save 0; net-packets.md "The item bitstream on the wire"): no JM,
// ground items (modes 3 / 5) at x 16, y 16 bits in place of the grid
// fields, no seed, no realm flag after the name, no stat lists while
// unidentified, gold's amount right after a simple gld's code (1 bit: 32
// or 12; no socket count, FUN_0062a970), its
// socketed items in packets of their own. Ground x / y go to `ground`.
struct NetPlace { int x = -1, y = -1, gold = 0; };
// The save's version (header +4); 0x60 (1.14d) when it's too short to say.
std::uint32_t save_version(std::span<const std::byte> save);
// A save's realm data: a bit, then 2 words past save version 86, a third
// past 93 (FUN_0062cbe0, FUN_0062a970).
void realm(Bits& bits, Item& parsed);
Item item(Bits& bits, const ItemTables& item_tables, NetPlace* net = nullptr, int depth = 0);
}  // namespace detail

// An item from a game.exe host's 0x9c (from +8) or 0x9d (from +13): the
// item, where it lies when on the ground (act subtiles), gold's amount.
// nullopt when the bits run out (a layout d2d doesn't know yet).
struct NetItem { Item item; int x = -1, y = -1, gold = 0; };
std::optional<NetItem> parse_net_item(std::span<const std::byte> bits_bytes, const ItemTables& item_tables);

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

Stats parse_stats(std::span<const std::byte> save, const ItemTables& item_tables);

// The player's item list. Throws on anything that doesn't parse cleanly.
std::vector<Item> parse_items(std::span<const std::byte> save, const ItemTables& item_tables);

// The corpse list after the player's items (PlrSave2.cpp; read back by
// FUN_00533850): "JM" <u16 corpses>, then per corpse 12 bytes (u32 ?,
// u32 x, u32 y) and its own "JM" item list. `end`: the byte after it.
// A save has at most one corpse.
struct CorpseList { std::size_t begin = 0, end = 0; std::vector<Item> items; bool has = false; };
CorpseList parse_corpse(std::span<const std::byte> save, const ItemTables& item_tables);

// The merc's items (LoD, after the corpse list; PlrSave2.cpp, written by
// FUN_005699a0, read by FUN_0056ac10): "jf", then with a hired merc (the
// player's hireling pet, FUN_00574ec0(7)) "JM" <u16 count> and its items (what
// it wears: head, torso, the hands). `has`: the "jf" is there; `end`: the byte after the
// section (the golem's "kf").
struct MercList { std::size_t begin = 0, end = 0; std::vector<Item> items; bool has = false; };
MercList parse_merc(std::span<const std::byte> save, const ItemTables& item_tables);

// The Iron Golem's item (LoD, last, after the merc's: FUN_00569a00 writes it, FUN_0056ae50 reads it): "kf", then 1 and
// the item, or 0. `has`: the "kf" is there; `end`: the byte after the section. An item that doesn't parse throws.
struct GolemItem { std::size_t begin = 0, end = 0; std::optional<Item> item; bool has = false; };
GolemItem parse_golem(std::span<const std::byte> save, const ItemTables& item_tables);

// Its items alone; empty without the section or a merc.
std::vector<Item> parse_merc_items(std::span<const std::byte> save, const ItemTables& item_tables);

}  // namespace d2d::d2s
