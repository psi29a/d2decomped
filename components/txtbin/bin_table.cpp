// SPDX-License-Identifier: GPL-3.0-or-later
#include "bin_table.hpp"

#include <txt.hpp>

#include <algorithm>
#include <cctype>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <iterator>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::txtbin {

namespace {

#include "bin_columns.inc"

bool same_name(std::string_view left, std::string_view right) {
    return std::ranges::equal(left, right, [](char one, char other) { return std::tolower((unsigned char)one) == std::tolower((unsigned char)other); });
}

std::uint32_t field(std::span<const std::byte> record, std::size_t offset, std::size_t bytes) {
    std::uint32_t value = 0;
    std::memcpy(&value, record.data() + offset, bytes);
    return value;
}

// A four-character code as the .txt spells it: the parser pads with spaces (FUN_006bd780's class 2).
std::string code_text(std::uint32_t value) {
    std::string text(reinterpret_cast<const char*>(&value), 4);
    while (!text.empty() && (text.back() == ' ' || text.back() == '\0')) text.pop_back();
    return text;
}

bool key_type(std::uint8_t type) { return type == 0xa || type == 0xc || type == 0xe || type == 0x10 || type == 0x11 || type == 0x12; }

// FUN_006bd780: the field's width by type (0 for those not stored by width).
std::size_t width(std::uint8_t type) {
    switch (type) {
        case 0x2: case 0x8: case 0xb: case 0x13: return 4;
        case 0x3: case 0xf: case 0x14: case 0x16: return 2;
        case 0x4: case 0x5: case 0x6: case 0xd: case 0x15: return 1;
        default: return 0;
    }
}

// The key of row `row` in `owner`'s list, "" outside it (a row of -1: none).
std::string key_at(const Keys& keys, const char* owner, std::uint32_t row, std::size_t bytes) {
    const std::uint32_t none = bytes == 4 ? 0xffffffffu : bytes == 2 ? 0xffffu : 0xffu;
    if (row == none) return {};
    const auto found = keys.find(owner);
    if (found == keys.end() || row >= found->second.size()) return {};
    return found->second[row];
}

// The cell `column` writes for one record (row `row`).
// A calc's bytes from its code buffer, "#" and their hex, up to the op FUN_006c0bc0 ends at (rules::decode_calc
// reads them); "" for no calc (-1, a text that failed to compile).
std::string calc_text(const Sources& sources, std::string_view buffer, std::uint32_t offset) {
    const auto found = sources.code.find(std::string(buffer));
    if (offset == 0xffffffffu || found == sources.code.end() || offset >= found->second.size()) return {};
    const auto& code = found->second;
    std::size_t end = offset;
    while (end < code.size()) {
        const auto opcode = std::uint8_t(code[end]);
        const std::size_t argument = opcode == 1 || opcode == 4 || opcode == 7 ? 1 : opcode == 5 || opcode == 8 ? 2 : opcode == 6 || opcode == 9 ? 4 : 0;
        if (opcode == 0 || opcode == 2 || opcode == 3 || opcode > 0x16) break;
        end += 1 + argument;
    }
    static constexpr char kHex[] = "0123456789abcdef";
    std::string text = buffer == "misscode" ? "#m" : "#";     // misscalc's operands (rules::compile_calc)
    for (std::size_t byte = offset; byte < std::min(end, code.size()); ++byte) {
        text += kHex[std::uint8_t(code[byte]) >> 4];
        text += kHex[std::uint8_t(code[byte]) & 0xf];
    }
    return text;
}

// The keys of a link by owner, the row's key or "" (a row of none, or past the list).
std::string key_or_none(const Keys& keys, std::string_view owner, std::uint32_t row) {
    const auto found = keys.find(std::string(owner));
    if (found == keys.end() || row >= found->second.size()) return {};
    return found->second[row];
}

bool same_key(std::string_view left, std::string_view right) {
    left = left.substr(0, 31);
    right = right.substr(0, 31);
    return same_name(left, right);
}

constexpr std::string_view kCubeQualities[] = { "", "low", "nor", "hiq", "mag", "set", "rar", "uni", "crf", "tmp" };

// A CubeMain input (d2d_cube_compile_cube_input, cube.md "The rows"): u16 flags, u16 the item (0xffff
// any) or type row, u16 a named unique / set item row + 1, u8 quality, u8 qty.
std::string cube_input_text(std::span<const std::byte> input, const Keys& keys) {
    const auto flags = field(input, 0, 2), item = field(input, 2, 2), named = field(input, 4, 2);
    const auto quality = field(input, 6, 1), qty = field(input, 7, 1);
    if (flags == 0) return {};
    std::string text;
    if (flags & 0x40) text = key_or_none(keys, quality == 5 ? "setitems:index" : "uniqueitems:index", named - 1);
    else if (flags & 2) text = key_or_none(keys, "itemtypes:code", item);
    else text = item == 0xffff ? "any" : key_or_none(keys, "items:code", item);
    if (qty) text += ",qty=" + std::to_string(qty);
    if (!(flags & 0x40) && quality > 0 && quality < std::size(kCubeQualities)) text += "," + std::string(kCubeQualities[quality]);
    static constexpr std::pair<std::uint32_t, std::string_view> kWords[] = { { 4, "nos" }, { 8, "sock" }, { 0x10, "eth" }, { 0x20, "noe" }, { 0x80, "upg" },
                                                                            { 0x100, "bas" }, { 0x200, "exc" }, { 0x400, "eli" }, { 0x800, "nru" } };
    for (const auto& [bit, word] : kWords) if (flags & bit) text += "," + std::string(word);
    return text;
}

// A CubeMain output (d2d_cube_compile_cube_output, cube.md): u16 flags, u16 item / type row, u16 named
// row + 1, u8 quality, u8 qty (sockets with sock=), u8 kind (1..3 the portals, 0xfc an item, 0xfd a
// type, 0xfe useitem, 0xff usetype), three prefixes at +0xc, three suffixes at +0x12. Its lvl, plvl,
// ilvl and mods are columns of their own.
std::string cube_output_text(std::span<const std::byte> output, const Keys& keys) {
    const auto flags = field(output, 0, 2), item = field(output, 2, 2), named = field(output, 4, 2);
    const auto quality = field(output, 6, 1), qty = field(output, 7, 1), kind = field(output, 8, 1);
    std::string text;
    switch (kind) {
        case 1: return "Cow Portal";
        case 2: return "Pandemonium Portal";
        case 3: return "Pandemonium Finale Portal";
        case 0xfe: text = "useitem"; break;
        case 0xff: text = "usetype"; break;
        case 0xfd: text = key_or_none(keys, "itemtypes:code", item); break;
        case 0xfc:
            if ((flags & 8) && quality == 5) return key_or_none(keys, "setitems:index", named - 1);   // a set item's name takes nothing after it
            text = (flags & 8) ? key_or_none(keys, "uniqueitems:index", named - 1) : key_or_none(keys, "items:code", item);
            break;
        default: return {};
    }
    if (qty && !(flags & 2)) text += ",qty=" + std::to_string(qty);
    for (std::size_t index = 0; index < 3; ++index)
        if (const auto prefix = field(output, 0xc + 2 * index, 2)) text += ",pre=" + std::to_string(prefix);
    for (std::size_t index = 0; index < 3; ++index)
        if (const auto suffix = field(output, 0x12 + 2 * index, 2)) text += ",suf=" + std::to_string(suffix);
    if (!(flags & 8) && quality > 0 && quality < std::size(kCubeQualities)) text += "," + std::string(kCubeQualities[quality]);
    if (flags & 2) text += ",sock=" + std::to_string(qty);
    if (flags & 0x40) text += ",reg";
    static constexpr std::pair<std::uint32_t, std::string_view> kOutputWords[] = { { 4, "eth" }, { 1, "mod" }, { 0x10, "uns" }, { 0x20, "rem" },
                                                                            { 0x80, "exc" }, { 0x100, "eli" }, { 0x200, "rep" }, { 0x400, "rch" } };
    for (const auto& [bit, word] : kOutputWords) if (flags & bit) text += "," + std::string(word);
    return text;
}

// A type 0x16 / 0x17 / FUN_006336a0 column read back (table-loaders.md "Reading a .bin back"), spelt as
// `txt` where that reads to the same.
std::string function_cell(const Column& column, std::span<const std::byte> record, const Sources& sources, std::optional<std::string_view> txt) {
    const std::string_view link = column.link;
    const Keys& keys = sources.keys;
    if (link == "fn:6117b0") {                             // FUN_006117b0: a string key's id, 0x1506 when none
        const auto id = std::uint16_t(field(record, column.offset, 2));
        if (txt && sources.string_id) {
            const auto found = txt->empty() ? std::nullopt : sources.string_id(*txt);
            const std::uint16_t read = found && *found != 0 ? *found : 0x1506;   // FUN_00524d30's 0 (none, or empty) is 0x1506
            if (read == id) return std::string(*txt);
        }
        if (!sources.string_key || (id == 0x1506 && txt && txt->empty())) return {};
        return sources.string_key(id).value_or(std::string{});   // 0x1506 too: the string game.exe shows
    }
    if (link == "fn:6336a0") {                             // FUN_006336a0: a number, else a skill, montype or state row
        const auto value = std::int32_t(field(record, column.offset, 4));
        if (txt && !txt->empty() && !(txt->front() == '-' || ((*txt)[0] >= '0' && (*txt)[0] <= '9')))
            for (const char* owner : { "skills:skill", "montype:type", "states:state" }) {
                const auto found = keys.find(owner);
                if (found == keys.end()) continue;
                const auto at_row = std::ranges::find_if(found->second, [&](const std::string& key) { return same_key(key, *txt); });
                if (at_row != found->second.end()) {
                    if (at_row - found->second.begin() == value) return std::string(*txt);
                    break;
                }
            }
        if (txt && txt->empty() && value == 0) return {};
        return std::to_string(value);
    }
    const std::uint32_t slot = column.offset;              // a 0x17 function's column number
    if (link == "fn:651150") {                             // FUN_00651150: Sk<n>mode, a monmode code or a monseq name
        if (std::int16_t(field(record, 0x170 + 2u * slot, 2)) < 0) return txt ? std::string(*txt) : std::string{};   // no skill: not read
        const auto mode = std::uint8_t(field(record, 0x180 + slot, 1));
        std::string text = mode == 0xe ? key_or_none(keys, "monseq:sequence", field(record, 0x188 + 2u * slot, 2)) : key_or_none(keys, "monmode:code", mode);
        return txt && same_key(*txt, text) ? std::string(*txt) : text;
    }
    if (link == "fn:657010") {                             // d2d_monstats2_components: up to 12 compcode codes, comma-separated
        const auto count = std::uint8_t(field(record, 0x15 + slot, 1));
        std::string text;
        for (std::uint32_t index = 0; index < count && index < 12; ++index) {
            if (index) text += ',';
            text += key_or_none(keys, "compcode:code", std::uint8_t(field(record, 0x26 + 12u * slot + index, 1)));
        }
        return text;
    }
    if (link == "fn:659990") {                             // FUN_00659990: Place, a superunique (2), monstats (1) or monplace (0) row
        const auto kind = std::uint8_t(field(record, 1, 1));
        const auto row = std::uint32_t(field(record, 2, 2));
        std::string text = key_or_none(keys, kind == 2 ? "superuniques:Superunique" : kind == 1 ? "monstats:Id" : "monplace:code", row);
        if (txt && (same_key(*txt, text) || (txt->empty() && kind == 0 && row == 0))) return std::string(*txt);
        return text;
    }
    if (link == "fn:669080") return cube_input_text(record.subspan(0x14 + 8u * slot, 8), keys);
    if (link == "fn:6690b0") return cube_output_text(record.subspan(0x4c + 0x54u * slot, 0x54), keys);
    return {};
}

std::string cell(const Column& column, std::span<const std::byte> record, std::size_t row, const Sources& sources, bool is_signed,
                 std::optional<std::string_view> txt) {
    if (column.type == 0x16 || column.type == 0x17 || (column.type == 0x19 && std::string_view(column.link).starts_with("fn:")))
        return function_cell(column, record, sources, txt);
    const Keys& keys = sources.keys;
    if (key_type(column.type)) {
        if (column.type == 0xa) return code_text(field(record, column.offset, 4));
        if (column.type == 0x10) {
            const auto* text = reinterpret_cast<const char*>(record.data() + column.offset);
            return std::string(text, strnlen(text, column.size));
        }
        if (column.type == 0x11) return key_at(keys, column.link, field(record, column.offset, 2), 2);   // the row's own link row (FUN_006bd780)
        if (column.type == 0x12) return key_at(keys, column.link, field(record, column.offset, 4), 4);
        return key_at(keys, column.link, std::uint32_t(row), 4);
    }
    switch (column.type) {
        case 0x1: {
            const auto* text = reinterpret_cast<const char*>(record.data() + column.offset);
            return std::string(text, strnlen(text, column.size));
        }
        case 0x2: case 0x8: {
            const std::uint32_t value = field(record, column.offset, 4);
            return is_signed ? std::to_string(std::int32_t(value)) : std::to_string(value);
        }
        case 0x3: {
            const std::uint32_t value = field(record, column.offset, 2);
            return is_signed ? std::to_string(std::int16_t(value)) : std::to_string(value);
        }
        case 0x4: case 0x5: case 0x6: {
            const std::uint32_t value = field(record, column.offset, 1);
            return is_signed ? std::to_string(std::int8_t(value)) : std::to_string(value);
        }
        case 0x1a: return (field(record, column.offset + column.size / 8u, 1) >> (column.size % 8u) & 1) != 0 ? "1" : "0";   // d2d_bits_set: byte n / 8
        case 0x9: return code_text(field(record, column.offset, 4));
        case 0xb: case 0xd: case 0xf: case 0x13: case 0x14: case 0x15: {
            const std::size_t bytes = width(column.type);
            return key_at(keys, column.link, field(record, column.offset, bytes), bytes);
        }
        case 0x19: {
            const std::string_view link = column.link;
            return calc_text(sources, link.substr(5), field(record, column.offset, 4));
        }
        default: return {};
    }
}

// A number spelt as its .txt cell spells the same stored value (-1 or 255 for a byte of 0xff), where it
// does; otherwise as the column reads.
std::string spelt_as(std::string text, const Column& column, std::span<const std::byte> record, std::string_view txt) {
    const std::size_t bytes = column.type == 0x2 || column.type == 0x8 ? 4 : column.type == 0x3 ? 2 : column.type == 0x4 || column.type == 0x5 || column.type == 0x6 ? 1 : 0;
    if (bytes == 0 || txt.empty()) return text;
    long long value = 0;
    const auto* end = txt.data() + txt.size();
    if (std::from_chars(txt.data(), end, value).ptr != end) return text;
    const std::uint32_t stored = field(record, column.offset, bytes);
    const std::uint64_t mask = bytes == 4 ? 0xffffffffu : bytes == 2 ? 0xffffu : 0xffu;
    const long long lowest = -static_cast<long long>(mask / 2) - 1, highest = static_cast<long long>(mask);
    if (value < lowest || value > highest) return text;          // past the field (Misc rarity 999 in a byte): game.exe kept what fits
    return (std::uint64_t(value) & mask) == stored ? std::string(txt) : text;
}

}  // namespace

