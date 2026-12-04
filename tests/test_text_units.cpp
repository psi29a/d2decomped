// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: font
// d2d's text is UTF-8 of game.exe's 16-bit units (tbl text_units.hpp): each unit one to three bytes, a
// byte that starts no whole sequence its own unit. A font measures by units, so a LATIN2 / CYR / CJK
// record (a code past 0xff, FUN_00501690's sorted u16 codes) is found. No game data: a font typed in.
#include <dc6.hpp>
#include <font.hpp>
#include <text_box.hpp>
#include <text_units.hpp>

#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <exception>
#include <string>
#include <string_view>
#include <vector>

namespace {

// One record of a typed-in font: its code and width (a plain struct: MSVC's /W4 warns at a pair's
// converting constructor, std::pair<std::uint16_t, std::uint8_t>{ 'a', 3 }).
struct Record {
    std::uint16_t code;
    std::uint8_t width;
};

// A .tbl: "Woo!\x01", 7 header bytes (+8 the record count), then 14-byte records {code, _, width, height, ...}.
auto font_with(const std::vector<Record>& glyphs, bool search) -> d2d::font::Font {
    std::vector<std::byte> bytes{ std::byte{ 'W' }, std::byte{ 'o' }, std::byte{ 'o' }, std::byte{ '!' }, std::byte{ 1 } };
    bytes.resize(12);
    bytes[8] = std::byte(glyphs.size() & 0xff);
    bytes[9] = std::byte(glyphs.size() >> 8);
    for (const auto& [code, width] : glyphs) {
        const std::size_t offset = bytes.size();
        bytes.resize(offset + 14);
        bytes[offset] = std::byte(code & 0xff);
        bytes[offset + 1] = std::byte(code >> 8);
        bytes[offset + 3] = std::byte(width);
        bytes[offset + 4] = std::byte{ 10 };
    }
    d2d::font::Font font(bytes, d2d::dc6::Sprite{});
    font.search_glyphs(search);
    return font;
}

// The code of the record `font` finds for `code`, -1 when it finds none (checked before it's read).
auto code_of(const d2d::font::Font& font, std::uint16_t code) -> int {
    const auto* glyph = font.find(code);
    return glyph != nullptr ? int(glyph->code) : -1;
}

}  // namespace

int main() try {
    using d2d::tbl::unit_at;
    // One, two and three bytes; the units back to text.
    const std::u16string units = u"a\u00e9\u0105\u0416\u4e00";   // aéąЖ一, escaped: MSVC reads a source in its code page
    const std::string text = d2d::tbl::units_text(units);
    assert(text == "a\xc3\xa9\xc4\x85\xd0\x96\xe4\xb8\x80");
    assert(d2d::tbl::text_units(text) == units);
    // FUN_00526190's rows' edges (tools/emu/utf8_encode.py runs every unit): 0x7f, 0x80, 0x7ff, 0x800, 0xffff.
    assert(d2d::tbl::units_text(u"\u007f\u0080\u07ff\u0800\uffff") == "\x7f\xc2\x80\xdf\xbf\xe0\xa0\x80\xef\xbf\xbf");
    assert(d2d::tbl::unit_count(text) == 5);
    assert(d2d::tbl::first_units(text, 2) == "a\xc3\xa9" && d2d::tbl::first_units(text, 9) == text);
    // A byte budget keeps whole units only: 4 bytes end before ą's second byte.
    assert(d2d::tbl::units_within(text, 4) == "a\xc3\xa9" && d2d::tbl::units_within(text, 5) == "a\xc3\xa9\xc4\x85");
    assert(d2d::tbl::units_within(text, 0).empty() && d2d::tbl::units_within(text, 99) == text);
    // Lenient: a raw Latin-1 byte, a lead with no continuation, an overlong C0 and a cut three-byte sequence
    // are each one unit, the byte itself.
    assert(unit_at("\xe9", 0).unit == 0xe9 && unit_at("\xe9", 0).length == 1);
    assert(unit_at("\xc3x", 0).unit == 0xc3 && unit_at("\xc0\x80", 0).unit == 0xc0);
    assert(unit_at("\xe4\xb8", 0).unit == 0xe4 && unit_at("\xe4\xb8", 0).length == 1);
    assert(d2d::tbl::text_units("\xe9t\xe9") == u"\u00e9t\u00e9");   // été
    // A backspace drops one unit, whatever its bytes.
    std::string typed = text;
    d2d::tbl::pop_unit(typed);
    assert(typed == "a\xc3\xa9\xc4\x85\xd0\x96");
    d2d::tbl::pop_unit(typed);
    d2d::tbl::pop_unit(typed);
    assert(typed == "a\xc3\xa9");
    std::string raw = "a\xe9";
    d2d::tbl::pop_unit(raw);
    assert(raw == "a");
    // The colour lead is unit 0xff.
    assert(unit_at(d2d::tbl::kColourLead, 0).unit == 0xff && unit_at(d2d::tbl::kColourLead, 0).length == 2);

    // A font measures by unit: Polish U+0105 and Cyrillic U+0416 find their records; é (0xe9) the Latin one.
    const auto font = font_with({ { 'a', 3 }, { 0xe9, 4 }, { 0x105, 5 }, { 0x416, 7 } }, true);
    assert(font.measure("a\xc4\x85") == 8);
    assert(font.measure("\xd0\x96\xd0\x96") == 14);
    assert(font.measure("\xc3\xa9") == 4 && font.measure("\xe9") == 4);   // UTF-8 or a raw byte, one glyph

    // A text box cuts between units, never inside one: four Cyrillic letters of 7 in a box of 20.
    const auto rows = d2d::font::text_box_rows("\xd0\x96\xd0\x96\xd0\x96\xd0\x96", 0, 100, 20, 200, 10,
                                               [&](std::string_view line) { return font.measure(line); }, 0, 0, 4, 0);
    assert(rows.size() == 2 && rows[0].text == "\xd0\x96\xd0\x96" && rows[1].text == "\xd0\x96\xd0\x96");

    // The finders. LAB_00501650 (Latin): a code up to 0xff is the record at that index, any other record 0.
    std::vector<Record> latin_records;
    for (int code = 0; code < 256; ++code) latin_records.push_back({ std::uint16_t(code), std::uint8_t(code % 7 + 1) });
    const auto latin = font_with(latin_records, false);
    assert(latin.find('A') == latin.find(0x41) && code_of(latin, 'A') == 'A');
    assert(code_of(latin, 0x105) == 0 && code_of(latin, 0xffff) == 0);
    // FUN_00501690: a binary search by code over the header's count; a miss is record 31.
    std::vector<Record> wide_records;
    for (int index = 0; index < 40; ++index) wide_records.push_back({ std::uint16_t(0x400 + index * 3), std::uint8_t(index + 1) });
    const auto wide = font_with(wide_records, true);
    assert(code_of(wide, 0x400) == 0x400 && code_of(wide, 0x400 + 39 * 3) == 0x400 + 39 * 3 && code_of(wide, 0x41b) == 0x41b);
    assert(code_of(wide, 0x401) == 0x400 + 31 * 3 && code_of(wide, 'a') == 0x400 + 31 * 3);
    // Fewer than 32 records: a miss has no record 31.
    const auto short_font = font_with({ { 0x400, 2 } }, true);
    assert(short_font.find(0x401) == nullptr && code_of(short_font, 0x400) == 0x400);

    std::printf("test_text_units: ok\n");
    return 0;
} catch (const std::exception& error) {
    std::printf("test_text_units: %s\n", error.what());
    return 1;
}
