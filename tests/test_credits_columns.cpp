// SPDX-License-Identifier: GPL-3.0-or-later
// test-links:
// test-includes: apps/d2d
// test-sources: apps/d2d/frontend/credits_rules.cpp
// The credits' three boxes from a made-up file against game.exe's (credits_boxes_cases.inc: tools/emu/credits_boxes.py inc:
// letters 6 to 10 wide, a font 10 high), and their scroll.
#include <frontend/credits_rules.hpp>

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <exception>
#include <iterator>
#include <string>
#include <string_view>

namespace {

constexpr std::u16string_view kMadeUp =
    u"*A Heading\r\nJob\r\nName One\r\nOther Job\r\nName Two\r\n*Next Heading that is far too long to fit in one row of the box\r\n"
    u"Lonely line\r\n*Third\r\nOne\r\nTwo\r\nThree\r\n*Fourth\r\nA job\r\n\r\n*Fifth\r\nLast job\r\nLast name\r\n(No letter)\r\nNever shown\r\n";

struct Row { int column, row, colour; std::string_view text; };
constexpr Row kRows[] = {
#include "credits_boxes_cases.inc"
};

}  // namespace

int main() try {
    const auto measure = [](std::u16string_view text) {
        int width = 0;
        for (const char16_t unit : text) width += 6 + int(unit) % 5;
        return width;
    };
    const auto columns = d2d::client::credits_columns(kMadeUp, measure, 10);
    std::size_t with_text = 0;
    for (const auto& column : columns) for (const auto& row : column) with_text += !row.text.empty();
    assert(with_text == std::size(kRows));
    for (const auto& [column, row, colour, text] : kRows) {
        const auto& got = columns[std::size_t(column)].at(std::size_t(row));
        if (got.colour != colour || got.text != std::u16string(text.begin(), text.end())) {
            std::printf("column %d row %d: not \"%.*s\"\n", column, row, int(text.size()), text.data());
            return 1;
        }
    }
    assert(columns[0].size() == columns[1].size() && !d2d::client::credits_columns({}, measure, 10)[2].empty());
    // Ten draws a row at a pitch of 19, from row 20.
    using d2d::client::credits_scroll;
    assert(credits_scroll(0, 19).top == 20 && credits_scroll(0, 19).up == 0 && credits_scroll(9 * 40, 19).up == 18);
    assert(credits_scroll(10 * 40, 19).top == 21 && credits_scroll(10 * 40, 19).up == 0 && credits_scroll(39, 19).up == 0);
    std::puts("test_credits_columns: ok");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_credits_columns: %s\n", error.what());
    return 1;
}
