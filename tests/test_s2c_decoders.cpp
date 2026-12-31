// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2gs
// S->C 0x18, 0x20, 0x21, 0x23, 0x81, 0x93, 0x99 and 0x9a against game.exe's decoders (s2c_decoders_cases.inc,
// tools/emu/s2c_decoders.py: FUN_0045d900 / FUN_0045d880 / FUN_0045dcd0 / FUN_0045de10 / FUN_0045e890 /
// FUN_0045dd10 / FUN_0045de80 / FUN_0045dec0): the s2c decoders' fields, handed on as game.exe's handlers hand
// them (its unit lookups answered as the case's were), make the same calls with the same arguments. Then the packets
// about units the client has: 0x95 and 0x96 (FUN_0045db20 / FUN_0045dc50), 0x16 (FUN_0045d2e0), 0x9e..0xa2
// (FUN_0045d540), 0xab (FUN_0045f120), 0x57 (FUN_0045e400) and 0x3e (FUN_0045e130).
#include <d2gs/s2c.hpp>
#include <d2gs/s2c_units.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <deque>
#include <exception>
#include <format>
#include <string>
#include <string_view>
#include <vector>

namespace {

namespace s2c = d2d::net::d2gs::s2c;

struct DecoderCase { std::string_view packet, calls; };

constexpr DecoderCase kCases[] = {
#include "s2c_decoders_cases.inc"
};

// FUN_0045dcd0's file and line words for FUN_00647280: ".\GAME\SCmd.cpp" (0x6d69e4), 0xa8c.
constexpr std::uint32_t kScmdFile = 0x6d69e4;
constexpr std::uint32_t kSkillLevelLine = 0xa8c;

std::vector<std::uint8_t> bytes_of(std::string_view hex) {
    std::vector<std::uint8_t> out;
    const auto nibble = [](char letter) { return letter <= '9' ? letter - '0' : letter - 'a' + 10; };
    for (std::size_t at = 0; at + 1 < hex.size(); at += 2) out.push_back(std::uint8_t(nibble(hex[at]) * 16 + nibble(hex[at + 1])));
    return out;
}

// The handler's calls, its lookups (FUN_00463990) answered in order by `found`.
class Calls {
public:
    explicit Calls(std::string_view expected) {
        std::size_t start = 0;
        while (start <= expected.size()) {
            const auto end = std::min(expected.find(';', start), expected.size());
            const auto call = expected.substr(start, end - start);
            if (call.starts_with("463990 ")) found.push_back(!call.ends_with(" none"));
            if (call.starts_with("463de0 ")) own = call;
            start = end + 1;
        }
    }
    // The unit's name, or empty when the lookup finds none.
    auto find(std::uint32_t id, std::uint32_t type) -> std::string {
        const bool there = !found.empty() && found.front();
        if (!found.empty()) found.pop_front();
        std::string name = there ? std::format("U{}", ++units) : std::string("none");
        add(std::format("463990 {} {} {}", id, type, name));
        return there ? name : std::string();
    }
    // The client's player, or empty for none; its mode, and the flag +0xc4 bit 9 of the unit found.
    auto player() -> std::string {
        add(std::string(own));
        const auto rest = own.substr(std::min(own.find(' ') + 1, own.size()));
        const auto name = rest.substr(0, rest.find(' '));
        return name == "none" ? std::string() : std::string(name);
    }
    [[nodiscard]] auto dead() const -> bool { return own.find(" 17 ") != std::string_view::npos; }
    [[nodiscard]] auto flagged() const -> bool { return own.ends_with(" 1"); }
    void add(const std::string& call) { text += (text.empty() ? "" : ";") + call; }
    [[nodiscard]] auto said() const -> const std::string& { return text; }

private:
    std::deque<bool> found;
    std::string_view own;
    std::string text;
    int units = 0;
};

auto calls_of(const std::vector<std::uint8_t>& packet, std::string_view expected) -> std::string {
    Calls calls(expected);
    switch (packet[0]) {
    case 0x18:
        if (const auto got = s2c::life_mana(packet))
            calls.add(std::format("18 {} {} {} {} {} {} {} {} {} {}", got->id, got->life, got->mana, got->stamina, got->life_regen,
                                  got->mana_recovery, got->x, got->y, got->dx, got->dy));
        break;
    case 0x20:
        if (const auto got = s2c::unit_stat_set(packet))
            if (const auto unit = calls.find(got->id, 0); !unit.empty()) {
                calls.add(std::format("627260 {} {} {} 0", unit, got->stat, got->value));
                calls.add(std::format("45d4b0 {} {}", got->stat, got->value));
            }
        break;
    case 0x21:
        if (const auto got = s2c::skill_level(packet))
            if (const auto unit = calls.find(got->id, got->type); !unit.empty()) {
                calls.add(std::format("647280 {} {} {} {} {} {}", unit, got->skill, got->level, got->byte2, kScmdFile, kSkillLevelLine));
                calls.add("4aa8f0");
            }
        break;
    case 0x23:
        if (const auto got = s2c::set_skill(packet))
            if (const auto unit = calls.find(got->id, 0); !unit.empty())
                calls.add(std::format("{} {} {} {}", got->left ? "643bc0" : "643c50", unit, got->skill, got->item));
        break;
    case 0x81:
        if (const auto got = s2c::merc_assign(packet))
            calls.add(std::format("478bb0 {} {} {} {} {} {} 0", got->merc, got->owner, got->byte1, got->monstats, got->tail[0], got->tail[1]));
        break;
    case 0x93:
        if (const auto got = s2c::player_event(packet))
            if (const auto unit = calls.find(got->id, 0); !unit.empty())
                calls.add(std::format("4c7990 {} {} {} {}", unit, std::uint32_t(got->delta), got->byte6, got->byte7));
        break;
    case 0x99:
        if (const auto got = s2c::skill_effect(packet))
            if (const auto caster = calls.find(got->id, got->type); !caster.empty())
                if (const auto target = calls.find(got->target_id, got->target_type); !target.empty())
                    calls.add(std::format("4ca200 {} {} {} {} {}", caster, got->skill, got->level, target, got->word14));
        break;
    case 0x9a:
        if (const auto got = s2c::skill_sound(packet))
            if (const auto unit = calls.find(got->id, got->type); !unit.empty())
                calls.add(std::format("4ca230 {} {} {} {} {} {}", unit, got->skill, got->byte10, got->words[0], got->words[1], got->words[2]));
        break;
    case 0x95:
    case 0x96: {
        const auto own = s2c::own_vitals(packet);
        const auto goal = s2c::own_goal(packet);
        const auto player = calls.player();
        if (!own || !goal || player.empty()) break;
        if (own->life) calls.add(std::format("627260 {} 6 {} 0", player, *own->life << 8));
        if (own->mana) calls.add(std::format("627260 {} 8 {} 0", player, *own->mana << 8));
        calls.add(std::format("627260 {} 10 {} 0", player, own->stamina << 8));
        calls.add(std::format("4804e0 {} {} {} 0 {} {}", player, own->x, own->y, goal->first, goal->second));
        if (own->life.value_or(0) != 0 && calls.dead()) {
            calls.add(std::format("480e70 {} 5", player));
            calls.add(std::format("4647d0 {}", player));
        }
        break;
    }
    case 0x16:
        for (const auto& spot : s2c::near_units(packet))
            if (const auto unit = calls.find(spot.id, spot.type); !unit.empty())
                calls.add(std::format("4804e0 {} {} {} 0 0 0", unit, spot.x, spot.y));
        break;
    case 0x9e:
    case 0x9f:
    case 0xa0:
    case 0xa1:
    case 0xa2:
        if (const auto got = s2c::monster_stat(packet))
            if (const auto unit = calls.find(got->id, 1); !unit.empty()) {
                if (got->stat == 12) calls.add(std::format("45d3b0 {}", unit));
                calls.add(std::format("{} {} {} {} 0", got->add ? "6272b0" : "627260", unit, got->stat, got->value));
            }
        break;
    case 0xab:
        if (const auto got = s2c::unit_life(packet))
            if (const auto unit = calls.find(got->id, got->type); !unit.empty()) {
                if (calls.player() == unit || calls.flagged()) break;
                if (got->type == 1) calls.add(std::format("627260 {} 6 {} 0", unit, got->life << 8));
                else calls.add(std::format("47a690 {} {}", got->id, got->percent));
            }
        break;
    case 0x57:
        if (const auto got = s2c::monster_mods(packet))
            if (const auto unit = calls.find(got->id, 1); !unit.empty()) {
                calls.add(std::format("4ac780 {} {}", unit, got->name_seed));
                calls.add(std::format("4ac740 {}", unit));
                if (got->champion) calls.add(std::format("4ac810 {} 4 1", unit));
                calls.add(std::format("4ac810 {} 8 1", unit));
                calls.add(std::format("4ad020 {}", unit));
                calls.add(std::format("mods {} {} {}", got->mods[0], got->mods[1], got->mods[2]));
            }
        break;
    case 0x3e:
        if (const auto got = s2c::item_stat(packet))
            calls.add(std::format("4c1f30 {} {} {} {} {}", got->id, int(got->set), got->stat, got->value, got->param));
        break;
    default:
        break;
    }
    return calls.said();
}

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        const auto said = calls_of(bytes_of(row.packet), row.calls);
        if (said != row.calls) {
            std::fprintf(stderr, "packet %.*s:\n  game.exe %.*s\n  d2d      %s\n", int(row.packet.size()), row.packet.data(),
                         int(row.calls.size()), row.calls.data(), said.c_str());
            return 1;
        }
        ++checked;
    }
    // A packet of another size isn't one: the client's table sizes them (0x7114d0).
    const std::vector<std::uint8_t> short_merc(19, 0x81);
    if (s2c::merc_assign(short_merc)) { std::fprintf(stderr, "a 19-byte 0x81 decoded\n"); return 1; }
    // Cut short, none of these read past their end.
    const std::vector<std::uint8_t> cut_list = { 0x16, 22, 0, 2, 0, 1, 0, 0, 0, 5, 0, 6, 0, 1 };
    const std::vector<std::uint8_t> cut_goal(12, 0x95), cut_stat = { 0x3e, 4, 0xff, 0xff }, long_stat = { 0x3e, 40, 0, 0 };
    if (s2c::near_units(cut_list).size() != 1 || s2c::own_goal(cut_goal) || s2c::item_stat(cut_stat) || s2c::item_stat(long_stat)) {
        std::fprintf(stderr, "a packet cut short decoded\n");
        return 1;
    }
    std::printf("OK: %d S->C packets decoded and handed on as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_s2c_decoders: %s\n", error.what());
    return 1;
}
