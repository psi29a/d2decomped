// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2s
// Pre-1.09 .d2s save loader primitives (game.exe 1.14d FUN_00530f40,
// FUN_00532f30, FUN_005337f0, FUN_005339a0, FUN_00533a70, FUN_00533bf0,
// FUN_00533f70, FUN_00663790) against game.exe's own code
// (tools/emu/oldsave_loader.py). No game data.
//   test_d2s_old CASES   d2d's answers, to diff with the oracle's
#include <case_input.hpp>
#include <d2s_old.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <istream>
#include <span>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

using namespace d2d::d2s::old;

namespace {

struct Case {
    std::string_view input;
    std::string_view want;
};

constexpr Case kCases[] = {
#include "d2s_old_cases.inc"
};

std::vector<std::byte> from_hex(std::string_view hex) {
    if (hex.size() % 2 != 0 || hex.size() > 0x200) throw std::invalid_argument("invalid hex length");
    auto nibble = [](char chr) -> std::uint8_t {
        if (chr >= '0' && chr <= '9') return std::uint8_t(chr - '0');
        if (chr >= 'a' && chr <= 'f') return std::uint8_t(chr - 'a' + 10);
        if (chr >= 'A' && chr <= 'F') return std::uint8_t(chr - 'A' + 10);
        throw std::invalid_argument("invalid hex digit");
    };
    std::vector<std::byte> out;
    out.reserve(hex.size() / 2);
    for (std::size_t idx = 0; idx < hex.size(); idx += 2) {
        out.push_back(static_cast<std::byte>((nibble(hex[idx]) << 4) | nibble(hex[idx + 1])));
    }
    return out;
}

std::string to_hex(const char* ptr, std::size_t max_len) {
    static constexpr char kDigits[] = "0123456789abcdef";
    std::string out;
    for (std::size_t idx = 0; idx < max_len && ptr[idx] != '\0'; ++idx) {
        const auto byte = static_cast<std::uint8_t>(ptr[idx]);
        out.push_back(kDigits[byte >> 4]);
        out.push_back(kDigits[byte & 0x0Fu]);
    }
    return out.empty() ? std::string("-") : out;
}

std::int32_t synth_code_to_id(std::uint32_t code) {
    switch (code) {
        case 0x20726165u: return 99;  // "ear "
        case 0x20786168u: return 10;  // "hax "
        case 0x20777373u: return 11;  // "ssw "
        case 0x20637562u: return 12;  // "buc "
        case 0x20706163u: return 13;  // "cap "
        case 0x20317068u: return 55;  // "hp1 "
        default: return -1;
    }
}

std::pair<std::int32_t, std::uint32_t> synth_legacy_id_to_code(std::int32_t idx) {
    switch (idx) {
        case 0: return { 10, 0x20786168u };
        case 1: return { 11, 0x20777373u };
        case 2: return { 12, 0x20637562u };
        case 3: return { 13, 0x20706163u };
        default: return { -1, 0u };
    }
}

std::string hex_u32(std::uint32_t val) {
    char buf[16]{};
    std::snprintf(buf, sizeof(buf), "%x", val);
    return buf;
}

std::string answer(std::string_view line) {
    std::istringstream row{ std::string(line) };
    std::string kind;
    if (!(row >> kind)) throw std::invalid_argument("empty d2s_old case");

    std::string out;
    if (kind == "item_parse") {
        std::string hex;
        if (!(row >> hex)) throw std::invalid_argument("item_parse hex");
        const auto bytes = from_hex(hex);
        const OldItemRecord rec = parse_old_item_record(bytes, synth_code_to_id, synth_legacy_id_to_code);
        out = std::to_string(rec.bytes_consumed) + "|" + std::to_string(rec.mode) + "|"
              + std::to_string(rec.body_loc) + "|" + std::to_string(rec.grid_index) + "|"
              + std::to_string(rec.item_id) + "|" + std::to_string(rec.slot_x) + "|"
              + std::to_string(rec.quality) + "|" + std::to_string(rec.seed_low) + "|"
              + std::to_string(rec.level) + "|" + std::to_string(rec.graphics) + "|"
              + std::to_string(rec.pos_x) + "|" + std::to_string(rec.pos_y) + "|"
              + std::to_string(rec.owner_or_mod) + "|" + hex_u32(rec.flags) + "|"
              + hex_u32(rec.extra0) + "|" + hex_u32(rec.extra1) + "|"
              + std::to_string(rec.page) + "|" + std::to_string(rec.ear_level) + "|"
              + to_hex(rec.ear_name.data(), rec.ear_name.size()) + "|"
              + std::to_string(rec.format_ver) + "|" + hex_u32(rec.code);
    } else if (kind == "item_make") {
        std::uint32_t flags = 0;
        std::uint32_t grid = 0;
        std::int32_t item_id = 0;
        int x_off = 0;
        int qual = 0;
        std::int32_t seed_lo = 0;
        std::uint32_t lvl = 0;
        std::uint32_t gfx = 0;
        std::uint32_t pos_x = 0;
        std::uint32_t pos_y = 0;
        std::int32_t owner = 0;
        std::uint32_t extra0 = 0;
        std::uint32_t extra1 = 0;
        int page = 0;
        int ear_lvl = 0;
        int fmt_ver = 0;
        std::string name;
        if (!(row >> flags >> grid >> item_id) || !d2d::test::read_in(row, x_off, 0, 255)
            || !d2d::test::read_in(row, qual, 0, 255) || !(row >> seed_lo >> lvl >> gfx >> pos_x >> pos_y >> owner >> extra0 >> extra1)
            || !d2d::test::read_in(row, page, 0, 255) || !d2d::test::read_in(row, ear_lvl, 0, 255)
            || !d2d::test::read_in(row, fmt_ver, 0, 65535) || !(row >> name)) {
            throw std::invalid_argument("item_make args");
        }
        OldItemRecord rec;
        rec.flags = flags;
        rec.grid_index = grid;
        rec.item_id = item_id;
        rec.slot_x = static_cast<std::uint8_t>(x_off);
        rec.quality = static_cast<std::uint8_t>(qual);
        rec.seed_low = seed_lo;
        rec.level = lvl;
        rec.graphics = gfx;
        rec.pos_x = pos_x;
        rec.pos_y = pos_y;
        rec.owner_or_mod = owner;
        rec.extra0 = extra0;
        rec.extra1 = extra1;
        rec.page = static_cast<std::uint8_t>(page);
        rec.ear_level = static_cast<std::uint8_t>(ear_lvl);
        rec.format_ver = static_cast<std::uint16_t>(fmt_ver);
        if (name != "-") {
            for (std::size_t idx = 0; idx < name.size() && idx < 15; ++idx) rec.ear_name[idx] = name[idx];
        }
        const OldItemMakeSpec spec = build_old_item_make_spec(rec);
        const std::string ear_str = spec.ear_name[0] == '\0' ? std::string("-") : std::string(spec.ear_name.data());
        out = std::to_string(spec.grid_index) + "|" + std::to_string(spec.item_id) + "|"
              + std::to_string(spec.slot_x) + "|" + std::to_string(spec.pos_x) + "|"
              + std::to_string(spec.pos_y) + "|" + std::to_string(spec.flag_24) + "|"
              + std::to_string(spec.ver_28) + "|" + std::to_string(spec.format_ver) + "|"
              + std::to_string(spec.flag_2c) + "|" + std::to_string(spec.quality) + "|"
              + std::to_string(spec.seed_low) + "|" + std::to_string(spec.level) + "|"
              + std::to_string(spec.graphics) + "|" + std::to_string(spec.owner_or_mod) + "|"
              + hex_u32(spec.flags) + "|" + hex_u32(spec.extra0) + "|" + hex_u32(spec.extra1) + "|"
              + std::to_string(spec.ear_level) + "|" + ear_str + "|o" + std::to_string(spec.owner_or_mod)
              + ",p" + std::to_string(spec.page);
    } else if (kind == "dispatch") {
        int ver = 0;
        if (!d2d::test::read_in(row, ver, 0, 200)) throw std::invalid_argument("dispatch ver");
        const auto kind_ver = classify_old_item_version(static_cast<std::uint32_t>(ver));
        if (kind_ver == OldItemSectionVersion::kV47) out = "0|v47";
        else if (kind_ver == OldItemSectionVersion::kV48Plus) out = "0|v48";
        else out = "1|-";
    } else if (kind == "corpse") {
        int ver = 0;
        int magic = 0;
        int count = 0;
        int rc_inj = 0;
        if (!d2d::test::read_in(row, ver, 0, 200) || !d2d::test::read_in(row, magic, 0, 65535)
            || !d2d::test::read_in(row, count, 0, 16) || !d2d::test::read_in(row, rc_inj, 0, 100)) {
            throw std::invalid_argument("corpse args");
        }
        std::vector<std::byte> buf(0x44);
        buf[0] = static_cast<std::byte>(magic & 0xFF);
        buf[1] = static_cast<std::byte>((magic >> 8) & 0xFF);
        buf[2] = static_cast<std::byte>(count & 0xFF);
        buf[3] = static_cast<std::byte>((count >> 8) & 0xFF);
        std::string events;
        std::size_t consumed = 0;
        const std::uint32_t status = parse_old_corpse_section(
            buf, static_cast<std::uint32_t>(ver), consumed,
            [&](std::span<const std::byte>, std::uint32_t item_ver, std::size_t& step) -> std::uint32_t {
                if (!events.empty()) events.push_back(',');
                events += "c(" + std::to_string(item_ver) + ")";
                if (rc_inj != 0) return static_cast<std::uint32_t>(rc_inj);
                step = 4;
                return 0u;
            });
        out = std::to_string(status) + "|" + std::to_string(consumed) + "|" + (events.empty() ? std::string("-") : events);
    } else if (kind == "merc_factor") {
        int mtype = 0;
        int lvl = 0;
        if (!d2d::test::read_in(row, mtype, 0, 1000) || !d2d::test::read_in(row, lvl, 0, 200)) {
            throw std::invalid_argument("merc_factor args");
        }
        out = std::to_string(old_merc_exp_factor(static_cast<std::uint16_t>(mtype), lvl));
    } else if (kind == "merc_exp") {
        int mtype = 0;
        std::uint32_t exp = 0;
        int has_row = 0;
        std::uint32_t rate = 0;
        if (!d2d::test::read_in(row, mtype, 0, 1000) || !(row >> exp)
            || !d2d::test::read_in(row, has_row, 0, 1) || !(row >> rate)) {
            throw std::invalid_argument("merc_exp args");
        }
        const auto res = recompute_old_merc_exp(static_cast<std::uint16_t>(mtype), exp, rate, has_row != 0);
        out = std::to_string(res.exp);
    } else if (kind == "hotkeys") {
        int ver = 0;
        std::string hex;
        if (!d2d::test::read_in(row, ver, 0, 200) || !(row >> hex)) throw std::invalid_argument("hotkeys args");
        const auto bytes = from_hex(hex);
        const OldHotkeysResult res = parse_old_hotkeys(bytes, static_cast<std::uint32_t>(ver));
        std::string slots;
        if (ver > 0x48) {
            for (std::size_t idx = 0; idx < 8; ++idx) {
                if (!slots.empty()) slots.push_back(',');
                slots += std::to_string(idx + 8) + ":" + hex_u32(res.slots[idx].skill) + ":" + std::to_string(res.slots[idx].side);
            }
        }
        const std::string swaps = res.has_swap
                                      ? std::to_string(res.left_swap) + ":" + std::to_string(res.right_swap)
                                      : std::string("-");
        out = std::to_string(res.bytes_consumed) + "|" + (slots.empty() ? std::string("-") : slots) + "|" + swaps;
    } else {
        throw std::invalid_argument("unknown d2s_old case kind: " + kind);
    }
    if (!(row >> std::ws).eof()) throw std::invalid_argument("trailing fields in d2s_old case");
    return out;
}

void check_merc_levels() {
    struct LevelCase {
        std::uint32_t exp;
        std::uint32_t rate;
        int want_level;
        std::uint32_t want_floor;
    };
    static constexpr LevelCase kLevelCases[] = {
        { 0u, 100000u, 1, 200000u },
        { 1799u, 100000u, 1, 200000u },
        { 1800u, 100000u, 2, 1200000u },
        { 3599u, 100000u, 2, 1200000u },
        { 3600u, 100000u, 3, 3600000u },
        { 2939999u, 0u, 48, 2939999u },
        { 2940000u, 0u, 49, 2940000u },
        { 3059999u, 0u, 49, 3059999u },
        { 3060000u, 0u, 50, 3060000u },
        { 11642399u, 100u, 97, 92208200u },
        { 11642400u, 100u, 98, 95079600u },
        { 11880000u, 100u, 98, 95079600u },
        { 0xffffffffu, 0u, 98, 0xffffffffu },
    };
    for (const auto& check : kLevelCases) {
        const auto res = recompute_old_merc_exp(0, check.exp, check.rate, check.rate != 0u);
        assert(res.level == check.want_level);
        assert(res.exp == check.want_floor);
    }
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc == 2) {
        std::ifstream input(argv[1]);
        if (!input) throw std::runtime_error(std::string("cannot open ") + argv[1]);
        std::string line;
        while (std::getline(input, line)) {
            if (line.find_first_not_of(" \t\r") == std::string::npos) continue;
            std::puts(answer(line).c_str());
        }
        if (input.bad()) throw std::runtime_error(std::string("failed reading ") + argv[1]);
        return 0;
    }
    if (argc != 1) throw std::invalid_argument("usage: test_d2s_old [CASES]");
    check_merc_levels();
    int differ = 0;
    for (const auto& entry : kCases) {
        const auto got = answer(entry.input);
        if (got != entry.want) {
            std::fprintf(stderr, "FAIL: %.*s\n  got : %s\n  want: %.*s\n",
                         int(entry.input.size()), entry.input.data(), got.c_str(),
                         int(entry.want.size()), entry.want.data());
            ++differ;
        }
    }
    std::printf("%zu cases, %d differ\n", std::size(kCases), differ);
    return differ == 0 ? 0 : 1;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_d2s_old: %s\n", error.what());
    return 1;
}
