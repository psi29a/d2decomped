// SPDX-License-Identifier: GPL-3.0-or-later
#include "compcode.hpp"

#include <txt.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::compcode {

Types::Types(const txt::Table& itemtypes) {
    const auto code = itemtypes.col("Code"), equiv1 = itemtypes.col("Equiv1"),
               equiv2 = itemtypes.col("Equiv2");
    for (std::size_t i = 0; i < itemtypes.size(); ++i)
        if (const auto type_code = itemtypes.get(i, code); !type_code.empty())
            index_.emplace(std::string(type_code), int(i));
    parents_.resize(itemtypes.size());
    for (std::size_t i = 0; i < itemtypes.size(); ++i)
        for (auto equiv : { equiv1, equiv2 })
            if (auto parent = index_.find(std::string(itemtypes.get(i, equiv))); parent != index_.end())
                parents_[i].push_back(parent->second);
}

int Types::index(std::string_view code) const {
    auto found = index_.find(std::string(code));
    return found == index_.end() ? -1 : found->second;
}

bool Types::isa(int type, int ancestor) const {
    if (type == ancestor) return true;
    if (type < 0 || type >= int(parents_.size())) return false;
    for (int parent : parents_[std::size_t(type)]) if (isa(parent, ancestor)) return true;
    return false;
}

int wclass_id(std::string_view token) {
    for (std::size_t i = 1; i < kWClass.size(); ++i)
        if (kWClass[i] == token) return int(i);
    return 1;
}

std::vector<Entry> build(const txt::Table& itemtypes, const txt::Table& weapons,
                                const txt::Table& armor, const txt::Table& misc) {
    const Types types(itemtypes);
    std::vector<Entry> table(0x400);
    table[1].code = "lit"; table[2].code = "med"; table[3].code = "hvy";
    int cursor = 4;
    auto reserved = [](int index) { return index < int(kReservedType.size()) ? int(kReservedType[std::size_t(index)]) : 0; };
    for (const txt::Table* source_table : { &weapons, &armor, &misc }) {   // FUN_00504570's order, one table
        const auto c_code = source_table->col("code"), c_alt = source_table->col("alternategfx"),
                   c_type = source_table->col("type"), c_wc = source_table->col("wclass"),
                   c_wc2 = source_table->col("2handedwclass");
        for (std::size_t row = 0; row < source_table->size(); ++row) {
            std::string code(source_table->get(row, c_alt));
            if (code.empty()) code = source_table->get(row, c_code);
            if (code.empty()) continue;
            const int type = types.index(source_table->get(row, c_type));
            bool known = false;
            for (int i = 0; i < cursor && !known; ++i) known = table[std::size_t(i)].code == code;
            if (known) continue;
            const bool wanted = (types.isa(type, kWeapon) || types.isa(type, kTorso) ||
                                 types.isa(type, kShield) || types.isa(type, kHelm)) &&
                                !types.isa(type, kCirclet);
            if (!wanted) continue;
            int idx = cursor;
            while ((types.isa(reserved(idx), kWeapon) && types.isa(type, kWeapon)) ||
                   (types.isa(reserved(idx), kArmor) && types.isa(type, kArmor)) ||
                   !table[std::size_t(idx)].code.empty())
                ++idx;
            if (idx > 0xfe) idx = cursor;   // D2 falls back to the cursor slot
            table[std::size_t(idx)] = { std::move(code), wclass_id(source_table->get(row, c_wc)),
                                        wclass_id(source_table->get(row, c_wc2)), type,
                                        types.isa(type, kArmor) };
            if (idx == cursor) ++cursor;
        }
    }
    table.resize(0x100);   // appearance bytes are u8; 0xff = empty
    return table;
}

std::string_view weapon_class(int d2s_class, const std::vector<Entry>& table,
                                     std::uint8_t right_hand, std::uint8_t left_hand, std::uint8_t shield) {
    const bool both = right_hand != 0xff && left_hand != 0xff;
    auto claw = [&](int weapon) { return (weapon == 13 || weapon == 14) && d2s_class != 6; };
    int right_class = 0, left_class = 0;
    if (right_hand != 0xff) {
        const auto& entry = table[right_hand];
        right_class = (both || (left_hand == 0xff && shield == 0xff && entry.wclass2 != entry.wclass)) ? entry.wclass2 : entry.wclass;
        if (claw(right_class) || entry.armor) right_class = 0;   // reserved-list wclass, 0 for these slots
    }
    if (left_hand != 0xff) {
        const auto& entry = table[left_hand];
        left_class = both ? entry.wclass2 : entry.wclass;
        if (claw(left_class) || entry.armor) left_class = 0;
    }
    auto id = [&]() -> int {
        if (right_class == 0) return left_class == 0 ? 1 : left_class;
        if (right_class == left_class && (right_class == 6 || right_class == 7)) return right_class;   // bow/xbow pair
        if (right_class == 8) return 8;                         // staff
        if (left_class == 0) return right_class;
        // Dual wield: 1hs(4) 1ht(2) 2hs(5) combos -> 1js/1jt/1ss/1st.
        if (right_class == 4 && left_class == 4) return 11;
        if (right_class == 4 && left_class == 2) return 9;
        if (right_class == 5 && left_class == 2) return 11;
        if (right_class == 2 && left_class == 4) return 12;
        if (left_class == 4 || left_class == 5) {
            if (right_class == 2) return 11;
        } else if (right_class == 2) {
            return left_class == 2 ? 10 : 0;
        }
        if (right_class == 5) return (left_class == 4 || left_class == 5) ? 11 : 0;
        if (right_class == 4) return left_class == 5 ? 11 : 0;
        if (right_class == 13) return left_class == 13 ? 13 : 0;
        if (right_class == 14) return left_class == 14 ? 13 : 0;
        return (right_class == 1 && left_class == 1) ? 1 : 0;
    }();
    return kWClass[std::size_t(id)];
}

