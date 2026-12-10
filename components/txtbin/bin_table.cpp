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
#include <system_error>
#include <utility>
#include <vector>

namespace d2d::txtbin {

namespace {

#include "bin_columns.inc"

bool same_name(std::string_view left, std::string_view right) {
    return std::ranges::equal(left, right, [](char one, char other) { return std::tolower((unsigned char)one) == std::tolower((unsigned char)other); });
}

// A field of `bytes` at `offset`; past the record's end is a column list that doesn't fit the .bin.
std::uint32_t field(std::span<const std::byte> record, std::size_t offset, std::size_t bytes) {
    if (offset + bytes > record.size()) throw std::runtime_error("a column past its record");
    std::uint32_t value = 0;
    std::memcpy(&value, record.data() + offset, bytes);
    return value;
}

// A string field of at most `size` bytes at `offset`, up to its NUL.
std::string text_field(std::span<const std::byte> record, std::size_t offset, std::size_t size) {
    if (offset + size > record.size()) throw std::runtime_error("a column past its record");
    const auto* text = reinterpret_cast<const char*>(record.data() + offset);
    return std::string(text, strnlen(text, size));
}

std::span<const std::byte> window(std::span<const std::byte> record, std::size_t offset, std::size_t size) {
    if (offset + size > record.size()) throw std::runtime_error("a column past its record");
    return record.subspan(offset, size);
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

// A calc's bytes from its code buffer, "#" and their hex, up to the op FUN_006c0bc0 ends at (rules::decode_calc
// reads them); "" for no calc (-1, a text that failed to compile). A calc the buffer can't give (no buffer, an
// offset past it, no end) throws, so the table's .txt is read instead.
std::string calc_text(const Sources& sources, std::string_view buffer, std::uint32_t offset) {
    if (offset == 0xffffffffu) return {};
    const auto found = sources.code.find(std::string(buffer));
    if (found == sources.code.end() || offset >= found->second.size()) throw std::runtime_error("a calc past " + std::string(buffer) + ".bin");
    const auto& code = found->second;
    std::size_t end = offset;
    bool ended = false;
    while (end < code.size()) {
        const auto opcode = std::uint8_t(code[end]);
        const std::size_t argument = opcode == 1 || opcode == 4 || opcode == 7 ? 1 : opcode == 5 || opcode == 8 ? 2 : opcode == 6 || opcode == 9 ? 4 : 0;
        if (opcode == 0 || opcode == 2 || opcode == 3 || opcode > 0x16) { ended = true; break; }
        end += 1 + argument;
    }
    if (!ended) throw std::runtime_error("a calc without its end in " + std::string(buffer) + ".bin");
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
        if (txt && same_key(*txt, text)) return std::string(*txt);
        return text;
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
    if (link == "fn:669080") return cube_input_text(window(record, 0x14 + 8u * slot, 8), keys);
    if (link == "fn:6690b0") return cube_output_text(window(record, 0x4c + 0x54u * slot, 0x54), keys);
    return {};
}

std::string cell(const Column& column, std::span<const std::byte> record, std::size_t row, const Sources& sources, bool is_signed,
                 std::optional<std::string_view> txt) {
    if (column.type == 0x16 || column.type == 0x17 || (column.type == 0x19 && std::string_view(column.link).starts_with("fn:")))
        return function_cell(column, record, sources, txt);
    const Keys& keys = sources.keys;
    if (key_type(column.type)) {
        if (column.type == 0xa) return code_text(field(record, column.offset, 4));
        if (column.type == 0x10) return text_field(record, column.offset, column.size);
        if (column.type == 0x11) return key_at(keys, column.link, field(record, column.offset, 2), 2);   // the row's own link row (FUN_006bd780)
        if (column.type == 0x12) return key_at(keys, column.link, field(record, column.offset, 4), 4);
        return key_at(keys, column.link, std::uint32_t(row), 4);
    }
    switch (column.type) {
        case 0x1: return text_field(record, column.offset, column.size);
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
    if (const auto parsed = std::from_chars(txt.data(), end, value); parsed.ec != std::errc{} || parsed.ptr != end) return text;
    const std::uint32_t stored = field(record, column.offset, bytes);
    const std::uint64_t mask = bytes == 4 ? 0xffffffffu : bytes == 2 ? 0xffffu : 0xffu;
    const long long lowest = -static_cast<long long>(mask / 2) - 1, highest = static_cast<long long>(mask);
    if (value < lowest || value > highest) return text;          // past the field (Misc rarity 999 in a byte): game.exe kept what fits
    if ((std::uint64_t(value) & mask) == stored) return std::string(txt);
    return text;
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

txt::Table as_written(std::span<const std::byte> txt, std::string file) {
    std::string_view rest(reinterpret_cast<const char*>(txt.data()), txt.size());
    std::vector<std::string> header;
    std::vector<std::vector<std::string>> rows;
    bool first = true;
    while (!rest.empty()) {
        const auto newline = rest.find('\n');
        if (newline == rest.npos && !first) break;        // a last row without its CRLF isn't counted (excel.md "The splitter")
        auto line = rest.substr(0, newline);
        rest = newline == rest.npos ? std::string_view{} : rest.substr(newline + 1);
        if (!line.empty() && line.back() == '\r') line.remove_suffix(1);
        std::vector<std::string> cells;
        for (std::size_t at_cell = 0;;) {
            const auto tab = line.find('\t', at_cell);
            cells.emplace_back(line.substr(at_cell, tab == line.npos ? line.npos : tab - at_cell));
            if (tab == line.npos) break;
            at_cell = tab + 1;
        }
        if (first) { header = std::move(cells); first = false; }
        else rows.push_back(std::move(cells));
    }
    return txt::Table(std::move(header), std::move(rows), std::move(file));
}

txt::Table game_order(std::span<const std::byte> txt, std::string file) {
    const auto all = as_written(txt, file);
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

std::string_view txt_name(std::string_view bin) { return same_name(bin, "leveldefs") ? std::string_view("levels") : bin; }

namespace {

std::string excel(std::string_view name, std::string_view kind) { return std::string(R"(data\global\excel\)") + std::string(name) + "." + std::string(kind); }

// A key's column in a table's list, when its records keep the key: a code (type 0xa, the four
// characters) or a string (type 1, UniqueItems' index).
const Column* stored_key(std::string_view table, std::string_view key) {
    const Table* spec = find(table);
    if (!spec) return nullptr;
    const auto found = std::ranges::find_if(spec->columns, [&](const Column& column) { return same_name(column.name, key) && (column.type == 0xa || column.type == 0x1); });
    return found == spec->columns.end() ? nullptr : &*found;
}

// An owner's keys in game.exe's row order ("items" counts through weapons, armor and misc): a key its
// .bin keeps from there, as the game loads it, else from the .txt.
std::vector<std::string> owner_rows(const ReadFile& file, std::string_view owner) {
    const auto colon = owner.find(':');
    if (colon == owner.npos) return {};
    const auto table = owner.substr(0, colon), key = owner.substr(colon + 1);
    std::vector<std::string> rows;
    const std::vector<std::string_view> files = table == "items" ? std::vector<std::string_view>{ "weapons", "armor", "misc" } : std::vector<std::string_view>{ table };
    for (const auto name : files) {
        if (const Column* stored = stored_key(name, key))
            if (const auto bin = file(excel(name, "bin")); bin && bin->size() >= 4) {
                const Table* spec = find(name);
                const std::uint32_t count = field(*bin, 0, 4);
                if ((bin->size() - 4) / spec->record >= count) {
                    for (std::uint32_t row = 0; row < count; ++row) {
                        const auto record = std::span<const std::byte>(*bin).subspan(4 + std::size_t(row) * spec->record, spec->record);
                        rows.push_back(stored->type == 0xa ? code_text(field(record, stored->offset, 4)) : text_field(record, stored->offset, stored->size));
                    }
                    continue;
                }
            }
        const auto txt = file(excel(name, "txt"));
        if (!txt) continue;
        for (auto& row : keys_from(game_order(*txt, std::string(name)), key)) rows.push_back(std::move(row));
    }
    return link_rows(std::move(rows), named_link(owner));
}

}  // namespace

Sources build_sources(const ReadFile& file) {
    Sources sources;
    auto& keys = sources.keys;
    const auto add = [&](std::string_view owner) {
        if (!keys.contains(std::string(owner))) keys.emplace(std::string(owner), owner_rows(file, owner));
    };
    for (const auto& table : kTables)
        for (const auto& column : table.columns) {
            const std::string_view link = column.link;
            if (link.find(':') == link.npos || link.starts_with("fn:") || link.starts_with("calc:") || link.starts_with("list:") || link.starts_with("treasureclassex:")) continue;
            add(link);
        }
    // The function columns' own lookups (FUN_00651150, FUN_00659990, FUN_006336a0, the cube's names).
    for (const std::string_view owner : { "monplace:code", "monmode:code", "monseq:sequence", "superuniques:Superunique", "montype:type", "states:state", "skills:skill",
                                          "uniqueitems:index", "setitems:index", "compcode:code", "itemtypes:code", "items:code", "monstats:Id" })
        add(owner);
    keys.emplace("list:range", std::vector<std::string>{ "none", "h2h", "rng", "both", "loc" });
    // The treasure classes: ItemTypes' auto classes, then each treasureclassex row's own name, both as the
    // game loads them (from the .bin, read back; a table without one from its .txt).
    const auto effective = [&](std::string_view name) -> std::optional<txt::Table> {
        const auto txt = file(excel(name, "txt"));
        if (!txt) return std::nullopt;
        if (const auto bin = file(excel(name, "bin"))) {
            const Bin one{ *bin, find(name) };
            return read({ &one, 1 }, as_written(*txt, std::string(name)), sources, std::string(name));   // throws on a .bin that won't read
        }
        return game_order(*txt, std::string(name));
    };
    std::vector<std::string> auto_types, classes;
    if (const auto types = effective("itemtypes"))
        for (std::size_t row = 0; row < types->size(); ++row)
            if (types->get(row, "TreasureClass") == "1") auto_types.emplace_back(types->get(row, "Code"));
    if (const auto table = effective("treasureclassex"))
        for (std::size_t row = 0; row < table->size(); ++row)
            if (table->get(row, std::optional<std::size_t>(0)) != "Expansion") classes.emplace_back(table->get(row, "Treasure Class"));
    keys.emplace("treasureclassex:Treasure Class", treasure_class_rows(auto_types, std::move(classes)));
    for (const char* buffer : { "skillscode", "skilldesccode", "itemscode", "misscode" })
        if (auto code = file(excel(buffer, "bin"))) sources.code.emplace(buffer, std::move(*code));
    return sources;
}

// Each .bin: the row count's dword, then the records (table-loaders.md: LoadTxt's .bin path), its rows
// those of the .txt but "Expansion"; the game's table has the .bin's rows alone. A header column no list has keeps the .txt's text, as does a repeat
// of one (FUN_006bce20 gives each field to the first column of its name, a repeat 0x7fff: Armor.txt's
// second mindam and maxdam).
txt::Table read(std::span<const Bin> bins, const txt::Table& in_file, const Sources& sources, std::string file) {
    std::size_t count = 0;
    for (const auto& bin : bins) {
        if (bin.bytes.size() < 4) throw std::runtime_error(std::string(bin.spec->name) + ".bin: no row count");
        const std::uint32_t rows = field(bin.bytes, 0, 4);
        if ((bin.bytes.size() - 4) / bin.spec->record < rows) throw std::runtime_error(std::string(bin.spec->name) + ".bin: shorter than its rows");
        count = std::max<std::size_t>(count, rows);
    }
    const auto& header = in_file.columns();
    struct Source { const Column* column = nullptr; const Bin* bin = nullptr; };
    std::vector<Source> by_header(header.size());
    for (std::size_t at_column = 0; at_column < header.size(); ++at_column)
        for (const auto& bin : bins) {
            const auto found = std::ranges::find_if(bin.spec->columns, [&](const Column& column) { return same_name(column.name, header[at_column]); });
            if (found == bin.spec->columns.end()) continue;
            const bool repeat = std::ranges::any_of(by_header, [&](const Source& earlier) { return earlier.column == &*found; });
            if (!repeat) by_header[at_column] = { &*found, &bin };
            break;
        }
    // The .txt's rows in game.exe's order (its "Expansion" rows aside), and where each sits in the .txt.
    std::vector<std::size_t> written;
    for (std::size_t row = 0; row < in_file.size(); ++row)
        if (in_file.get(row, std::optional<std::size_t>(0)) != "Expansion") written.push_back(row);
    // A number's spelling by its column in the .txt: signed where a cell is negative, unsigned where one
    // is past the signed range; the same stored value either way.
    std::vector<bool> is_signed(header.size(), true);
    for (std::size_t column = 0; column < header.size(); ++column) {
        bool negative = false, past = false;
        for (const std::size_t row : written) {
            const auto text = in_file.get(row, std::optional<std::size_t>(column));
            if (text.starts_with('-')) negative = true;
            else if (text.size() >= 10 && text > std::string_view("2147483647")) past = true;
        }
        is_signed[column] = negative || !past;
        const Column* column_of = by_header[column].column;
        if (column_of && !negative && (column_of->type == 0x4 || column_of->type == 0x5 || column_of->type == 0x6 || column_of->type == 0x3)) is_signed[column] = false;
    }
    const auto record_row = [&](std::size_t bin_row, std::optional<std::size_t> txt_row) {
        std::vector<std::string> cells;
        cells.reserve(header.size());
        for (std::size_t column = 0; column < header.size(); ++column) {
            const auto txt_cell = txt_row ? std::optional<std::string_view>(in_file.get(*txt_row, std::optional<std::size_t>(column))) : std::nullopt;
            const auto& [column_of, bin] = by_header[column];
            if (!column_of || bin_row >= field(bin->bytes, 0, 4)) { cells.emplace_back(txt_cell.value_or(std::string_view{})); continue; }
            const auto record = bin->bytes.subspan(4 + bin_row * bin->spec->record, bin->spec->record);
            auto text = cell(*column_of, record, bin_row, sources, is_signed[column], txt_cell);
            if (txt_cell) text = spelt_as(std::move(text), *column_of, record, *txt_cell);
            cells.push_back(std::move(text));
        }
        return cells;
    };
    std::vector<std::vector<std::string>> rows;
    rows.reserve(in_file.size() + count);
    std::size_t bin_row = 0;
    for (std::size_t row = 0; row < in_file.size(); ++row) {
        if (in_file.get(row, std::optional<std::size_t>(0)) == "Expansion") {
            auto& cells = rows.emplace_back();
            for (std::size_t column = 0; column < header.size(); ++column) cells.emplace_back(in_file.get(row, std::optional<std::size_t>(column)));
            continue;
        }
        if (bin_row >= count) continue;                    // a row only the .txt has: not in the game's table
        rows.push_back(record_row(bin_row++, row));
    }
    for (; bin_row < count; ++bin_row) {                   // a row only the .bin has
        rows.push_back(record_row(bin_row, std::nullopt));
        if (!header.empty() && !by_header[0].column && rows.back()[0].empty()) rows.back()[0] = "#" + std::to_string(bin_row);   // kept by txt::Table
    }
    return txt::Table(header, std::move(rows), std::move(file));
}

std::vector<std::byte> to_txt(const txt::Table& table) {
    std::string text;
    const auto line = [&](const auto& cells) {
        for (std::size_t column = 0; column < cells.size(); ++column) {
            if (column) text += '\t';
            text += cells[column];
        }
        text += "\r\n";
    };
    line(table.columns());
    for (std::size_t row = 0; row < table.size(); ++row) {
        std::vector<std::string_view> cells;
        cells.reserve(table.columns().size());
        for (std::size_t column = 0; column < table.columns().size(); ++column) cells.push_back(table.get(row, std::optional<std::size_t>(column)));
        line(cells);
    }
    std::vector<std::byte> bytes(text.size());
    std::memcpy(bytes.data(), text.data(), text.size());
    return bytes;
}

}  // namespace d2d::txtbin
