// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: dcc
// A one-frame DCC built here, bit by bit, in the four forms of a frame header game.exe's direction decoder
// (FUN_0060bff0) reads and no shipped file uses: plain, with optional bytes (skipped from the next byte on),
// bottom-up (its rows last first, its box from its y offset: FUN_0060b530) and both. Each frame's line is
// what tools/emu/dcc_direction.py printed for these bytes from game.exe: `test_dcc_synthetic <dir>` writes
// them there to re-check. Runs without game files.
#include <dcc.hpp>

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <filesystem>
#include <fstream>
#include <ios>
#include <set>
#include <string>
#include <vector>

namespace {

struct BitWriter {
    std::vector<std::uint8_t> bits;
    void put(std::uint32_t value, int count) {
        for (int index = 0; index < count; ++index) bits.push_back(std::uint8_t(value >> index & 1));
    }
    void align() {
        while (bits.size() % 8) bits.push_back(0);
    }
    std::vector<std::byte> bytes() {
        align();
        std::vector<std::byte> out(bits.size() / 8);
        for (std::size_t at = 0; at < bits.size(); ++at) out[at / 8] |= std::byte(bits[at] << (at % 8));
        return out;
    }
};

// 4x4 at x 0: four pixel values (1..4 by displacement), each pixel the entry (x + y) % 4 picks.
std::vector<std::byte> build(bool optional, bool bottom_up) {
    constexpr int kWidthCode4 = 3, kWidthCode8 = 5, kWidthCode16 = 9;   // 0x6e5f70: 4, 8 and 16 bits
    constexpr std::uint32_t kOptional = 3, kPacked = 24;                // 4 rows of 4 + 4 pixels + 0x80
    BitWriter direction;
    direction.put(0x100 + (optional ? kOptional : 0), 32);              // the output's size
    direction.put(0, 2);                                                // no equal cells, no raw pixels
    for (const int code : { 0, kWidthCode4, kWidthCode4, kWidthCode4, kWidthCode4, optional ? kWidthCode8 : 0, kWidthCode16 })
        direction.put(std::uint32_t(code), 4);
    direction.put(4, 4);                                                // width
    direction.put(4, 4);                                                // height
    direction.put(0, 4);                                                // x
    direction.put(bottom_up ? 0xf : 3, 4);                              // y: -1 bottom-up, 3 not: one box
    if (optional) direction.put(kOptional, 8);
    direction.put(kPacked, 16);
    direction.put(bottom_up ? 1 : 0, 1);
    if (optional) {
        direction.align();
        for (std::uint32_t index = 0; index < kOptional; ++index) direction.put(0xa0 + index, 8);
    }
    direction.put(0, 20);                                               // the pixel-mask stream's size
    for (int index = 0; index < 256; ++index) direction.put(index <= 4 ? 1 : 0, 1);
    for (int index = 0; index < 4; ++index) direction.put(1, 4);        // 1, 2, 3, 4
    for (int y = 0; y < 4; ++y)
        for (int x = 0; x < 4; ++x) direction.put(std::uint32_t((x + y) % 4), 2);
    const auto body = direction.bytes();
    std::vector<std::byte> file{ std::byte(0x74), std::byte(6), std::byte(1) };
    for (const std::uint32_t field : { 1u, 1u, 0u, 19u })
        for (int shift = 0; shift < 32; shift += 8) file.push_back(std::byte(field >> shift));
    file.insert(file.end(), body.begin(), body.end());
    return file;
}

std::uint32_t fnv1a(const std::vector<std::uint8_t>& pixels) {
    std::uint32_t hash = 0x811c9dc5;
    for (const std::uint8_t pixel : pixels) hash = (hash ^ pixel) * 0x01000193;
    return hash;
}

struct Expected {
    const char* name;
    bool optional, bottom_up;
    std::int32_t y_offset;
    std::uint32_t hash;                                                 // game.exe's (dcc_direction.py)
};

}  // namespace

int main(int argc, char** argv) try {
    constexpr std::array<Expected, 4> kForms{ {
        { "plain", false, false, 3, 0x6875ad9d },
        { "optional", true, false, 3, 0x6875ad9d },
        { "bottomup", false, true, -1, 0xb3c72e0d },
        { "both", true, true, -1, 0xb3c72e0d },
    } };
    std::set<std::uint64_t> numbers;
    for (const auto& form : kForms) {
        const auto bytes = build(form.optional, form.bottom_up);
        if (argc > 1) {
            std::ofstream(std::filesystem::path(argv[1]) / (std::string(form.name) + ".dcc"), std::ios::binary)
                .write(reinterpret_cast<const char*>(bytes.data()), std::streamsize(bytes.size()));
            continue;
        }
        const d2d::dcc::Sprite sprite(bytes);
        const auto& frame = sprite.frame(0, 0);
        std::printf("%s: %d %d %d %d %08x\n", form.name, frame.width, frame.height, frame.x_offset, frame.y_offset, fnv1a(frame.pixels));
        assert(frame.width == 4 && frame.height == 4 && frame.x_offset == 0 && frame.y_offset == form.y_offset);
        assert(fnv1a(frame.pixels) == form.hash);
        for (int y = 0; y < 4; ++y)
            for (int x = 0; x < 4; ++x) {
                const int row = form.bottom_up ? 3 - y : y;
                assert(frame.pixels[std::size_t(row * 4 + x)] == 4 - (x + y) % 4);
            }
        // Its picture's number (picture.hpp): each decoding's own, a copy's the same until its pixels change.
        const bool unseen = numbers.insert(frame.picture.number).second;
        assert(unseen);
        auto copy = sprite;
        assert(copy.frame(0, 0).picture.number == frame.picture.number);
        std::array<std::uint8_t, 256> map{};
        map.fill(9);
        copy.remap(map.data());
        assert(copy.frame(0, 0).pixels[0] == 9 && copy.frame(0, 0).picture.number != frame.picture.number);
    }
    // Two directions, both at the one body: two frames of one sprite, each with a number.
    auto twice = build(false, false);
    twice[2] = std::byte(2);
    twice[15] = std::byte(23);
    twice.insert(twice.begin() + 19, { std::byte(23), std::byte(0), std::byte(0), std::byte(0) });
    const d2d::dcc::Sprite pair(twice);
    assert(pair.directions() == 2 && pair.frame(0, 0).pixels == pair.frame(1, 0).pixels);
    assert(!pair.frame(1, 0).pixels.empty() && pair.frame(0, 0).picture.number != pair.frame(1, 0).picture.number);
    std::puts(argc > 1 ? "written" : "OK: optional bytes skipped, a bottom-up frame's rows last first");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_dcc_synthetic: %s\n", error.what());
    return 1;
}
