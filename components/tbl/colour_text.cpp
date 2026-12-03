// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for colour_text.hpp.
#include "colour_text.hpp"

#include "text_units.hpp"

#include <cstddef>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::tbl {

std::string colour_code(int colour) {
    std::string code(kColourLead);
    code += 'c';
    append_unit(code, char16_t(u'0' + colour));
    return code;
}

namespace {

// FUN_00501a80's walk over one string: `run(start, end, colour)` for each
// piece of text, `line()` at each line feed. Byte offsets into `text`.
template <class Run, class Line>
int walk(std::string_view text, int colour, Run&& run, Line&& line) {
    std::size_t start = 0;
    std::size_t offset = 0;
    while (offset < text.size()) {
        const auto [unit, length] = unit_at(text, offset);
        if (unit == u'\n') {
            run(start, offset, colour);
            line();
            offset += length;
            start = offset;
            continue;
        }
        // 0x501af4: a unit 0xff (under 0x100), then FUN_00526540 against
        // 0x8426e0 ("c", set at 0x502ea2), case-sensitive.
        const std::size_t after = offset + length;
        if (unit == 0xff && after < text.size() && unit_at(text, after).unit == u'c') {
            run(start, offset, colour);
            const std::size_t digit = after + 1;
            if (digit >= text.size()) {                  // 0x501b25: no unit left, colour 0 and the end
                colour = 0;
                start = offset = text.size();
                break;
            }
            const auto [code, code_length] = unit_at(text, digit);
            colour = int(code) - int(u'0');
            if (colour >= 13) colour = 0;                // 0x501b40: CMP EAX, 0xd / JL
            offset = digit + code_length;
            start = offset;
            continue;
        }
        offset = after;
    }
    run(start, text.size(), colour);
    return colour;
}

}  // namespace

std::vector<std::vector<ColourRun>> colour_lines(std::string_view text, int colour) {
    std::vector<std::vector<ColourRun>> lines(1);
    walk(
        text, colour,
        [&](std::size_t start, std::size_t end, int run_colour) {
            lines.back().push_back({ text.substr(start, end - start), run_colour });
        },
        [&] { lines.emplace_back(); });
    return lines;
}

int end_colour(std::string_view text, int colour) {
    return walk(text, colour, [](std::size_t, std::size_t, int) {}, [] {});
}

std::string plain_text(std::string_view text) {
    std::string plain;
    walk(
        text, 0, [&](std::size_t start, std::size_t end, int) { plain.append(text.substr(start, end - start)); },
        [&] { plain += '\n'; });
    return plain;
}

}  // namespace d2d::tbl
