// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp bitmap-font parser + text blitter helpers.
//
// D2 stores fonts as a pair:
//   * font<size>.tbl — glyph metrics table, "Woo!\x01" magic + 7 header
//     bytes + 256 * 14-byte glyph records.
//   * font<size>.dc6 — 1 direction × N frames DC6, one frame per glyph
//     indexed by the glyph record's `frame` field.
//
// Glyph record (14 bytes each):
//   u16 code            character code (byte 0/1)
//   u8  unknown1        (usually 0)
//   u8  width           advance width in pixels
//   u8  height          glyph height in pixels
//   3   unknown2        (usually 1, 0, 0)
//   u16 frame           DC6 frame index
//   4   unknown3        (usually 1, 0, 0, char_code_repeated | 0)
//
// Each record's code is a 16-bit unit of game.exe's text; d2d's text is
// UTF-8 of those units (tbl's text_units.hpp). The Latin fonts hold codes 0..0xff,
// the others (LATIN2, CYR, JPN, KOR, CHI) their own units, sorted.
#pragma once

#include <blend.hpp>
#include <colour_text.hpp>
#include <dc6.hpp>
#include <palette.hpp>
#include <text_units.hpp>

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::font {

struct Glyph {
    std::uint16_t code{};
    std::uint8_t  width{};    // advance width (blit + cursor advance)
    std::uint8_t  height{};
    std::uint16_t frame{};    // index into the DC6 sheet
};

class Font {
public:
    Font() = default;

    // Consumes both the .tbl bytes and the already-parsed DC6 sheet. Takes
    // the sheet by value — Font owns it thereafter.
    Font(std::span<const std::byte> tbl_bytes, dc6::Sprite sheet)
        : sheet_(std::move(sheet)) {
        parse_tbl(tbl_bytes);
    }

    [[nodiscard]] const dc6::Sprite& sheet() const noexcept { return sheet_; }
    [[nodiscard]] int line_height() const noexcept { return line_height_; }
    // Byte 10 of the .tbl, the height game.exe centres a button label by
    // (FUN_00501a40).
    [[nodiscard]] int tbl_height() const noexcept { return tbl_height_; }
    [[nodiscard]] std::size_t glyph_count() const noexcept { return records_.size(); }

    // The glyph finder (FUN_00502c60's DAT_00841da0): off, LAB_00501650,
    // the Latin languages'; on, FUN_00501690, the others'
    // (game::language_glyph_search).
    void search_glyphs(bool search) noexcept { search_ = search; }

    // The record drawn for `code`, as game.exe's finder picks it; nullptr
    // only when the font hasn't that record.
    [[nodiscard]] const Glyph* find(std::uint16_t code) const {
        if (!search_) {
            // LAB_00501650: a code up to 0xff indexes the records, any other record 0.
            const std::size_t index = code <= 0xff ? code : 0;
            return index < records_.size() ? &records_[index] : nullptr;
        }
        // FUN_00501690: a binary search over the header's count (+8) of records by
        // code, at most 1001 steps; a miss gives record 31 (records + 0x1b2).
        int low = 0, high = int(std::min<std::size_t>(count_, records_.size())) - 1;
        for (int steps = 1; low <= high && steps <= 0x3e9; ++steps) {
            const int middle = (low + high) / 2;
            const auto middle_code = records_[std::size_t(middle)].code;
            if (code == middle_code) return &records_[std::size_t(middle)];
            if (code < middle_code) high = middle - 1;
            else low = middle + 1;
        }
        return records_.size() > 31 ? &records_[31] : nullptr;
    }

    // `text`'s width as game.exe measures it (FUN_00501840): its widest
    // line, the colour codes taking no room (tbl::text_width).
    [[nodiscard]] int measure(std::string_view text) const {   // 0x5017d0
        return d2d::tbl::text_width(text, [&](char16_t unit) {
            const auto* glyph = find(unit);
            return glyph ? int(glyph->width) : 0;
        });
    }

    // `Target`, here and below: a framebuffer, or what takes a glyph itself (Canvas::glyph).
    // Blit `text` at (x, y) into `fb` (row-major RGBA, size fbW*fbH*4).
    // Uses `pal` to map DC6 palette indices; glyph background (index 0) is
    // transparent. y is the TOP of the glyph row. Returns the cursor's
    // final x position.
    template <class Target>
    int draw(Target& framebuffer,
             std::uint32_t fbW, std::uint32_t fbH,
             const palette::Palette& pal,
             int x, int y, std::string_view text) const {
        return draw_tinted(framebuffer, fbW, fbH, pal, x, y, text, 255, 255, 255);
    }

    // Same as draw(), but multiplies each palette-lookup RGB by (tr, tg, tb)
    // / 255. Handy for coloured text without a per-colour font DC6 — pass
    // (255, 200, 60) for a rough gold, (255, 96, 96) for red, etc. Not the
    // same as D2's PL2 hue-shift (which does index remapping), but visually
    // close enough for section headers and highlight rows.
    // Rows outside [clip_y0, clip_y1) are skipped (a scrolling text box).
    // A colour code draws nothing (tbl::for_each_drawn_unit).
    template <class Target>
    int draw_tinted(Target& framebuffer,
                    std::uint32_t fbW, std::uint32_t fbH,
                    const palette::Palette& pal,
                    int x, int y, std::string_view text,
                    std::uint8_t tint_red, std::uint8_t tint_green, std::uint8_t tint_blue,
                    int clip_y0 = 0, int clip_y1 = 1 << 30) const {
        d2d::tbl::for_each_drawn_unit(text, [&](char16_t unit) {
            const auto* glyph = find(unit);
            if (!glyph) return;
            const auto& frame = sheet_.frame(0, glyph->frame);
            blit_glyph_tinted(framebuffer, fbW, fbH, pal, frame, x, y, tint_red, tint_green, tint_blue, clip_y0, clip_y1);
            x += glyph->width;
        });
        return x;
    }

    // FUN_00501a80 hands glyphs to FUN_004f64b0 at a bottom-left anchor.
    // Unlike draw_tinted, each frame's own height determines its top.
    // `multiply`: draw mode 4, the renderer's slot 0x42 (FUN_00511d70),
    // which FUN_004fb010 points at the PL2's multiplicative table: each
    // channel fg * bg / 255 (FUN_00605aa0). A button label draws so.
    // 0x501c30: a label's glyphs, centred or from x.
    template <class Target>
    int draw_tinted_baseline(Target& framebuffer,
                             std::uint32_t framebuffer_width, std::uint32_t framebuffer_height,
                             const palette::Palette& palette, int x, int baseline,
                             std::string_view text, std::uint8_t tint_red,
                             std::uint8_t tint_green, std::uint8_t tint_blue,
                             bool multiply = false) const {
        d2d::tbl::for_each_drawn_unit(text, [&](char16_t unit) {
            const auto* glyph = find(unit);
            if (!glyph) return;
            const auto& frame = sheet_.frame(0, glyph->frame);
            blit_glyph_tinted(framebuffer, framebuffer_width, framebuffer_height, palette, frame,
                             x + frame.offset_x, baseline + frame.offset_y - int(frame.height) + 1,
                             tint_red, tint_green, tint_blue, 0, 1 << 30, multiply);
            x += glyph->width;
        });
        return x;
    }

private:
    template <class Target>
    static void blit_glyph_tinted(Target& framebuffer,
                                  std::uint32_t fbW, std::uint32_t fbH,
                                  const palette::Palette& pal,
                                  const dc6::Frame& frame,
                                  int dst_x, int dst_y,
                                  std::uint8_t tint_red, std::uint8_t tint_green, std::uint8_t tint_blue,
                                  int clip_y0, int clip_y1, bool multiply = false) {
        if constexpr (!std::is_same_v<Target, std::vector<std::uint8_t>>) {
            framebuffer.glyph(frame, pal, dst_x, dst_y, { tint_red, tint_green, tint_blue, 0xFF }, { clip_y0, clip_y1 }, multiply);
        } else
        for (std::uint32_t glyph_y = 0; glyph_y < frame.height; ++glyph_y) {
            const int pixel_y = dst_y + int(glyph_y);
            if (pixel_y < 0 || std::uint32_t(pixel_y) >= fbH || pixel_y < clip_y0 || pixel_y >= clip_y1) continue;
            for (std::uint32_t glyph_x = 0; glyph_x < frame.width; ++glyph_x) {
                const int pixel_x = dst_x + int(glyph_x);
                if (pixel_x < 0 || std::uint32_t(pixel_x) >= fbW) continue;
                const auto idx = frame.pixels[glyph_y * frame.width + glyph_x];
                if (idx == 0) continue;
                const auto colour = pal[idx];
                auto* pixel = &framebuffer[(std::size_t(pixel_y) * fbW + std::uint32_t(pixel_x)) * 4];
                const int red = int(colour.r) * tint_red / 255;
                const int green = int(colour.g) * tint_green / 255;
                const int blue = int(colour.b) * tint_blue / 255;
                if (multiply) {                                    // the PL2's multiply table (palette::blend)
                    const auto mixed = palette::blend(palette::Blend::kMultiply, { pixel[0], pixel[1], pixel[2], 0xFF },
                                                      { std::uint8_t(red), std::uint8_t(green), std::uint8_t(blue), 0xFF });
                    pixel[0] = mixed.r; pixel[1] = mixed.g; pixel[2] = mixed.b;
                    continue;
                }
                pixel[0] = std::uint8_t(red);
                pixel[1] = std::uint8_t(green);
                pixel[2] = std::uint8_t(blue);
                pixel[3] = colour.a;
            }
        }
    }

    void parse_tbl(std::span<const std::byte> bytes) {
        constexpr std::size_t kHdr = 12;
        constexpr std::size_t kRec = 14;
        if (bytes.size() < kHdr) throw std::runtime_error("font: truncated header");
        // "Woo!\x01" magic — first 5 bytes.
        if (bytes[0] != std::byte{0x57} || bytes[1] != std::byte{0x6f}
            || bytes[2] != std::byte{0x6f} || bytes[3] != std::byte{0x21}
            || bytes[4] != std::byte{0x01})
            throw std::runtime_error("font: bad magic");
        // 7 header bytes follow (+8 the record count, byte 10 the font's
        // height), then the 14-byte records.
        count_ = std::size_t(std::uint8_t(bytes[8]) | (std::uint8_t(bytes[9]) << 8));
        tbl_height_ = std::uint8_t(bytes[10]);
        std::size_t offset = kHdr;
        while (offset + kRec <= bytes.size()) {
            Glyph glyph;
            glyph.code   = std::uint16_t(std::uint8_t(bytes[offset + 0])
                                    | (std::uint8_t(bytes[offset + 1]) << 8));
            // p + 2: unknown1
            glyph.width  = std::uint8_t(bytes[offset + 3]);
            glyph.height = std::uint8_t(bytes[offset + 4]);
            // p + 5..7: unknown2
            glyph.frame  = std::uint16_t(std::uint8_t(bytes[offset + 8])
                                    | (std::uint8_t(bytes[offset + 9]) << 8));
            // p + 10..13: unknown3
            records_.push_back(glyph);
            if (glyph.height > line_height_) line_height_ = glyph.height;
            offset += kRec;
        }
    }

    std::vector<Glyph> records_;   // in the file's order
    std::size_t count_ = 0;
    bool search_ = false;
    dc6::Sprite sheet_;
    int         line_height_ = 0;
    int         tbl_height_ = 0;
};

// The edit box's wrap (FUN_00502970, Src/D2WinFont.cpp), over the text's
// 16-bit units (tbl's text_units.hpp), as the box copies them. `glyph_width` is
// the font record's byte +3 (FUN_00501730 via DAT_00841da0). A line feed
// adds no width. 0xff, 'c', and '0'..'6' add no width when three count
// slots remain (the measure's EBX starts at 3). A prefix fits when its
// width is less than or equal to `box_width`. The walk back stops where
// FUN_00526d30 returns 1. `language_id` is FUN_00525150 (0 when the caller
// leaves it unset). Ids other than 6, 8 and 9, including 7: the unit at
// the index is not _isspace (00687006; DAT_0096dfe4 is 0, ctype bit 8,
// codes 9..13 and 32) and the previous unit is. That space stays on the
// line. Ids 6, 8 and 9 read only the unit at the index: return 0 for an
// ASCII letter or digit, and 1 for any other byte. FUN_005028e0 with
// flag 1 then drops one leading space. No such break: the line is the
// longest prefix that fits, and one glyph if even that is over.
// FUN_00526d30 also returns 0 there for the 16-bit units 0x2026, 0x3001,
// 0x3002, 0xff01, 0xff0c, 0xff0e, 0xff1f, 0xff61, 0xff64, 0xff10..0xff19,
// 0xff21..0xff3a and 0xff41..0xff5a (wrap_keeps_with_next).
constexpr bool wrap_keeps_with_next(char16_t unit) {
    return unit == 0x2026 || unit == 0x3001 || unit == 0x3002 || unit == 0xff01 || unit == 0xff0c || unit == 0xff0e
        || unit == 0xff1f || unit == 0xff61 || unit == 0xff64 || (unit >= 0xff10 && unit <= 0xff19)
        || (unit >= 0xff21 && unit <= 0xff3a) || (unit >= 0xff41 && unit <= 0xff5a);
}
template <class GlyphWidth>
auto wrap_edit_box(std::string_view utf8, int box_width, GlyphWidth glyph_width, int language_id = 0) -> std::vector<std::string> {
    const std::u16string text = d2d::tbl::text_units(utf8);
    auto space_unit = [](char16_t code) {
        return code == ' ' || (code >= 9 && code <= 13);
    };
    auto unit_at = [&](int pos) -> char16_t {
        if (pos < 0 || pos >= int(text.size())) return 0;
        return text[std::size_t(pos)];
    };
    auto measured = [&](int origin, int count) {
        if (origin >= int(text.size()) || unit_at(origin) == 0) return 0;
        int total = 0;
        int index = 0;
        int budget = 3;
        int pos = origin;
        while (index < count && pos < int(text.size())) {
            const auto code = unit_at(pos);
            if (code == 0) break;
            if (code == 10) {
                ++pos;
                ++index;
                ++budget;
                continue;
            }
            const bool colour = budget < count && code == 0xff && unit_at(pos + 1) == 'c'
                && unit_at(pos + 2) >= '0' && unit_at(pos + 2) <= '6';
            if (colour) {
                pos += 3;
                index += 3;
                budget += 3;
                continue;
            }
            total += glyph_width(code);
            ++pos;
            ++index;
            ++budget;
        }
        return total;
    };
    const bool other_break = language_id == 6 || language_id == 8 || language_id == 9;
    auto kept_break = [&](int origin, int index) {
        if (index == 0) return true;
        const auto unit = unit_at(origin + index);
        if (other_break) {
            const bool letter = (unit >= 'A' && unit <= 'Z') || (unit >= 'a' && unit <= 'z');
            const bool digit = unit >= '0' && unit <= '9';
            return !letter && !digit && !wrap_keeps_with_next(unit);
        }
        if (space_unit(unit)) return false;
        return space_unit(unit_at(origin + index - 1));
    };
    auto copy_line = [&](int origin, int count) {
        if (origin < int(text.size()) && count > 0 && space_unit(unit_at(origin))) {
            ++origin;
            --count;
        }
        if (origin >= int(text.size()) || count <= 0) return std::string{};
        const auto available = int(text.size()) - origin;
        const int take = count < available ? count : available;
        auto slice = std::u16string_view(text).substr(std::size_t(origin), std::size_t(take));
        const auto end = slice.find(u'\0');
        if (end != std::u16string_view::npos) slice = slice.substr(0, end);
        return d2d::tbl::units_text(slice);
    };
    if (measured(0, int(text.size())) <= box_width) return { std::string(utf8) };

    std::vector<std::string> lines;
    const int length = int(text.size());
    int start = 0;
    while (start <= length) {
        int end = length;
        int measured_width = 0;
        if (length > start) {
            const int base = 1 - start;
            while (true) {
                measured_width = measured(start, base + end);
                if (measured_width <= box_width) break;
                --end;
                if (end <= start) break;
            }
            if (measured_width <= box_width && end > start) {
                int mark = end - start + 1;
                while (end > start) {
                    if (end == length || kept_break(start, mark)) break;
                    --end;
                    --mark;
                }
            }
        }
        if (end == start && length > start) {
            const int base = 1 - start;
            end = length;
            while (end > start) {
                if (measured(start, base + end) <= box_width) break;
                --end;
            }
        }
        lines.push_back(copy_line(start, end - start + 1));
        start = end + 1;
    }
    return lines;
}

}  // namespace d2d::font
