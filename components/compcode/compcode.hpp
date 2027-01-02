// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp composite component table — what a .d2s appearance byte means.
//
// A save's appearance bytes (header 0x88, one per layer HD TR LG RA LA RH
// LH SH S1..S8) are indices into a table game.exe builds at startup
// (FUN_00506000, table at 0x87d838, 12-byte entries). Rebuilt here from
// the same excel data:
//   [0] none, [1..3] "lit" "med" "hvy" (body-part armour tiers), then one
//   entry per distinct graphic code (alternategfx, else code) of every
//   weapon, torso armour, shield and helm (not circlets) in weapons.txt,
//   armor.txt, misc.txt order.
// Placement is not plain append: a cursor walks up from slot 4 and an item
// skips any slot whose *reserved type* (a static per-slot list, 0x72e1e8)
// is in the same category as the item — weapon (ItemTypes 45) or armour
// (50) — or that is already taken. The cursor only advances when an item
// lands on it; a code already present below the cursor is skipped. That
// quirk is why claws sit at 43 ahead of the battle bows at 47.
// Verified 29/29 against equipped items in real 1.14d saves (test_compcode).
// The server builds the same table again for the looks it writes
// (Inventory.cpp FUN_0063d710, 0x96cc68: the same rows and tests, and
// 0x744ca8's reserved types are 0x72e1e8's); test_compcode checks every
// entry against game.exe's (tools/emu/inventory_look.py --dump-table).
// See docs/research/re/compcode.md.
#pragma once

#include <txt.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <string>
#include <string_view>
#include <unordered_map>
#include <vector>

