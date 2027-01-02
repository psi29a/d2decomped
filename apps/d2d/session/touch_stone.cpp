// SPDX-License-Identifier: GPL-3.0-or-later
// The touch pages' stone, made of the game's own art: the panel, its buttons, wells and arrows.
#include "input/touch/layout.hpp"
#include "session/touch_paint.hpp"
#include "session/touch_pixels.hpp"

#include "render/canvas.hpp"
#include "scene.hpp"

#include <dc6.hpp>
#include <font.hpp>
#include <palette.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <map>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <vector>

namespace d2d::client {
namespace {

constexpr float kStoneLight = .53f;                          // the stone buttons are lighter than their panel's marble in the game's palette

/** Marble that repeats, from the quest log's 320 x 432 page, whose art is in four pieces. */
d2d::dc6::Frame marble_of(const d2d::dc6::Sprite& art) {
    constexpr int kLeft = 8, kTop = 34, kWide = 300, kHigh = 186;      // the quest log's plain marble, over its text box
    d2d::dc6::Frame tile;
    if (art.frames_per_direction() < 4) return tile;
    tile.width = std::uint32_t(kWide * 2);
    tile.height = std::uint32_t(kHigh * 2);
    tile.pixels.resize(std::size_t(tile.width) * tile.height);
    for (int row = 0; row < kHigh * 2; ++row)                          // mirrored both ways: no seam
        for (int column = 0; column < kWide * 2; ++column) {
            const int x = kLeft + (column < kWide ? column : kWide * 2 - 1 - column), y = kTop + (row < kHigh ? row : kHigh * 2 - 1 - row);
            const auto& piece = art.frame(0, x >= 256 ? 1 : 0);
            if (x % 256 >= int(piece.width) || y >= int(piece.height)) continue;
            tile.pixels[std::size_t(row) * tile.width + std::size_t(column)] = piece.pixels[std::size_t(y) * piece.width + std::size_t(x % 256)];
        }
    return tile;
}

/** Where along the art `at` of the box is: the ends keep their shape, `end` of the art is `end_shown` of the box. */
float along(float point, float shown, float whole, float end, float end_shown) {
    if (end <= 0.f) return point * whole / shown;
    if (point < end_shown) return point * end / end_shown;
    if (point > shown - end_shown) return whole - (shown - point) * end / end_shown;
    return end + (point - end_shown) * (whole - 2 * end) / (shown - 2 * end_shown);
}

struct Weight { int pixel; float part; };
/** The art's pixels one of the box's shows, and how much of each. */
std::vector<Weight> weights(float from, float until, int most) {
    const float middle = (from + until) * .5f, reach = std::max(1.f, until - from) * .5f;
    std::vector<Weight> out;
    float sum = 0.f;
    for (int at = int(std::floor(middle - reach)); at < int(std::ceil(middle + reach)); ++at) {
        const float part = std::min(middle + reach, float(at + 1)) - std::max(middle - reach, float(at));
        if (part <= 0.f) continue;
        out.push_back({ std::clamp(at, 0, most - 1), part });
        sum += part;
    }
    for (auto& weight : out) weight.part /= sum;
    return out;
}

using ArtKey = std::tuple<const void*, std::array<float, 8>, std::array<float, 2>, int, std::uint64_t>;
struct KeptCut { Stamp stamp; std::uint64_t used = 0; };
std::map<ArtKey, KeptCut> kept_cuts;
std::uint64_t art_frame = 0;
d2d::dc6::Frame marble;                                      // kept: a cut's key is its address

/** The panel's marble in the button's own colours: each of its shades becomes the button's that as large a part of it is darker than. */
std::array<std::uint8_t, 256> stone_shades(const d2d::dc6::Frame& button, const touch::Box& field, const d2d::palette::Palette& palette) {
    const auto light = [&](std::uint8_t index) { const auto colour = palette.entries()[index]; return 3 * int(colour.r) + 6 * int(colour.g) + int(colour.b); };
    std::vector<std::uint8_t> stone, veins(marble.pixels);
    for (int y = int(field.y); y < int(field.y + field.height); ++y)
        for (int x = int(field.x); x < int(field.x + field.width); ++x) stone.push_back(button.pixels[std::size_t(y) * button.width + std::size_t(x)]);
    std::ranges::stable_sort(stone, {}, light);
    std::ranges::stable_sort(veins, {}, light);
    std::array<std::uint8_t, 256> out{};
    for (std::size_t from = 0; from < veins.size();) {
        std::size_t last = from;
        while (last < veins.size() && veins[last] == veins[from]) ++last;
        out[veins[from]] = stone[(from + last) / 2 * stone.size() / veins.size()];
        from = last;
    }
    return out;
}

/** The game's wide button made `wide` x `high` of its own pixels: its corners as they are, its rim drawn out between them, and marble within. */
d2d::dc6::Frame carve(const d2d::dc6::Frame& from, int wide, int high, int part, const d2d::palette::Palette& palette) {
    constexpr int kDown = 27, kRimAcross = 21, kRimTop = 11, kRimFoot = 9, kSoft = 5;   // a corner with its blue stone; the rim's depth at the sides, over and under; where the marble comes in
    const touch::Box field{ 30.f, 14.f, float(from.width) - 60.f, float(from.height) - 26.f };
    const int across = std::min(42, wide / 2 - 1);
    const auto place = [](int point, int shown, int whole, int end) {
        if (point < end) return point;
        if (point >= shown - end) return whole - (shown - point);
        return end + (point - end) * (whole - 2 * end) / (shown - 2 * end);
    };
    const bool veined = marble.width > 0 && field.width > 0.f && field.height > 0.f;
    const auto shades = veined ? stone_shades(from, field, palette) : std::array<std::uint8_t, 256>{};
    d2d::dc6::Frame out;
    out.width = std::uint32_t(wide);
    out.height = std::uint32_t(high);
    out.pixels.resize(std::size_t(wide) * std::size_t(high));
    for (int row = 0; row < high; ++row)
        for (int column = 0; column < wide; ++column) {
            auto& pixel = out.pixels[std::size_t(row) * std::size_t(wide) + std::size_t(column)];
            pixel = from.pixels[std::size_t(place(row, high, int(from.height), kDown)) * from.width + std::size_t(place(column, wide, int(from.width), across))];
            const int side = std::min(column, wide - 1 - column), end = std::min(row, high - 1 - row);
            // How far within the rim it is; in a corner, from the leaves too.
            int depth = std::min({ side - kRimAcross, row - kRimTop, high - 1 - row - kRimFoot });
            if (side < 42 && end < kDown) depth = std::min(depth, (side - kRimAcross) + (end - kRimTop) - 14);
            if (!veined || depth < 0 || (depth < kSoft && (column * 7 + row * 5 + column * row) % kSoft >= depth)) continue;
            pixel = shades[marble.pixels[std::size_t(row + 53 * part) % marble.height * marble.width + std::size_t(column + 97 * part) % marble.width]];
        }
    return out;
}
std::map<std::tuple<std::uint32_t, int, int, int>, d2d::dc6::Frame> carved_kept;   // by the picture, its size and its part of the marble; as the marble's, their addresses are keys
std::map<std::pair<const d2d::font::Font*, std::string>, d2d::dc6::Frame> kept_lines;   // letters set in a line, to be drawn larger
std::map<std::pair<const d2d::palette::Palette*, TouchColour>, d2d::palette::Palette> kept_inks;
std::map<const d2d::dc6::Frame*, d2d::dc6::Frame> minuses;

/** A skill's picture as it's seen: its white in bands of silver, as the signs are (TouchPainter::figure), and what its button's state does to it. */
d2d::palette::Rgba worked(std::array<float, 3> colour, float across, float down, TouchPainter::Finish finish) {
    if (const float white = std::clamp((std::ranges::min(colour) - 110.f) / 110.f, 0.f, 1.f); white > 0.f) {
        const float along = across * .55f + down, silver = (236.f - 64.f * along / 1.55f + 20.f * std::sin(along / .17f)) / 255.f, kept = 1.f - white + white * silver;
        colour = { colour[0] * kept, colour[1] * kept * .992f, colour[2] * kept * .965f };
    }
    if (finish == TouchPainter::Finish::Off) {
        const float grey = .299f * colour[0] + .587f * colour[1] + .114f * colour[2];
        colour = { .5f * grey + 14.f, .2f * grey + 5.f, .17f * grey + 4.f };
    }
    const float light = finish == TouchPainter::Finish::Pressed ? 1.25f : 1.f;
    const auto channel = [&](std::size_t index) { return std::uint8_t(std::min(255, int(colour[index] * light)) / 3 * 3); };   // in threes: fewer colours to a stamp
    return { channel(0), channel(1), channel(2), 0xFF };
}

constexpr std::size_t kMostCuts = 512;
constexpr std::uint64_t kUnusedFrames = 30;

}  // namespace

/** Between frames: the canvas's list points at the cuts till it's painted. */
void TouchPainter::begin_art(bool ramped) {
    static std::uint64_t palette_was = 0;
    static const d2d::dc6::Sprite* made_from = nullptr;
    ++art_frame;
    const auto palette_now = palette_number_ = fingerprint(*palette_);
    bool stale = std::exchange(palette_was, palette_now) != palette_now || ramped;
    if (made_from != &scene_->quest_bg || (marble.width == 0 && scene_->quest_bg.frames_per_direction() >= 4)) {
        made_from = &scene_->quest_bg;
        marble = marble_of(scene_->quest_bg);
        stale = true;
    }
    if (stale || carved_kept.size() > 200 || kept_lines.size() > 200) { kept_cuts.clear(); carved_kept.clear(); kept_lines.clear(); kept_inks.clear(); minuses.clear(); }
    else if (kept_cuts.size() > kMostCuts) std::erase_if(kept_cuts, [](const auto& cut) { return cut.second.used + kUnusedFrames < art_frame; });
}

void TouchPainter::art(const touch::Box& where, const d2d::dc6::Frame& frame, const Cut& cut) const {
    const touch::Box box{ std::round(where.x), std::round(where.y), std::round(where.x + where.width) - std::round(where.x), std::round(where.y + where.height) - std::round(where.y) };
    const touch::Box from = cut.from.shown() ? cut.from : touch::Box{ 0.f, 0.f, float(frame.width), float(frame.height) };
    if (box.width < 1.f || box.height < 1.f || from.x + from.width > float(frame.width) || from.y + from.height > float(frame.height)) return;
    const ArtKey key{ &frame, { box.x, box.y, box.width, box.height, from.x, from.y, from.width, from.height }, { cut.end, cut.light }, int(cut.mirror_x) + 2 * int(cut.mirror_y) + 4 * int(cut.round) + 8 * int(cut.finish), cut.pal ? fingerprint(*cut.pal) : 0 };
    const auto& palette = cut.pal ? *cut.pal : *palette_;
    auto found = kept_cuts.find(key);
    if (found == kept_cuts.end()) {
        const int wide = int(box.width), high = int(box.height);
        const float end_shown = std::min(cut.end * box.height / from.height, box.width * .5f - .5f);
        std::vector<std::vector<Weight>> across(std::size_t(wide), std::vector<Weight>{});
        for (int x = 0; x < wide; ++x) {
            const int source = cut.mirror_x ? wide - 1 - x : x;
            across[std::size_t(x)] = weights(along(float(source), box.width, from.width, cut.end, end_shown), along(float(source + 1), box.width, from.width, cut.end, end_shown), int(from.width));
        }
        const float least = box.height < from.height ? .3f : .5f;          // shrunk, a bow's string stays
        Sketch sketch(int(box.x), int(box.y), wide, high);
        for (int y = 0; y < high; ++y) {
            const int source = cut.mirror_y ? high - 1 - y : y;
            const auto down = weights(float(source) * from.height / box.height, float(source + 1) * from.height / box.height, int(from.height));
            for (int x = 0; x < wide; ++x) {
                if (cut.round && std::hypot(float(x) + .5f - box.width * .5f, float(y) + .5f - box.height * .5f) > box.width * .5f) continue;
                std::array<float, 4> sum{};
                for (const auto& row : down)
                    for (const auto& column : across[std::size_t(x)]) {
                        const auto index = frame.pixels[(std::size_t(from.y) + std::size_t(row.pixel)) * frame.width + std::size_t(from.x) + std::size_t(column.pixel)];
                        if (index == 0) continue;
                        const auto colour = palette.entries()[index];
                        const float part = row.part * column.part;
                        sum[0] += float(colour.r) * part;
                        sum[1] += float(colour.g) * part;
                        sum[2] += float(colour.b) * part;
                        sum[3] += part;
                    }
                if (sum[3] < least) continue;
                if (cut.finish != Finish::Game) {
                    const float source_x = (from.x + (float(x) + .5f) * from.width / box.width) / float(frame.width), source_y = (from.y + (float(y) + .5f) * from.height / box.height) / float(frame.height);
                    sketch.dot(int(box.x) + x, int(box.y) + y, unramped(worked({ sum[0] / sum[3], sum[1] / sum[3], sum[2] / sum[3] }, source_x, source_y, cut.finish)));
                    continue;
                }
                const auto channel = [&](float value) { return std::uint8_t(std::min(255, int(value / sum[3] * cut.light) / 3 * 3)); };   // in threes: fewer colours to a stamp
                sketch.dot(int(box.x) + x, int(box.y) + y, { channel(sum[0]), channel(sum[1]), channel(sum[2]), 0xFF });
            }
        }
        found = kept_cuts.emplace(key, KeptCut{ sketch.stamp() }).first;
    }
    found->second.used = art_frame;
    canvas_->stamp(found->second.stamp, seen_at(1.f));
}

void TouchPainter::art(const touch::Box& box, const d2d::dc6::Sprite& sprite, std::uint32_t frame, const Cut& cut) const {
    if (frame < sprite.frames_per_direction()) art(box, sprite.frame(0, frame), cut);
}

void TouchPainter::art(const touch::Box& box, const d2d::dc6::Sprite& sprite, std::uint32_t frame) const { art(box, sprite, frame, Cut{}); }

void TouchPainter::panel(const touch::Box& box) const {
    fill(box, { 62, 60, 57 });                               // what shows without the art
    if (marble.width > 0)
        for (int y = int(box.y); y < int(box.y + box.height); y += int(marble.height))
            for (int x = int(box.x); x < int(box.x + box.width); x += int(marble.width)) {
                const float wide = std::min(float(marble.width), std::floor(box.x + box.width) - float(x)), high = std::min(float(marble.height), std::floor(box.y + box.height) - float(y));
                art({ float(x), float(y), wide, high }, marble, { .from = { 0.f, 0.f, wide, high } });
            }

    // The carving round an open panel of the game's, 0.44 its size: strips along the sides, corners over them.
    const auto& border = scene_->border_frame;
    if (border.frames_per_direction() < 7) return;
    constexpr float kStrip = 15.f, kCorner = 25.f;
    constexpr int kAcross = 5, kDown = 8;
    const float right = box.x + box.width, foot = box.y + box.height, piece_wide = box.width / float(kAcross), piece_high = box.height / float(kDown);
    for (int piece = 0; piece < kAcross; ++piece)
        for (const float y : { box.y, foot - kStrip }) {
            const float x = box.x + float(piece) * piece_wide, first = piece_wide * 84.f / 282.f;      // one strip, in two frames
            art({ x, y, first, kStrip }, border, 5, { .from = { 60, 5, 84, 34 } });
            art({ x + first, y, piece_wide - first, kStrip }, border, 6, { .from = { 0, 5, 198, 34 } });
        }
    for (int piece = 0; piece < kDown; ++piece)
        for (const bool left : { true, false })
            art({ left ? box.x : right - kStrip, box.y + float(piece) * piece_high, kStrip, piece_high }, border, 6, { .from = { 219, 61, 34, 166 }, .mirror_x = left });
    for (const bool to_right : { false, true })
        for (const bool low : { false, true })
            art({ to_right ? right - kCorner : box.x, low ? foot - kCorner : box.y, kCorner, kCorner }, border, 5, { .from = { 1, 2, 58, 58 }, .mirror_x = to_right, .mirror_y = low });
}

void TouchPainter::carved(const touch::Box& box, Stone kind, bool pressed) const {
    using namespace touch_colours;
    const auto& sprite = scene_->tall_button;
    if (sprite.frames_per_direction() == 0) { plate(box, kDimGold, 1.f); return; }
    const std::uint32_t frame = (pressed || kind == Stone::Chosen) && sprite.frames_per_direction() > 1 ? 1 : 0;
    const auto& from = sprite.frame(0, frame);
    const float scale = std::min({ 1.1f, box.height / float(from.height), box.width / 110.f });
    const int wide = std::max(110, int(std::lround(box.width / scale))), high = std::max(int(from.height), int(std::lround(box.height / scale)));
    const int part = (int(box.x) / 60 + int(box.y) / 60 * 3) % 5;   // not all alike
    auto found = carved_kept.find({ frame, wide, high, part });
    if (found == carved_kept.end()) found = carved_kept.emplace(std::tuple{ frame, wide, high, part }, carve(from, wide, high, part, *palette_)).first;
    art(box, found->second, { .light = kind == Stone::Dead ? kStoneLight * .6f : kStoneLight });
    if (kind == Stone::Chosen) outline(box, kGlow, 3);
}

void TouchPainter::stone_button(const touch::Box& box, std::string_view words, Stone kind, bool pressed, std::string_view like) const {
    using namespace touch_colours;
    carved(box, kind, pressed);
    const auto& large = scene_->font24;
    const auto& longest = large.line_height() > 0 && large.measure(like) > large.measure(words) ? like : words;
    const auto& font = box.height < 40.f || words.find('\n') != std::string_view::npos ? scene_->font : largest(longest, box.width * (box.height < 90.f ? .84f : .72f), box.height < 90.f ? float(large.line_height()) : box.height);
    const float down = pressed ? 1.f : 0.f;
    const auto& colour = kind == Stone::Lit || kind == Stone::Chosen ? kLit : kind == Stone::Plain ? kPlain : kind == Stone::Warns ? kFoe : kDead;
    const auto end = words.find('\n');
    const float rim = end == std::string_view::npos ? 8.f : 20.f;   // two lines keep clear of the corners
    float scale = 1.f;
    const auto larger = [&](std::string_view widest, float lines) {
        const float wide = float(font.measure(font.measure(like) > font.measure(widest) ? like : widest)), high = float(font.line_height()) * lines;
        if (letters > 1.f && wide > 0.f) scale = std::clamp(std::min(box.width * .8f / wide, box.height * .72f / high), 1.f, letters);
    };
    const auto one = [&](std::string_view line, float middle, std::string_view widest) {
        const auto& fits = &font != &large && float(font.measure(widest)) > box.width - rim && scene_->font_small.line_height() > 0 ? scene_->font_small : font;
        words_larger(fits, box.centre_x() + down, std::round(middle - float(fits.line_height()) * scale * .5f) + down, line, colour, scale);
    };
    // Two words too wide for a high button go one under the other, as two lines do.
    if (const auto gap = end != std::string_view::npos ? end : words.find(' '); box.height >= 45.f && gap != std::string_view::npos && (gap == end || float(font.measure(words)) > box.width - 8.f)) {
        const auto above = words.substr(0, gap), below = words.substr(gap + 1), widest = font.measure(above) > font.measure(below) ? above : below;
        larger(widest, 2.f);
        one(above, box.centre_y() - 9.f * scale, widest);
        one(below, box.centre_y() + 9.f * scale, widest);
    } else { larger(words, 1.f); one(words, box.centre_y(), words); }
}

void TouchPainter::icon_button(const touch::Box& box, const Face& face, Stone kind, bool pressed) const {
    using namespace touch_colours;
    carved(box, kind, pressed);
    const float down = pressed ? 1.f : 0.f;
    const auto& colour = kind == Stone::Lit || kind == Stone::Chosen ? kLit : kind == Stone::Dead ? kDead : kPlain;
    const auto& large = scene_->font24;
    const int lit = kind == Stone::Dead ? 2 : 4;
    if (face.beside) {
        const float side = std::round(std::min(box.height * .62f, box.width * .3f));
        const auto& font = large.line_height() > 0 && float(large.measure(face.words)) <= box.width * .84f - side ? large : scene_->font;
        const float left = std::round(box.centre_x() - (side + 4.f + float(font.measure(face.words))) * .5f) + down;
        figure({ left, std::round(box.centre_y() - side * .5f) + down, side, side }, face.sign, lit);
        static_cast<void>(words(font, left + side + 4.f, std::round(box.centre_y() - float(font.line_height()) * .5f) + down, face.words, colour));   // its end isn't needed
        return;
    }
    const auto& font = box.height > 125.f && large.line_height() > 0 && float(large.measure(face.words)) <= box.width * .86f ? large
        : float(scene_->font.measure(face.words)) > box.width - 8.f && scene_->font_small.line_height() > 0 ? scene_->font_small : scene_->font;
    const float high = float(font.line_height()), side = std::round(std::min(box.height * .58f, box.width * .72f)), top = std::round(box.y + (box.height - side - high) * .42f);
    figure({ std::round(box.centre_x() - side * .5f) + down, top + down, side, side }, face.sign, lit);
    words_centred(font, box.centre_x() + down, std::round(top + side + (box.y + box.height - top - side) * .42f - high * .5f) + down, face.words, colour);
}

void TouchPainter::plus_button(const touch::Box& box, bool live, bool pressed) const {
    if (scene_->level_button.frames_per_direction() > 0) { art(box, scene_->level_button, !live ? 2 : pressed ? 1 : 0); return; }
    plate(box);
    words_centred(scene_->font, box.centre_x(), box.centre_y() - 8.f, "+", live ? touch_colours::kLit : touch_colours::kOld);
}

void TouchPainter::minus_button(const touch::Box& box, bool live, bool pressed) const {
    const auto& plus = scene_->level_button;
    const std::uint32_t state = !live ? 2 : pressed ? 1 : 0;
    if (state < plus.frames_per_direction()) {
        auto [made, fresh] = minuses.try_emplace(&plus.frame(0, state));
        if (fresh) made->second = state == 1 ? pressed_minus(plus.frame(0, 0), plus.frame(0, 1), *palette_) : minus_of(plus.frame(0, state), *palette_);
        art(box, made->second, Cut{});
        return;
    }
    plate(box);
    words_centred(scene_->font, box.centre_x(), box.centre_y() - 8.f, "-", live ? touch_colours::kLit : touch_colours::kOld);
}

void TouchPainter::heading(const touch::Box& box, std::string_view text, const TouchColour& colour, float larger, bool from_left) const {
    const auto& font = largest(text, box.width, box.height);
    const float wide = float(std::max(font.measure(text), 1)), scale = std::clamp(std::min(box.width / wide, box.height / float(font.line_height())), 1.f, larger);
    words_larger(font, from_left ? box.x + wide * scale * .5f : box.centre_x(), std::round(box.centre_y() - float(font.line_height()) * scale * .5f), text, colour, scale);
}

void TouchPainter::words_within(const d2d::font::Font& font, float width, float centre_x, float middle_y, std::string_view text, const TouchColour& colour) const {
    const auto& fits = float(font.measure(text)) <= width ? font : scene_->font;
    const float scale = std::min(1.f, width / float(std::max(fits.measure(text), 1)));
    words_larger(fits, centre_x, std::round(middle_y - float(fits.line_height()) * scale * .5f), text, colour, scale);
}

/** A line of the game's letters, larger by `scale`: its own pixels, blended as other art is, in the colour `words` gives them. */
void TouchPainter::words_larger(const d2d::font::Font& font, float centre_x, float y, std::string_view text, const TouchColour& colour, float scale) const {
    if (std::abs(scale - 1.f) < .01f) { words_centred(font, centre_x, y, text, colour); return; }
    auto [line, fresh] = kept_lines.try_emplace({ &font, std::string(text) });
    auto& frame = line->second;
    if (fresh) frame = letters_of(font, text);
    if (frame.width == 0) return;
    const auto& from_ink = ink_of(font);
    const auto tint = tint_of(colour);
    auto [ink, new_ink] = kept_inks.try_emplace({ &from_ink, tint });
    if (new_ink) {
        std::array<d2d::palette::Rgba, 256> colours{};
        for (std::size_t at = 0; at < std::min(colours.size(), from_ink.entries().size()); ++at) {
            const auto from = from_ink.entries()[at];
            colours[at] = { std::uint8_t(int(from.r) * tint[0] / 255), std::uint8_t(int(from.g) * tint[1] / 255), std::uint8_t(int(from.b) * tint[2] / 255), 0xFF };
        }
        ink->second = d2d::palette::Palette(colours);
    }
    const float wide = std::round(float(frame.width) * scale);
    art({ std::round(centre_x - wide * .5f), std::round(y - float(ink_drop(font)) * scale), wide, std::round(float(frame.height) * scale) }, frame, { .pal = &ink->second });
}

void TouchPainter::sign_button(const touch::Box& box, bool plus, bool pressed) const {
    stone_button(box, "", Stone::Lit, pressed);
    const float down = pressed ? 1.f : 0.f, x = std::round(box.centre_x()) + down, y = std::round(box.centre_y()) + down, reach = std::round(box.width * .21f);
    constexpr TouchColour kSign{ 242, 226, 178 };
    fill({ x - reach, y - 2.f, 2 * reach, 5.f }, kSign);
    if (plus) fill({ x - 2.f, y - reach, 5.f, 2 * reach }, kSign);
}

void TouchPainter::well(const touch::Box& box, float seen) const {
    fill(box, touch_colours::kDark, seen);
    well_edge(box);
}

void TouchPainter::ground(const touch::Box& box, bool edge) const {
    constexpr int kSteps = 9;                                // from #38322B at the edge to #7A7163 in the middle
    for (int step = 0; step < kSteps; ++step) {
        const float inset = std::round(std::min(box.width, box.height) * .045f * float(step));
        const auto lit = [&](int from, int end) { return from + (end - from) * step / (kSteps - 1); };
        fill({ box.x + inset, box.y + inset, box.width - 2 * inset, box.height - 2 * inset }, { lit(56, 122), lit(50, 113), lit(43, 99) });
    }
    if (edge) well_edge(box);
}

void TouchPainter::well_edge(const touch::Box& box) const {
    using namespace touch_colours;
    const float left = std::floor(box.x), top = std::floor(box.y), wide = std::floor(box.x + box.width) - left, high = std::floor(box.y + box.height) - top;
    constexpr TouchColour kSoft{ 150, 124, 70 };
    fill({ left, top, wide, 1 }, kEdge);
    fill({ left, top, 1, high }, kEdge);
    fill({ left, top + high - 1, wide, 1 }, kSoft);
    fill({ left + wide - 1, top, 1, high }, kSoft);
    outline({ left + 1, top + 1, wide - 2, high - 2 }, kEdgeShade, 1);
}

void TouchPainter::bright_frame(const touch::Box& box, const TouchColour& inside, float seen) const {
    using namespace touch_colours;
    fill(box, inside, seen);
    outline({ box.x - 1.f, box.y - 1.f, box.width + 2.f, box.height + 2.f }, { 150, 112, 48 }, 1);
    outline(box, kGlow, 2);
}

void TouchPainter::glow_frame(const touch::Box& box) const {
    using namespace touch_colours;
    for (int out = 8; out > 3; --out) outline({ box.x - float(out), box.y - float(out), box.width + 2.f * float(out), box.height + 2.f * float(out) }, { 255, 190, 70 }, 1, .5f / float(out - 2));
    outline({ box.x - 3.f, box.y - 3.f, box.width + 6.f, box.height + 6.f }, kGlow, 3);
}

void TouchPainter::arrow(float x, float centre_y, float length) const {
    const auto stroke = [&](float from_x, float from_y, float to_x, float to_y) { line(from_x, from_y, to_x, to_y, { 217, 180, 90 }, false); };
    const float y = std::round(centre_y), tip = x + length;
    stroke(x, y - 1.f, tip, y - 1.f);
    stroke(tip, y - 1.f, tip - 9.f, y - 9.f);
    stroke(tip, y - 1.f, tip - 9.f, y + 7.f);
}

}  // namespace d2d::client