std::span<const Table> tables() { return kTables; }

// The owners FUN_00612750 and the sounds' loader add by name (their lists' type 0x11), and every table's
// own type 0x11 / 0x12 key column.
bool named_link(std::string_view owner) {
    static constexpr std::string_view kNamed[] = { "monai:AI", "monplace:code", "skills:skill", "events:event", "sounds:Sound" };
    if (std::ranges::find(kNamed, owner) != std::end(kNamed)) return true;
    const auto colon = owner.find(':');
    const Table* table = colon == owner.npos ? nullptr : find(owner.substr(0, colon));
    if (!table) return false;
    const auto key = std::ranges::find_if(table->columns, [&](const Column& column) { return same_name(column.name, owner.substr(colon + 1)) && key_type(column.type); });
    return key != table->columns.end() && (key->type == 0x11 || key->type == 0x12);
}

std::vector<std::string> link_rows(std::vector<std::string> keys, bool by_name) {
    if (!by_name) return keys;
    std::vector<std::string> rows, seen;
    rows.reserve(keys.size());
    for (auto& key : keys) {
        std::string folded = key.substr(0, 31);
        for (auto& letter : folded) letter = char(std::tolower((unsigned char)letter));
        if (std::ranges::find(seen, folded) != seen.end()) continue;
        seen.push_back(std::move(folded));
        rows.push_back(std::move(key));
    }
    return rows;
}