namespace d2d::compcode {

// ItemTypes.txt hierarchy: a type "is a" T if it is T or inherits it
// through Equiv1/Equiv2.
class Types {
public:
    explicit Types(const txt::Table& itemtypes);
    [[nodiscard]] int index(std::string_view code) const;
    // The hierarchy is acyclic (D2's own walk, FUN_00504a20, errors out
    // past 64 pending entries); rows with an empty Code aren't indexed, so
    // an empty Equiv can't alias them.
    [[nodiscard]] bool isa(int type, int ancestor) const;
private:
    std::unordered_map<std::string, int> index_;
    std::vector<std::vector<int>>        parents_;
};

inline constexpr int kWeapon = 45, kArmor = 50, kTorso = 3, kShield = 51,
                     kHelm = 37, kCirclet = 75;

// Composite weapon-class tokens, indexed by D2Comp's weapon-class id
// (table after the layer names in game.exe; count 15 at 0x72e198).
inline constexpr std::array<std::string_view, 15> kWClass = {
    "", "hth", "1ht", "2ht", "1hs", "2hs", "bow", "xbw", "stf",
    "1js", "1jt", "1ss", "1st", "ht1", "ht2",
};
// Item wclass token -> id; empty/unknown is hand-to-hand, as D2 maps
// unmatched codes through {code, n} at 0x72ef68 to 0x72ef30[0] = 1.
int wclass_id(std::string_view token);

struct Entry {
    std::string code;          // DCC component token, e.g. "lit", "hax", "buc"
    int         wclass  = 1;   // weapon-class id held in one hand (0x87d83c)
    int         wclass2 = 1;   // ... held with both hands (0x87e430)
    int         type    = -1;  // ItemTypes index; -1 for lit/med/hvy
    bool        armor   = false;  // is-a Any Armor (shields, helms held)
};

// Reserved type per slot (first dword of each 12-byte record at 0x72e1e8,
// game.exe 1.14d) — the only static data the builder needs.
inline constexpr std::array<std::uint8_t, 283> kReservedType = {
     1,  1,  1,  1, 37, 37, 37, 37, 37, 37, 37,  3,  3,  3,  3,  3,  3,  3,  3,  3,
     3,  3,  3,  3,  3,  3,  3,  2,  2,  2,  2, 16, 16, 16, 15, 15, 15, 19, 19, 19,
    37,  2,  2, 25, 25, 25, 29, 43, 30, 30, 36, 28, 30, 30, 36, 31, 31, 30, 30, 38,
    38, 38, 38, 32, 32, 32, 32, 33, 33, 33, 30, 30, 33, 33, 33, 33, 27, 27, 27, 27,
    26, 26, 26, 26, 28, 34, 28, 28, 34, 31, 34, 34, 35, 35, 43, 29, 30, 36, 24, 38,
    38, 42, 32, 30, 30, 30, 33, 27, 27, 27, 27, 26, 28, 34, 28, 35, 35,  1,  3,  3,
     2,  3, 40, 40, 19, 19, 16, 16, 15, 15, 30, 28, 43, 29,  3, 28, 28, 36, 36, 30,
    30, 32, 32, 33, 33, 33, 34, 34, 32, 33, 24, 24, 26, 26, 36, 28, 28, 28, 28, 28,
    28, 28, 28, 28, 28, 25, 25, 25, 25, 36, 24, 24, 24, 36, 36, 36, 36, 36, 36, 36,
    30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 32, 32, 32, 32, 42, 43,
    42, 43, 33, 33, 33, 33, 33, 33, 33, 33, 33, 33, 34, 34, 34, 34, 34, 34, 26, 26,
    26, 26, 26, 27, 27, 27, 27, 27, 27, 27, 27, 35, 35, 35, 35, 37, 37, 37, 37, 37,
    37, 37,  3,  3,  3,  3,  3,  3,  3,  3,  3,  3,  3,  3,  3,  3,  3,  2,  2,  2,
     2,  2,  2, 16, 16, 16, 16, 16, 15, 15, 15, 15, 15, 19, 19, 19, 19, 19, 37,  2,
     2, 36, 36,
};

std::vector<Entry> build(const txt::Table& itemtypes, const txt::Table& weapons,
                                const txt::Table& armor, const txt::Table& misc);

// Weapon class a composite animates with, from the right-hand, left-hand
// and shield appearance bytes (0xff = empty). Port of FUN_00504af0,
// including its quirks: a lone weapon uses its two-handed class, claws
// only count for the Assassin (d2s class 6), and two claws resolve to
// "ht1". Returns "" for combinations D2 rejects (it then falls back to a
// default composite).
std::string_view weapon_class(int d2s_class, const std::vector<Entry>& table,
                                     std::uint8_t right_hand, std::uint8_t left_hand, std::uint8_t shield);

// What each wearable draws as: armor / weapons / misc.txt `component` (the
// layer: 0 HD, 1 TR, 5 RH, 6 LH, 7 SH, 10 S3, 16 none), its graphic code
// (alternategfx, else code), and body armour's lit / med / hvy tiers
// (Torso, Legs, rArm, lArm, rSPad, lSPad: 0..2). game.exe copies the six
// from the armour's record (FUN_0063d690, +0x116..+0x11b in rArm, lArm,
// torso, legs, rspad, lspad order); look()'s kTier picks them back out as
// FUN_0064f500 does (tools/emu/composit_layers.py).
// Transform / InvTrans: the colormap sets its tint uses on the character /
// in the inventory (compcode.md "Tints").
// 0x6285f0: alternategfx, else the code.
struct Piece { std::string gfx, type, type2; int component = 16, transform = 0, inv_transform = 0; std::array<int, 6> tiers{ -1, -1, -1, -1, -1, -1 }; };
std::unordered_map<std::string, Piece> pieces(const txt::Table& weapons, const txt::Table& armor, const txt::Table& misc);

// A character's look: the save's 16 layer graphics, then their 16 tints, and which of its layers hold an ethereal
// item (bit n: layer n) and whether the shield is Holy Shield's, which no save's header has.
struct Appearance : std::array<std::uint8_t, 32> {
    Appearance() : std::array<std::uint8_t, 32>{} {}
    Appearance(const std::array<std::uint8_t, 32>& saved) : std::array<std::uint8_t, 32>(saved) {}
    std::uint16_t ethereal = 0;
    bool holy_shield = false;
};

// A worn item: its body location, code and colour (Colours::of). `hand`
// is the layer FUN_0063c050 names it for (5 or 6, 0 none). For the save's
// look `crossbow` marks one item when the character's weapon class
// is xbw (FUN_0064f380), which copies RH's item onto LH.
struct Worn { int slot; std::string code; int colour = -1; int hand = 0; bool crossbow = false, ethereal = false; };

// Colours::gem from gems.txt, keeping the codes whose misc.txt type is a
// "gem" (ItemTypes 20: not runes or jewels).
std::unordered_map<std::string, int> gem_colours(const txt::Table& itemtypes, const txt::Table& misc, const txt::Table& gems);

// The layers each worn item draws on, with its piece (look's placement).
template <class F> void each_layer(const std::unordered_map<std::string, Piece>& pcs, const std::vector<Worn>& worn, F&& visit) {
    for (const auto& worn_item : worn) {
        if (worn_item.slot != 1 && worn_item.slot != 3 && worn_item.slot != 4 && worn_item.slot != 5) continue;
        const auto piece = pcs.find(worn_item.code);
        if (piece == pcs.end() || piece->second.component >= 16) continue;
        if (piece->second.component == 1) {
            static constexpr int kLayer[6] = { 1, 2, 3, 4, 8, 9 };   // TR LG RA LA S1 S2
            for (int k = 0; k < 6; ++k)
                if (piece->second.tiers[std::size_t(k)] >= 0) visit(kLayer[k], worn_item, piece->second);
            continue;
        }
        const int layer = worn_item.hand != 0 ? worn_item.hand : piece->second.component == 5 && worn_item.slot == 5 ? 6 : piece->second.component;
        visit(layer, worn_item, piece->second);
    }
}

enum class LookTarget { sprite, save };

// The save's 16 layer codes and 16 tints together (save_look).
struct SavedLook { std::array<std::uint8_t, 16> codes, tints; };
SavedLook save_look(const std::vector<Entry>& table, const std::unordered_map<std::string, Piece>& pcs, const std::vector<Worn>& worn);

// The save's index for an item (FUN_0063d900): the first entry from 1 to
// 0xfe holding its graphic (alternategfx: every 1.14d Items row has one) or
// its code; 0 for none. An item whose code is
// listed ahead of its graphic gets the code's entry: a Halberd (hal, drawn
// as pax) is 34, not 36 (tests/look_index.inc, every Items row).
int look_index(const std::vector<Entry>& table, std::string_view gfx, std::string_view code);

// A character's look from what it
// wears: body locations 1 head, 3 torso, 4 right hand, 5 left hand. Each
// item goes on its component's layer as its graphic's table index (a one-
// hand weapon in the left hand on LH; the save's hands by Worn::hand);
// body armour sets TR LG RA LA S1 S2 to
// lit + its tiers. The save writer (FUN_00568f20, LAB_0056923a)
// initializes all layers to 0xff before overlaying worn equipment.
// For a sprite, the six bare body layers are explicitly lit, and an item
// is its graphic's index; the save's codes are save_look's (FUN_0063e510).
// Checked against the real saves (test_compcode).
std::array<std::uint8_t, 16> look(const std::vector<Entry>& table, const std::unordered_map<std::string, Piece>& pcs,
                                         const std::vector<Worn>& worn, LookTarget target = LookTarget::sprite);

// An item's colour, a Colors.txt index or -1 (FUN_0062c100): a unique's
// UniqueItems chrtransform, a set item's SetItems chrtransform; magic and
// rare items the first suffix with a transformcolor, else the first prefix,
// else the class automod (AutoMagic row id - 1). Any other (crafted too):
// its first socketed item's gems.txt transform if that's a gem, else the
// automod. Uniques and sets by row without separators, affixes by raw row
// (the save's ids).
struct Colours {
    std::vector<std::string> codes;                            // Colors.txt Code, by index
    std::vector<std::string> unique, set, prefix, suffix, automod;
    std::unordered_map<std::string, int> gem;                  // gem code -> gems.txt transform (gem types only)
    std::vector<std::string> unique_inv, set_inv;              // invtransform: a unique's / set item's colour in the inventory
    [[nodiscard]] int at(const std::vector<std::string>& column, int row) const;
    // socket: the first socketed item's code, if the item is socketed;
    // inv: the inventory's colour (FUN_0062c100's last argument).
    [[nodiscard]] int of(int quality, int unique_id, int set_id, int pre, int suf, const std::array<int, 6>& rare, int class_affix,
                         const std::string& socket = {}, bool inv = false) const;
};

// A colormap set exists for Transform 1, 2 and 5..8 (FUN_00600c20).
[[nodiscard]] inline bool tints_with(int transform) { return transform > 0 && transform <= 8 && transform != 3 && transform != 4; }

// Each layer's tint (the d2s header's 16 bytes at 0x98): (Transform x 32
// + colour + 1) & 0xff, 0xff with no colour or Transform 0, 3 or 4.
// Transform 8 wraps below 0x20; tint_of reads it back as game.exe does.
std::array<std::uint8_t, 16> tints(const std::unordered_map<std::string, Piece>& pcs, const std::vector<Worn>& worn);
// The layers an ethereal item draws on, a bit each (Appearance::ethereal).
std::uint16_t ethereal_layers(const std::unordered_map<std::string, Piece>& pcs, const std::vector<Worn>& worn);
// FUN_0063e510 over the worn items in their list order (d2d's item list
// stands in for the inventory's): FUN_0063da70 writes each head or hand
// item's code and then its tint, on RH / LH for FUN_0063c050's items
// (Worn::hand) and on its component for any other, and a FUN_0063d900 miss (0) sets both to
// 0xff on its component's layer instead. With the weapon class xbw,
// FUN_0063d930 runs on each hand item of component 5 or 6 before its tint:
// LH's code is RH's item's, or LH's code and tint 0xff when that's
// unlisted. No 1.14d head or hand item misses with a layer (the quivers'
// component is 16), so the order and the miss show only off its data.
// Body armour: look's tiers, and its tint on each layer it draws.
SavedLook save_look(const std::vector<Entry>& table, const std::unordered_map<std::string, Piece>& pcs, const std::vector<Worn>& worn);

// A tint byte's colormap set and colour; false for none. `packed` is the d2s
// byte; FUN_005066c0 stores it minus one and FUN_005038d0 maps the stored byte:
// Transform 0 is Transform 8's colormaps, colour > 20 and Transforms 3, 4 (and
// 9 up) have none (tools/emu/tint_colormap.py).
struct Tint { int transform = 0, colour = 0; };
bool tint_of(std::uint8_t packed, Tint& tint);

}  // namespace d2d::compcode