std::unordered_map<std::string, Piece> pieces(const txt::Table& weapons, const txt::Table& armor, const txt::Table& misc) {
    std::unordered_map<std::string, Piece> out;
    for (const txt::Table* table : { &weapons, &armor, &misc })
        for (std::size_t row = 0; row < table->size(); ++row) {
            const std::string code(table->get(row, "code"));
            if (code.empty()) continue;
            Piece piece;
            piece.gfx = std::string(table->get(row, "alternategfx"));
            if (piece.gfx.empty()) piece.gfx = code;
            piece.type = std::string(table->get(row, "type")); piece.type2 = std::string(table->get(row, "type2"));
            const auto component = table->get(row, "component");
            piece.component = component.empty() ? 16 : std::atoi(std::string(component).c_str());
            piece.transform = std::atoi(std::string(table->get(row, "Transform")).c_str());
            piece.inv_transform = std::atoi(std::string(table->get(row, "InvTrans")).c_str());
            if (table->get(row, "type") == "circ") piece.component = 16;   // circlets aren't drawn (compcode.md)
            int layer_count = 0;
            for (const char* col : { "Torso", "Legs", "rArm", "lArm", "rSPad", "lSPad" }) {
                // armor.txt's alone, read by name there; weapons and misc items have no layers
                const auto value = table == &armor ? table->get(row, col) : table->get(row, table->col(col));
                piece.tiers[std::size_t(layer_count++)] = value.empty() ? -1 : std::atoi(std::string(value).c_str());
            }
            out.emplace(code, std::move(piece));
        }
    return out;
}

std::unordered_map<std::string, int> gem_colours(const txt::Table& itemtypes, const txt::Table& misc, const txt::Table& gems) {
    const Types types(itemtypes);
    const int gem_type = types.index("gem");
    std::unordered_map<std::string, std::string> type;
    for (std::size_t row = 0; row < misc.size(); ++row) type.emplace(misc.get(row, "code"), misc.get(row, "type"));
    std::unordered_map<std::string, int> out;
    for (std::size_t row = 0; row < gems.size(); ++row) {
        const std::string code(gems.get(row, "code"));
        const auto found = type.find(code);
        if (found != type.end() && types.isa(types.index(found->second), gem_type))
            out.emplace(code, std::atoi(std::string(gems.get(row, "transform")).c_str()));
    }
    return out;
}

int look_index(const std::vector<Entry>& table, std::string_view gfx, std::string_view code) {
    for (std::size_t i = 1; i < table.size() && i < 0xff; ++i)
        if (table[i].code == gfx || table[i].code == code) return int(i);
    return 0;
}

std::array<std::uint8_t, 16> look(const std::vector<Entry>& table, const std::unordered_map<std::string, Piece>& pcs,
                                         const std::vector<Worn>& worn, LookTarget target) {
    if (target == LookTarget::save) return save_look(table, pcs, worn).codes;
    std::array<std::uint8_t, 16> tints;
    tints.fill(0xff);
    for (int lit_layer : { 1, 2, 3, 4, 8, 9 }) tints[std::size_t(lit_layer)] = 1;
    // 0x64f420: the parts the armour draws.
    auto index = [&](const std::string& gfx) -> std::uint8_t {
        for (std::size_t i = 1; i < table.size() && i < 0xff; ++i) if (table[i].code == gfx) return std::uint8_t(i);
        return 0xff;
    };
    each_layer(pcs, worn, [&](int layer, const Worn&, const Piece& piece) {
        if (piece.component == 1) {
            // FUN_0064f500: TR torso, LG legs, RA rArm, LA lArm, S1 rSPad, S2 lSPad (Piece::tiers' order)
            static constexpr int kTier[10] = { 0, 0, 1, 2, 3, 0, 0, 0, 4, 5 };   // TR LG RA LA .. S1 S2
            tints[std::size_t(layer)] = std::uint8_t(1 + piece.tiers[std::size_t(kTier[layer])]);
        } else tints[std::size_t(layer)] = index(piece.gfx);
    });
    return tints;
}

int Colours::at(const std::vector<std::string>& column, int row) const {
    if (row < 0 || std::size_t(row) >= column.size() || column[std::size_t(row)].empty()) return -1;
    for (std::size_t i = 0; i < codes.size(); ++i) if (codes[i] == column[std::size_t(row)]) return int(i);
    return -1;
}