std::vector<std::string> treasure_class_rows(std::span<const std::string> auto_types, std::vector<std::string> classes) {
    std::vector<std::string> rows{ std::string{} };
    for (const auto& type : auto_types)
        for (int level = 3; level <= 96; level += 3) rows.push_back(type + std::to_string(level));
    for (auto& name : classes) rows.push_back(std::move(name));
    return rows;
}

const Table* find(std::string_view name) {
    const auto found = std::ranges::find_if(kTables, [&](const Table& table) { return same_name(table.name, name); });
    return found == std::end(kTables) ? nullptr : &*found;
}

txt::Table game_order(std::span<const std::byte> txt, std::string file) {
    const txt::Table all(txt, true);
    std::vector<std::vector<std::string>> rows;
    rows.reserve(all.size());
    for (std::size_t row = 0; row < all.size(); ++row) {
        if (all.get(row, std::optional<std::size_t>(0)) == "Expansion") continue;
        auto& cells = rows.emplace_back();
        for (std::size_t column = 0; column < all.columns().size(); ++column) cells.emplace_back(all.get(row, std::optional<std::size_t>(column)));
    }
    return txt::Table(all.columns(), std::move(rows), std::move(file));
}

std::vector<std::string> keys_from(const txt::Table& in_game_order, std::string_view column) {
    const auto key_column = in_game_order.col(column);
    std::vector<std::string> keys;
    keys.reserve(in_game_order.size());
    for (std::size_t row = 0; row < in_game_order.size(); ++row) keys.emplace_back(in_game_order.get(row, key_column));
    return keys;
}

