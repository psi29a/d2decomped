// SPDX-License-Identifier: GPL-3.0-or-later
// dcc-dump < paths — for each DCC file named on a line of stdin, print d2d's decoded frames, one line each:
// "<path> <direction> <frame> <width> <height> <x_offset> <y_offset> <fnv1a32 of the pixels, rows top down>",
// or "<path> error <what>". tools/emu/dcc_direction.py prints the same from game.exe's decoder.
#include <dcc.hpp>

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <fstream>
#include <iostream>
#include <iterator>
#include <string>
#include <vector>

namespace {

std::uint32_t fnv1a(const std::vector<std::uint8_t>& pixels) {
    std::uint32_t hash = 0x811c9dc5;
    for (const std::uint8_t pixel : pixels) hash = (hash ^ pixel) * 0x01000193;
    return hash;
}

}  // namespace

int main() try {
    std::string path;
    while (std::getline(std::cin, path)) {
        if (path.empty()) continue;
        std::ifstream file(path, std::ios::binary);
        const std::vector<char> input(std::istreambuf_iterator<char>(file), {});
        std::vector<std::byte> bytes;
        bytes.reserve(input.size());
        for (const char value : input) bytes.push_back(std::byte(value));
        try {
            const d2d::dcc::Sprite sprite(bytes);
            for (int direction = 0; direction < sprite.directions(); ++direction)
                for (int index = 0; index < sprite.frames_per_direction(); ++index) {
                    const auto& frame = sprite.frame(std::uint8_t(direction), index);
                    std::printf("%s %d %d %d %d %d %d %08x\n", path.c_str(), direction, index, frame.width, frame.height, frame.x_offset,
                                frame.y_offset, fnv1a(frame.pixels));
                }
        } catch (const std::exception& error) {
            std::printf("%s error %s\n", path.c_str(), error.what());
        }
    }
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "dcc-dump: %s\n", error.what());
    return 1;
}
