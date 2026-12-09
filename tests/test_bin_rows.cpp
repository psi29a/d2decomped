// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: txt txtbin
// txtbin's rows and keys as game.exe loads them, without game files: the splitter doesn't count a last
// row without its CRLF (FUN_006bd640, excel.md "The splitter"), and a key a .bin keeps (UniqueItems'
// index, a string of 0x1f at +2) is the .bin's, not the .txt's (FUN_006bd780).
#include <bin_table.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <exception>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

namespace {

std::vector<std::byte> bytes_of(std::string_view text) {
    std::vector<std::byte> bytes(text.size());
    std::memcpy(bytes.data(), text.data(), text.size());
    return bytes;
}

}  // namespace

int main() try {
    assert(d2d::txtbin::as_written(bytes_of("code\tname\r\nax\tAxe\r\nlast\tUnended"), "weapons").size() == 1);
    assert(d2d::txtbin::as_written(bytes_of("code\tname\r\nax\tAxe\r\nlast\tEnded\r\n"), "weapons").size() == 2);
    assert(d2d::txtbin::as_written(bytes_of("code\tname\r\nax\tAxe\r\n\r\n"), "weapons").size() == 2);   // an empty line is a row

    const auto* spec = d2d::txtbin::find("uniqueitems");
    assert(spec);
    std::vector<std::byte> bin(4 + spec->record);
    bin[0] = std::byte{ 1 };
    std::memcpy(bin.data() + 4 + 2, "Unew", 4);
    const auto sources = d2d::txtbin::build_sources([&](std::string_view path) -> std::optional<std::vector<std::byte>> {
        if (path == R"(data\global\excel\uniqueitems.bin)") return bin;
        if (path == R"(data\global\excel\uniqueitems.txt)") return bytes_of("index\tcode\r\nUold\tax\r\n");
        return std::nullopt;
    });
    const auto found = sources.keys.find("uniqueitems:index");
    assert(found != sources.keys.end() && !found->second.empty() && found->second[0] == "Unew");
    std::puts("OK: a last row without its CRLF isn't counted; a key the .bin keeps is the .bin's");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_bin_rows: %s\n", error.what());
    return 1;
}
