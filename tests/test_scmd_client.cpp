// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: d2gs net
// The client's 0xaa, 0x95, 0x96, 0xb3 and 0x01 against game.exe's handlers (scmd_client_cases.inc,
// tools/emu/scmd_client.py: FUN_0045efa0, FUN_0045da90, FUN_0045dbe0, FUN_0045c620, FUN_0045c8b0): the states and their
// stats, our vitals and place, and the save joined from its chunks.
#include <d2gs/exe_tables.hpp>
#include <d2gs/frame.hpp>
#include <d2gs/huffman.hpp>
#include <d2gs/s2c.hpp>
#include <join.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <format>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

namespace d2gs = d2d::net::d2gs;
namespace s2c = d2d::net::d2gs::s2c;

struct StatBits { int stat, bits, param; };
struct ClientCase { char kind; std::string_view packet, expected; };

#include "scmd_client_cases.inc"

// The bytes of a hex string.
std::vector<std::uint8_t> bytes_of(std::string_view hex) {
    std::vector<std::uint8_t> out;
    const auto nibble = [](char letter) { return letter <= '9' ? letter - '0' : letter - 'a' + 10; };
    for (std::size_t at = 0; at + 1 < hex.size(); at += 2) out.push_back(std::uint8_t(nibble(hex[at]) * 16 + nibble(hex[at + 1])));
    return out;
}

// 0xaa's states as the oracle prints game.exe's: `state:velocity,attack rate,ias,frw,skill,level;`.
auto snapshot_text(const std::vector<std::uint8_t>& packet) -> std::string {
    std::vector<std::pair<int, int>> send_bits(kStatRows);
    for (const auto& row : kStatBits) send_bits.at(std::size_t(row.stat)) = { row.bits, row.param };
    std::string out;
    for (const auto& [state, stats] : s2c::state_snapshot(packet, send_bits)) {
        if (!stats) return out + "unread";
        const auto& anim = stats->animation;
        out += std::format("{}:{},{},{},{},{},{};", state, anim.velocity, anim.attack_rate, anim.ias, anim.frw, stats->skill, stats->level);
    }
    return out;
}

// 0x95 / 0x96 as `life mana stamina x y`, a dash for what 0x96 doesn't carry.
auto vitals_text(const std::vector<std::uint8_t>& packet) -> std::string {
    const auto got = s2c::own_vitals(packet);
    if (!got) return "unread";
    const auto maybe = [](const auto& value) { return value ? std::to_string(*value) : std::string("-"); };
    return std::format("{} {} {} {} {}", maybe(got->life), maybe(got->mana), got->stamina, got->x, got->y);
}

// 0x01 as `difficulty flags`: the fields NetGame::handle keeps.
auto flags_text(const std::vector<std::uint8_t>& packet) -> std::string {
    const auto flags = s2c::game_flags(packet);
    if (!flags || packet.size() < 2) return "unread";
    return std::format("{} {}", packet[1], *flags);
}

// A join session fed 0xb3 chunks through the wire's framing (a made-up code: not game.exe's table).
class Joiner {
public:
    Joiner() {
        lengths.fill(8);
        sizes[0xaf] = -1;
        sizes[0xb3] = -1;
        auto built = d2gs::Huffman::build(lengths);
        std::vector<std::uint8_t> save(600, 0);
        save[0] = 0x55; save[1] = 0xaa; save[2] = 0x55; save[3] = 0xaa;
        save[0x14] = 'T'; save[0x15] = 'o';
        auto made = d2d::net::JoinSession::create(d2gs::ExeTables{ lengths, sizes }, std::move(save));
        if (!built || !made) throw std::runtime_error("no join session");
        huffman.emplace(*built);
        session.emplace(std::move(*made));
        session->receive(std::vector<std::uint8_t>{ 0xaf, 0x01 }, 0);   // the host's raw hello: framed from here
    }
    // The chunk in: the save it completed, in hex, or "-".
    auto feed(const std::vector<std::uint8_t>& packet) -> std::string {
        const auto frame = d2gs::encode_frame(*huffman, packet);
        if (!frame) return "no frame";
        session->receive(*frame, 0);
        const auto whole = session->take_save_back();
        if (!whole) return "-";
        std::string out;
        for (const auto byte : *whole) out += std::format("{:02x}", byte);
        return out;
    }

private:
    d2gs::CodeLengths lengths{};
    d2gs::SizeTable sizes{};
    std::optional<d2gs::Huffman> huffman;
    std::optional<d2d::net::JoinSession> session;
};

} // namespace

// Every frozen packet makes what it made in game.exe.
int main() try {
    Joiner joiner;
    int checked = 0;
    for (const auto& row : kCases) {
        const auto packet = bytes_of(row.packet);
        const auto said = row.kind == 's' ? snapshot_text(packet) : row.kind == 'v' ? vitals_text(packet)
                          : row.kind == 'g' ? flags_text(packet) : joiner.feed(packet);
        if (said != row.expected) {
            std::fprintf(stderr, "packet %.*s:\n  game.exe %.*s\n  d2d      %s\n", int(row.packet.size()), row.packet.data(),
                         int(row.expected.size()), row.expected.data(), said.c_str());
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d packets read as game.exe's handlers read them\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_scmd_client: %s\n", error.what());
    return 1;
}
