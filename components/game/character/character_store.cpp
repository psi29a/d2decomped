// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for character_store.hpp.
#include "character_store.hpp"

#include "gamedata.hpp"
#include "inventory.hpp"

#include <compcode.hpp>
#include <d2s.hpp>
#include <d2s_items.hpp>
#include <d2s_write.hpp>
#include <item_gen.hpp>
#include <item_price.hpp>
#include <rules.hpp>
#include <save_file.hpp>
#include <wear.hpp>

#include <algorithm>
#include <cctype>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <iterator>
#include <optional>
#include <span>
#include <string>
#include <system_error>
#include <utility>
#include <vector>

namespace d2d::game {

std::string CharacterStore::save(const d2d::d2s::Header& header, const d2d::d2s::Stats& stats, const std::vector<d2d::d2s::Item>& items,
                                 const std::vector<d2d::d2s::Item>* corpse, const std::vector<d2d::d2s::Item>* merc,
                                 const std::optional<d2d::d2s::Item>* golem) const {
    namespace fs = std::filesystem;
    if (!tables) return "no item tables";
    if (header.name.empty() || header.name.find_first_of("/\\.") != std::string::npos) return "bad name";
    const auto file = path(header.name);
    std::vector<char> raw;
    if (std::ifstream file_in(file, std::ios::binary); file_in) raw.assign(std::istreambuf_iterator<char>(file_in), {});
    if (const auto kept = d2d::d2s::unsupported_save_header(std::as_bytes(std::span(raw)))) return kept->refused;   // never over one
    std::vector<std::byte> out;
    try {
        out = d2d::d2s::write_save(std::as_bytes(std::span(raw)), header, stats, items, *tables, corpse, merc, golem);
        const auto back = d2d::d2s::parse_header(out);
        const auto bst = d2d::d2s::parse_stats(out, *tables);
        const auto bitems = d2d::d2s::parse_items(out, *tables);
        if (back.name != header.name || bst.get(d2d::d2s::kLevel) != stats.get(d2d::d2s::kLevel) || bitems.size() != items.size())
            return "the written save didn't read back";
        if (golem && *golem && header.expansion() && !d2d::d2s::parse_golem(out, *tables).item) return "the golem's item didn't read back";
    } catch (const std::exception& error) {
        return std::string("write failed: ") + error.what();
    }
    return replace(file, raw, out);
}

std::string CharacterStore::save_bytes(const std::string& name, std::span<const std::byte> bytes) const {
    if (!tables) return "no item tables";
    if (name.empty() || name.find_first_of("/\\.") != std::string::npos) return "bad name";
    try {
        if (d2d::d2s::parse_header(bytes).name != name) return "the save is another character's";
        std::uint32_t checksum = 0;
        std::memcpy(&checksum, bytes.data() + 0x0c, 4);
        if (checksum != d2d::d2s::save_checksum(bytes)) return "bad checksum";
        d2d::d2s::parse_items(bytes, *tables);
    } catch (const std::exception& error) {
        return std::string("not a save: ") + error.what();
    }
    const auto file = path(name);
    std::vector<char> raw;
    if (std::ifstream file_in(file, std::ios::binary); file_in) raw.assign(std::istreambuf_iterator<char>(file_in), {});
    if (const auto kept = d2d::d2s::unsupported_save_header(std::as_bytes(std::span(raw)))) return kept->refused;
    return replace(file, raw, { bytes.begin(), bytes.end() });
}

std::string CharacterStore::replace(const std::filesystem::path& file, const std::vector<char>& raw, const std::vector<std::byte>& out) const {
    namespace fs = std::filesystem;
    std::error_code error;
    fs::create_directories(dir, error);
    fs::path bak = file;
    bak.replace_extension(".d2s.bak");
    if (!raw.empty() && !fs::exists(bak)) fs::copy_file(file, bak, error);
    if (const auto why = d2d::d2s::write_file_atomic(file, out); !why.empty()) return "couldn't replace " + file.string() + ": " + why;
    return {};
}

namespace {

bool hand(int slot) { return slot == d2d::d2s::body_location::kRightArm || slot == d2d::d2s::body_location::kLeftArm; }

// FUN_0063de60 with requirements skipped (FUN_005606b0's 1): the item's type
// takes the slot (FUN_0062ed50: ItemTypes BodyLoc1 / 2), nothing is worn
// there, and a hand's item goes with what the other hand holds (FUN_0063dd90
// -> FUN_0063dbc0: rules::hands_ok).
bool can_take_slot(const d2d::rules::Tables& tables, const std::vector<d2d::d2s::Item>& items, const d2d::d2s::Item& item, int slot,
                   const d2d::rules::Wearer& wearer) {
    const auto* info = d2d::rules::info_of(tables, item);
    const auto type = info ? tables.types.find(info->type) : tables.types.end();
    if (slot <= 0 || type == tables.types.end() || (type->second.body[0] != slot && type->second.body[1] != slot)) return false;
    for (const auto& worn : items) {
        if (worn.location != d2d::d2s::item_location::kEquipped) continue;
        if (worn.slot == slot) return false;
        if (hand(slot) && worn.slot == d2d::rules::other_side(slot) && !d2d::rules::hands_ok(tables, item, worn, wearer)) return false;
    }
    return true;
}

// Where a start item goes (FUN_00534d60). A beltable one (ItemTypes +0x19,
// FUN_0062bad0) into the belt's box (FUN_0055e9b0 -> FUN_0063c790 ->
// FUN_0063c600: rules::belt_box, the worn belt's boxes); one with a loc onto
// that body slot (FUN_00534bb0 -> FUN_005606b0, can_take_slot). Either, when
// it can't, and the rest go in the inventory's best free spot (FUN_00534b30
// -> FUN_00560200 -> FUN_0063b950: rules::free_spot, the class's Inventory.txt
// grid by FUN_00621050's page 0). No spot there: the item isn't given.
bool place_start_item(const GameData& game_data, const std::vector<d2d::d2s::Item>& items, d2d::d2s::Item& item, int slot,
                      const d2d::rules::Wearer& wearer, int cols, int rows) {
    const auto& tables = game_data.rules;
    if (d2d::rules::beltable(tables, item)) {
        const int boxes = game_data.belts[std::size_t(belt_index(game_data, items))].boxes;
        if (const int box = d2d::rules::belt_box(tables, items, item, boxes); box >= 0) {
            item.location = d2d::d2s::item_location::kBelt; item.column = box; item.row = 0;
            return true;
        }
    } else if (slot > 0 && can_take_slot(tables, items, item, slot, wearer)) {
        item.location = d2d::d2s::item_location::kEquipped; item.slot = slot;
        return true;
    }
    std::vector<const d2d::d2s::Item*> stored;
    for (const auto& carried : items)
        if (carried.location == d2d::d2s::item_location::kStored && carried.panel == d2d::d2s::item_panel::kInventory) stored.push_back(&carried);
    const auto [width, height] = d2d::rules::item_size(tables, item.code);
    const auto [column, row] = d2d::rules::free_spot(tables, stored, cols, rows, width, height, true);
    if (column < 0) return false;
    item.location = d2d::d2s::item_location::kStored; item.panel = d2d::d2s::item_panel::kInventory; item.column = column; item.row = row;
    return true;
}

}  // namespace

// A new character of class `cls` with its CharStats starting gear placed, its save header's look from it.
NewCharacter new_character(const GameData& game_data, int cls, const std::string& name, bool hardcore, bool expansion, d2d::rules::Rng& rng) {
    using namespace d2d::d2s;
    NewCharacter made;
    const auto class_index = std::size_t(std::clamp(cls, 0, 6));
    const auto& start = game_data.class_start[class_index];
    auto& header = made.header;
    header.version = kMaxVersion;
    header.name = name;
    header.cls = std::uint8_t(class_index);
    header.level = 1;
    header.status = std::uint8_t((hardcore ? 0x04 : 0) | (expansion ? 0x20 : 0));
    header.hotkeys.fill(0xffff);
    header.set_look(game_data.starting_gear[class_index]);
    header.difficulty = { 0x80, 0, 0 };
    auto& stats = made.stats;
    stats.values[kStr] = start.str; stats.values[kDex] = start.dex; stats.values[kEne] = start.ene; stats.values[kVit] = start.vit;
    stats.values[kLife] = stats.values[kMaxLife] = std::int64_t(start.vit + start.hpadd) << 8;
    stats.values[kMana] = stats.values[kMaxMana] = std::int64_t(start.ene) << 8;
    stats.values[kStamina] = stats.values[kMaxStamina] = std::int64_t(start.stamina) << 8;   // 0x5706d0
    stats.values[kLevel] = 1;
    int start_skill = -1;
    if (!start.start_skill.empty()) {
        const auto& ids = game_data.skills.class_ids[class_index];
        for (std::size_t i = 0; i < ids.size() && i < stats.skills.size(); ++i)
            if (const auto* skill = game_data.skills.get(ids[i]); skill) {
                auto lower = [](std::string text) { for (auto& letter : text) letter = char(std::tolower(static_cast<unsigned char>(letter))); return text; };
                if (lower(skill->name) == lower(start.start_skill)) { stats.skills[i] = 1; start_skill = ids[i]; }
            }
    }
    // Each slot's count, in slot order, each placed before the next is made (FUN_00534f10 -> FUN_00534d60).
    const auto& layout = game_data.inv_layout[class_index];
    const int cols = layout.cols > 0 ? layout.cols : 10, rows = layout.rows > 0 ? layout.rows : 4;
    const d2d::rules::Wearer wearer{ .cls = int(class_index) };
    for (std::size_t slot = 0; slot < start.items.size(); ++slot)
        for (int k = 0; k < start.items[slot].count; ++k) {
            const auto& entry = start.items[slot];
            auto item = d2d::rules::generate_item(game_data.rules, entry.code, 1, 2, rng);
            if (slot == 0 && start_skill >= 0) item.props.push_back({ d2d::d2s::kSingleSkill, start_skill, 1 });   // FUN_00534c70: each of the first slot's
            if (const auto base = game_data.rules.item_base.find(entry.code); base != game_data.rules.item_base.end() && base->second.stackable)
                item.quantity = std::min(base->second.max_stack, 511);                     // FUN_00534c70: maxstack (FUN_006295b0)
            if (const auto* info = d2d::rules::info_of(game_data.rules, item); info && d2d::rules::type_is(game_data.rules, info->type, "bowq"))
                item.quantity = entry.loc.empty() ? 100 : 250;                             // FUN_00534d60: ItemTypes row 5
            if (place_start_item(game_data, made.items, item, d2d::rules::body_slot(entry.loc), wearer, cols, rows)) made.items.push_back(std::move(item));
        }
    if (!game_data.comp.empty() && !game_data.item_pieces.empty())
        header.set_look(game_data.look_of(made.items, {}, d2d::compcode::LookTarget::save, int(class_index)));
    return made;
}

}  // namespace d2d::game
