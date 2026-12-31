// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net
// JoinSession's whole stay on a game.exe host (tools/emu/host_session.py): it sends each byte game.exe's own server
// took there, and what that server sent back leaves it in the right state with the right save.
#include <d2gs/exe_tables.hpp>
#include <d2gs/frame.hpp>
#include <d2gs/huffman.hpp>
#include <d2gs/wire.hpp>
#include <join.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace {

using d2d::net::JoinSession;
using d2d::net::JoinState;
using d2d::net::d2gs::Bytes;

struct Stay {
    int upload, refusal, autosave, last;
    bool leaves;
    const char* steps;
};

constexpr Stay kStays[] = {
#include "host_session_cases.inc"
};

void check(bool right, const std::string& what) { if (!right) throw std::runtime_error(what); }

// The oracle's made-up saves.
Bytes pattern(int size, int salt) {
    Bytes out;
    for (int index = 0; index < size; ++index) out.push_back(std::uint8_t(index * 7 + salt));
    return out;
}

Bytes character(int size) {
    auto save = pattern(size, 3);
    std::ranges::copy(Bytes{ 0x55, 0xaa, 0x55, 0xaa }, save.begin());
    std::ranges::fill_n(save.begin() + 0x14, 16, std::uint8_t(0));
    std::ranges::copy(std::string_view("Tester"), save.begin() + 0x14);
    save[0x28] = 3;
    return save;
}

Bytes bytes_of(std::string_view hex) {
    Bytes out;
    for (std::size_t at = 0; at + 2 <= hex.size(); at += 2) out.push_back(std::uint8_t(std::stoul(std::string(hex.substr(at, 2)), nullptr, 16)));
    return out;
}

// Not game.exe's codes: every symbol 8 bits. The sizes are its own, of the packets a stay meets.
d2d::net::d2gs::ExeTables tables() {
    d2d::net::d2gs::ExeTables made{};
    made.lengths.fill(8);
    auto& sizes = made.s2c_sizes;
    sizes[0x00] = sizes[0x02] = sizes[0x04] = sizes[0x05] = sizes[0x06] = sizes[0xb0] = 1;
    sizes[0x01] = 8; sizes[0x8f] = 33; sizes[0xb4] = 5;
    sizes[0xaf] = sizes[0xb3] = -1;
    return made;
}

void play(const Stay& stay, const std::string& name) {
    const auto exe = tables();
    const auto huffman = d2d::net::d2gs::Huffman::build(exe.lengths);
    check(huffman.has_value(), "the table");
    auto session = JoinSession::create(exe, character(stay.upload));
    check(session.has_value(), name + ": no session");
    auto sent = session->receive(Bytes{ 0xaf, 0x01 }, 0).to_send;
    std::size_t next = 0;
    std::istringstream steps(stay.steps);
    bool saved = false;
    for (std::string step; steps >> step;) {
        const auto bytes = bytes_of(std::string_view(step).substr(2));
        if (step.starts_with("C:")) {
            if (next == sent.size()) {                       // nothing due by itself: the ping, 5 s in, or leaving
                if (bytes.at(0) == 0x6d) {
                    check(session->tick(5999).empty(), name + ": a ping too soon");
                    sent = session->tick(6000);
                } else {
                    check(session->state() == JoinState::InGame, name + ": not in the game");
                    if (stay.autosave != 0) { check(session->take_save_back() == pattern(stay.autosave, 11), name + ": the autosave"); saved = true; }
                    sent = session->leave();
                }
                next = 0;
            }
            check(next < sent.size() && sent[next] == bytes, name + ": sent otherwise than " + step);
            ++next;
        } else {
            check(next == sent.size(), name + ": the host answered early");
            const auto frame = d2d::net::d2gs::encode_frame(*huffman, bytes);
            check(frame.has_value(), name + ": the frame");
            auto answer = session->receive(*frame, 1000);
            check(session->state() != JoinState::Desync, name + ": " + session->desync_reason());
            sent = std::move(answer.to_send);
            next = 0;
        }
    }
    check(next == sent.size(), name + ": more sent than the host took");
    if (stay.refusal != 0) {
        check(session->state() == JoinState::Refused && session->refused_reason() == std::uint32_t(stay.refusal), name + ": the refusal");
    } else if (stay.leaves) {
        check(session->state() == JoinState::Closed, name + ": not closed");
        check(session->take_save_back() == pattern(stay.last, 23), name + ": the last save");
        check(saved == (stay.autosave != 0), name + ": no autosave");
    } else {
        check(session->state() == JoinState::InGame && session->take_save_back() == pattern(stay.autosave, 11), name + ": dropped");
    }
}

}  // namespace

int main() try {
    int number = 0;
    for (const auto& stay : kStays) play(stay, "stay " + std::to_string(number++));
    std::printf("test_host_session: %d stays\n", number);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "%s\n", error.what());
    return 1;
}