int Colours::of(int quality, int unique_id, int set_id, int pre, int suf, const std::array<int, 6>& rare, int class_affix,
                     const std::string& socket, bool inv) const {
    if (quality == 7) return at(inv ? unique_inv : unique, unique_id);
    if (quality == 5) return at(inv ? set_inv : set, set_id);
    if (quality != 4 && quality != 6) {
        if (const auto found = gem.find(socket); found != gem.end() && found->second >= 0 && found->second < 21) return found->second;
        return at(automod, class_affix - 1);
    }
    const std::array<int, 3> sufs = quality == 4 ? std::array<int, 3>{ suf, 0, 0 } : std::array<int, 3>{ rare[1], rare[3], rare[5] };
    const std::array<int, 3> pres = quality == 4 ? std::array<int, 3>{ pre, 0, 0 } : std::array<int, 3>{ rare[0], rare[2], rare[4] };
    for (int suffix_id : sufs) if (suffix_id > 0) if (const int colour = at(suffix, suffix_id); colour >= 0) return colour;
    for (int prefix_id : pres) if (prefix_id > 0) if (const int colour = at(prefix, prefix_id); colour >= 0) return colour;
    return at(automod, class_affix - 1);   // 1-based: paladin shields' 26/27 are Prismatic/Chromatic (res-all)
}

std::array<std::uint8_t, 16> tints(const std::unordered_map<std::string, Piece>& pcs, const std::vector<Worn>& worn) {
    std::array<std::uint8_t, 16> layers;
    layers.fill(0xff);
    each_layer(pcs, worn, [&](int layer, const Worn& worn_item, const Piece& piece) {
        const int transform = piece.transform;
        layers[std::size_t(layer)] = worn_item.colour < 0 || !tints_with(transform) ? 0xff : std::uint8_t((transform * 32 + worn_item.colour + 1) & 0xff);
    });
    return layers;
}

std::uint16_t ethereal_layers(const std::unordered_map<std::string, Piece>& pcs, const std::vector<Worn>& worn) {
    unsigned layers = 0;
    each_layer(pcs, worn, [&](int layer, const Worn& worn_item, const Piece&) { if (worn_item.ethereal) layers |= 1u << layer; });
    return std::uint16_t(layers);
}

SavedLook save_look(const std::vector<Entry>& table, const std::unordered_map<std::string, Piece>& pcs, const std::vector<Worn>& worn) {
    SavedLook out;
    out.codes.fill(0xff);
    out.tints.fill(0xff);
    const bool crossbow = std::ranges::any_of(worn, &Worn::crossbow);
    const auto right = std::ranges::find(worn, 5, &Worn::hand);
    const auto tint_of_item = [](const Piece& piece, int colour) {
        return colour < 0 || !tints_with(piece.transform) ? std::uint8_t(0xff) : std::uint8_t((piece.transform * 32 + colour + 1) & 0xff);
    };
    each_layer(pcs, worn, [&](int layer, const Worn& worn_item, const Piece& piece) {
        if (piece.component == 1) {
            static constexpr int kTier[10] = { 0, 0, 1, 2, 3, 0, 0, 0, 4, 5 };   // look's
            out.codes[std::size_t(layer)] = std::uint8_t(1 + piece.tiers[std::size_t(kTier[layer])]);
            out.tints[std::size_t(layer)] = tint_of_item(piece, worn_item.colour);
            return;
        }
        // FUN_0063da70: FUN_0063c050's items on RH / LH, any other on its own component (not each_layer's
        // sprite rule, which puts a component-5 item in the left hand on LH)
        const auto layer_index = std::size_t(worn_item.hand != 0 ? worn_item.hand : piece.component);
        const int found = look_index(table, piece.gfx, worn_item.code);
        if (found == 0) {   // FUN_0063da70: the item's own component, not its hand
            out.codes[std::size_t(piece.component)] = out.tints[std::size_t(piece.component)] = 0xff;
            return;
        }
        out.codes[layer_index] = std::uint8_t(found);
        const bool in_hand = worn_item.slot == 4 || worn_item.slot == 5;
        if (crossbow && in_hand && (piece.component == 5 || piece.component == 6) && right != worn.end())
            if (const auto bow = pcs.find(right->code); bow != pcs.end()) {
                const int copy = look_index(table, bow->second.gfx, right->code);
                out.codes[6] = copy == 0 ? std::uint8_t(0xff) : std::uint8_t(copy);
                if (copy == 0) out.tints[6] = 0xff;
            }
        out.tints[layer_index] = tint_of_item(piece, worn_item.colour);
    });
    return out;
}

bool tint_of(std::uint8_t packed, Tint& tint) {
    if (packed == 0xff || packed == 0) return false;
    // 0x62a250: packed so.
    tint.transform = (packed - 1) >> 5; tint.colour = (packed - 1) & 31;
    if (tint.transform == 0) tint.transform = 8;   // the wrap
    return tint.colour < 21 && tints_with(tint.transform);
}

}  // namespace d2d::compcode
