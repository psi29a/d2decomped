// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: net
// d2gs::Huffman against game.exe's own build, compress and decompress (FUN_0040adb0, FUN_0040b1b0, FUN_0040b260) on
// made-up code lengths (huffman_exe_cases.inc, tools/emu/huffman.py; not game.exe's table): the same compressed
// bytes for each input, and the same bytes back from them.
#include <d2gs/huffman.hpp>
#include <d2gs/wire.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string_view>
#include <vector>

namespace {

struct HuffmanCase { std::string_view lengths, input, compressed, decompressed; };

constexpr HuffmanCase kCases[] = {
#include "huffman_exe_cases.inc"
};

std::vector<std::uint8_t> bytes_of(std::string_view hex) {
    std::vector<std::uint8_t> out;
    const auto nibble = [](char letter) { return letter <= '9' ? letter - '0' : letter - 'a' + 10; };
    for (std::size_t i = 0; i + 1 < hex.size(); i += 2) out.push_back(std::uint8_t(nibble(hex[i]) * 16 + nibble(hex[i + 1])));
    return out;
}

}  // namespace

int main() try {
    int checked = 0;
    for (const auto& row : kCases) {
        const auto lengths = bytes_of(row.lengths);
        const auto huffman = d2d::net::d2gs::Huffman::build(lengths);
        if (!huffman) {
            std::fprintf(stderr, "case %d: d2d refuses the lengths: %s\n", checked, huffman.error().c_str());
            return 1;
        }
        d2d::net::d2gs::Bytes compressed, decompressed;
        huffman->compress(bytes_of(row.input), compressed);
        huffman->decompress(compressed, decompressed);
        if (compressed != bytes_of(row.compressed) || decompressed != bytes_of(row.decompressed)) {
            std::fprintf(stderr, "case %d: d2d %zu / %zu bytes, game.exe %zu / %zu\n", checked, compressed.size(), decompressed.size(),
                         row.compressed.size() / 2, row.decompressed.size() / 2);
            return 1;
        }
        ++checked;
    }
    std::printf("OK: %d inputs over made-up tables as game.exe's\n", checked);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_huffman_exe: %s\n", error.what());
    return 1;
}
