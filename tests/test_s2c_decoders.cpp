// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2gs
// S->C 0x18, 0x20, 0x21, 0x23, 0x81, 0x93, 0x99 and 0x9a against game.exe's decoders (s2c_decoders_cases.inc,
// tools/emu/s2c_decoders.py: FUN_0045d900 / FUN_0045d880 / FUN_0045dcd0 / FUN_0045de10 / FUN_0045e890 /
// FUN_0045dd10 / FUN_0045de80 / FUN_0045dec0): the s2c decoders' fields, handed on as game.exe's handlers hand
// them (its unit lookups answered as the case's were), make the same calls with the same arguments.
#include <d2gs/s2c.hpp>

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
    void add(const std::string& call) { text += (text.empty() ? "" : ";") + call; }
    [[nodiscard]] auto said() const -> const std::string& { return text; }

private:
    std::deque<bool> found;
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
    std::printf("OK: %d S->C packets decoded and handed on as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_s2c_decoders: %s\n", error.what());
    return 1;
}