// The row count's dword, then the records (table-loaders.md: LoadTxt's .bin path). A header column the
// list lacks keeps the .txt's text, as does a repeat of one (FUN_006bce20 gives each field to the first
// column of its name, a repeat 0x7fff: armor.txt's second mindam and maxdam).
txt::Table read(std::span<const std::byte> bin, const Table& spec, const txt::Table& in_game_order, const Sources& sources, std::string file) {
    if (bin.size() < 4) throw std::runtime_error(std::string(spec.name) + ".bin: no row count");
    const std::uint32_t count = field(bin, 0, 4);
    if ((bin.size() - 4) / spec.record < count) throw std::runtime_error(std::string(spec.name) + ".bin: shorter than its rows");
    const auto& header = in_game_order.columns();
    std::vector<const Column*> by_header;
    by_header.reserve(header.size());
    for (const auto& name : header) {
        const auto found = std::ranges::find_if(spec.columns, [&](const Column& column) { return same_name(column.name, name); });
        const Column* field_for = found == spec.columns.end() ? nullptr : &*found;
        if (field_for && std::ranges::contains(by_header, field_for)) field_for = nullptr;   // a repeat: 0x7fff, not read
        by_header.push_back(field_for);
    }
    // A number's spelling by its column in the .txt: signed where a cell is negative, unsigned where one
    // is past the signed range; the same stored value either way.
    std::vector<bool> is_signed(header.size(), true);
    for (std::size_t column = 0; column < header.size(); ++column) {
        bool negative = false, past = false;
        for (std::size_t row = 0; row < in_game_order.size(); ++row) {
            const auto text = in_game_order.get(row, std::optional<std::size_t>(column));
            if (text.starts_with('-')) negative = true;
            else if (text.size() >= 10 && text > std::string_view("2147483647")) past = true;
        }
        is_signed[column] = negative || !past;
        if (by_header[column] && !negative && (by_header[column]->type == 0x4 || by_header[column]->type == 0x5 || by_header[column]->type == 0x6 || by_header[column]->type == 0x3))
            is_signed[column] = false;
    }
    std::vector<std::vector<std::string>> rows;
    rows.reserve(count);
    for (std::size_t row = 0; row < count; ++row) {
        const bool in_txt = row < in_game_order.size();
        if (in_txt && in_game_order.get(row, std::optional<std::size_t>(0)).empty()) continue;
        const auto record = bin.subspan(4 + row * spec.record, spec.record);
        auto& cells = rows.emplace_back();
        cells.reserve(header.size());
        for (std::size_t column = 0; column < header.size(); ++column) {
            if (by_header[column]) {
                const auto txt_cell = in_txt ? std::optional<std::string_view>(in_game_order.get(row, std::optional<std::size_t>(column))) : std::nullopt;
                auto text = cell(*by_header[column], record, row, sources, is_signed[column], txt_cell);
                if (in_txt) text = spelt_as(std::move(text), *by_header[column], record, in_game_order.get(row, std::optional<std::size_t>(column)));
                cells.push_back(std::move(text));
            }
            else cells.emplace_back(in_txt ? in_game_order.get(row, std::optional<std::size_t>(column)) : std::string_view{});
        }
    }
    return txt::Table(header, std::move(rows), std::move(file));
}

}  // namespace d2d::txtbin
