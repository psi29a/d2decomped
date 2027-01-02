// SPDX-License-Identifier: GPL-3.0-or-later
#include "panels/pad_prompt.hpp"

#include "common.hpp"
#include "input/pad_glyph.hpp"
#include "input/pad_text.hpp"
#include "panels/gamemenu.hpp"
#include "render/canvas.hpp"
#include "render/draw_list.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "skills/pad.hpp"

#include <d2s_items.hpp>
#include <dc6.hpp>
#include <palette.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <span>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {
int chosen(int size) { return std::clamp(size < 0 ? g_pad_prompts.size : size, 0, pad::kTextSizes - 1); }
}  // namespace

int prompt_height(int size) { return std::array{ 16, 22, 28 }[std::size_t(chosen(size))]; }

pad::PromptLook prompt_look(const Scene& scene, const std::array<std::uint8_t, 3>& tint, int size) {
    const int level = chosen(size);
    // The small font's own style, larger: Font16 and Font24 are capitals, thin on a button.
    const auto* wanted = level == 2 ? &scene.font_formal12 : level == 1 ? &scene.font_formal11 : &scene.font_small;
    const auto* font = wanted->line_height() > 0 ? wanted : &scene.font;
    return { font, scene.act_pal.entries().empty() ? &scene.pal : &scene.act_pal, g_pad_prompts.family, prompt_height(level), tint, font == &scene.font_formal12 ? 8 : 0, g_pad_prompts.twice };
}

int prompt_width(const Scene& scene, std::string_view prompt, int size) { return pad::measure_prompt(prompt_look(scene, kPromptGold, size), prompt); }

int fitting_size(const Scene& scene, std::string_view prompt, int width, int height) {
    return pad::size_that_fits(g_pad_prompts.size, width, height, [&](int size) { return std::pair{ prompt_width(scene, prompt, size), prompt_height(size) }; });
}

int draw_prompt(const Canvas& framebuffer, const Scene& scene, int left, int top, std::string_view prompt,
                const std::array<std::uint8_t, 3>& tint, const pad::HoldRing& ring, int size) {
    return pad::draw_prompt(framebuffer, prompt_look(scene, tint, size), left, top, prompt, ring);
}

void draw_prompt_within(const Canvas& framebuffer, const Scene& scene, const std::array<int, 4>& box, std::string_view prompt,
                        const std::array<std::uint8_t, 3>& tint) {
    const int size = fitting_size(scene, prompt, box[2], box[3]);
    draw_prompt(framebuffer, scene, box[0] + (box[2] - prompt_width(scene, prompt, size)) / 2, box[1] + (box[3] - prompt_height(size)) / 2, prompt, tint, {}, size);
}

void draw_enlarged(const Canvas& framebuffer, const std::array<int, 4>& from, int left, int top, float scale,
                   const std::function<void(const Canvas&)>& paint) {
    static std::vector<std::uint8_t> buffer;                  // kept from draw to draw; only the box is cleared
    const int row_width = fb_width(framebuffer);
    buffer.resize(std::size_t(row_width) * std::size_t(fb_height()) * 4);
    const auto offset = [&](int x, int y) { return (std::size_t(y) * std::size_t(row_width) + std::size_t(x)) * 4; };
    const int from_left = std::clamp(from[0], 0, row_width), from_top = std::clamp(from[1], 0, fb_height());
    const int width = std::min(from[2], row_width - from_left), height = std::min(from[3], fb_height() - from_top);
    if (width <= 0 || height <= 0) return;
    for (int y = from_top; y < from_top + height; ++y) std::fill_n(buffer.begin() + std::ptrdiff_t(offset(from_left, y)), std::size_t(width) * 4, std::uint8_t(0));
    paint(buffer);
    std::uint64_t mark = std::bit_cast<std::uint32_t>(scale);
    for (int y = from_top; y < from_top + height; ++y) mark = fingerprint(std::span(buffer).subspan(offset(from_left, y), std::size_t(width) * 4), mark);
    static StampBook texts(64);
    framebuffer.stamp(texts.of({ mark, std::uint64_t(width), std::uint64_t(height) }, [&] {
        const int across = int(float(width) * scale), down = int(float(height) * scale);
        Sketch sketch(0, 0, across, down);
        // Each pixel between the four it falls among.
        for (int y = 0; y < down; ++y) {
            const float place_y = std::clamp((float(y) + .5f) / scale - .5f, 0.f, float(height - 1));
            const int upper = int(place_y), lower = std::min(upper + 1, height - 1);
            for (int x = 0; x < across; ++x) {
                const float place_x = std::clamp((float(x) + .5f) / scale - .5f, 0.f, float(width - 1));
                const int nearer = int(place_x), further = std::min(nearer + 1, width - 1);
                const float part_x = place_x - float(nearer), part_y = place_y - float(upper);
                const auto light = [&](std::size_t channel) {
                    const auto texel = [&](int column, int row) { return float(buffer[offset(from_left + column, from_top + row) + channel]); };
                    return std::uint8_t((texel(nearer, upper) * (1 - part_x) + texel(further, upper) * part_x) * (1 - part_y)
                                      + (texel(nearer, lower) * (1 - part_x) + texel(further, lower) * part_x) * part_y);
                };
                const d2d::palette::Rgba colour{ light(0), light(1), light(2), 0xFF };
                if (colour.r != 0 || colour.g != 0 || colour.b != 0) sketch.dot(x, y, colour);
            }
        }
        return sketch.stamp();
    }), left, top, kLighter);
}

void draw_prompt_plate(const Canvas& framebuffer, const Scene& scene, int centre, int top, std::string_view prompt,
                       const std::array<std::uint8_t, 3>& tint, const pad::HoldRing& ring) {
    if (prompt.empty()) return;
    const int size = fitting_size(scene, prompt, fb_width(framebuffer) - 16, fb_height());
    const int width = prompt_width(scene, prompt, size);
    const int left = std::max(8, std::min(centre - width / 2, fb_width(framebuffer) - width - 8));
    darken_box(framebuffer, left - 8, top - 3, width + 16, prompt_height(size) + 6);
    draw_prompt(framebuffer, scene, left, top, prompt, tint, ring, size);
}

void draw_prompt_bar(const Canvas& framebuffer, const Scene& scene, int bottom, std::span<const std::string> prompts, const pad::HoldRing& ring) {
    static constexpr int kGap = 16;
    const int most = fb_width(framebuffer) - 32;
    std::vector<std::vector<const std::string*>> rows(1);
    std::vector<int> widths(1, 0);
    for (const auto& prompt : prompts) {
        const int width = prompt_width(scene, prompt);
        if (!rows.back().empty() && widths.back() + kGap + width > most) {
            rows.emplace_back();
            widths.push_back(0);
        }
        widths.back() += (rows.back().empty() ? 0 : kGap) + width;
        rows.back().push_back(&prompt);
    }
    if (rows.front().empty()) return;
    const int pitch = prompt_height() + 4;
    int top = bottom - pitch * int(rows.size());
    for (std::size_t row = 0; row < rows.size(); ++row, top += pitch) {
        int left = (fb_width(framebuffer) - widths[row]) / 2;
        darken_box(framebuffer, left - 8, top - 2, widths[row] + 16, pitch);
        for (const auto* prompt : rows[row]) left = draw_prompt(framebuffer, scene, left, top, *prompt, kPromptGold, ring) + kGap;
    }
}

namespace {

using Light = std::array<float, 3>;

[[nodiscard]] float brightness(const d2d::palette::Rgba& colour) { return float(int(colour.r) + int(colour.g) + int(colour.b)) / 3.f; }

// The skill icons' own stone: Attack's icon, each pixel of its arrows from a bare one across the middle.
[[nodiscard]] Light icon_stone(const d2d::dc6::Frame& icon, const d2d::palette::Palette& pal, int x, int y) {
    constexpr float kBare = 105.f;                      // the arrows are lighter
    constexpr int kEdge = 3;                            // the raised edge goes round as it is
    const int width = int(icon.width), height = int(icon.height), across = width - 1 - x, down = height - 1 - y;
    const auto colour = [&](int column, int row) { return pal[icon.pixels[std::size_t(row) * icon.width + std::size_t(column)]]; };
    auto found = colour(x, y);
    if (std::min({ x, y, across, down }) >= kEdge)
        for (const auto& [column, row] : { std::pair{ x, y }, std::pair{ across, y }, std::pair{ x, down }, std::pair{ across, down }, std::pair{ kEdge + x % 4, height - 1 - kEdge - y % 8 } }) {
            found = colour(column, row);
            if (brightness(found) < kBare) break;
        }
    return { float(found.r), float(found.g), float(found.b) };
}

// An action's shape on the 48-pixel square: how much of it covers (x, y), and how light it is there, 0..1.
struct Shape { float cover = 0, light = 1; };

}  // namespace

bool draw_action_icon(const Canvas& framebuffer, const Scene& scene, int action, int left, int top, int side, int light, bool named) {
    return draw_action_icon(framebuffer, scene, action, left, top, side, light, named, {});
}

bool draw_action_icon(const Canvas& framebuffer, const Scene& scene, int action, int left, int top, int side, int light, bool named, const IconCut& cut) {
    if (scene.generic_skill_icons.frames_per_direction() == 0) return false;
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const auto& stone = scene.generic_skill_icons.frame(0, 0);
    const d2d::dc6::Sprite* art = nullptr;
    std::uint32_t cel = 0;
    d2d::d2s::Item cap;
    cap.code = "cap";
    const int panel = action == skillpad::kMenus ? 5 : skillpad::panel_index(action);
    if (action == skillpad::kInteract) art = &scene.cursor;
    else if (action == skillpad::kShowItems) art = scene.item_sprite(cap);
    else if (panel >= 0) {
        static constexpr std::array<int, 6> kButtons = { MiniPanel::kCharacter, MiniPanel::kInventory, MiniPanel::kSkills, MiniPanel::kAutomap, MiniPanel::kQuests, MiniPanel::kMenu };
        art = &scene.minipanel_btn;
        cel = 2 * std::uint32_t(kButtons[std::size_t(panel)]);
    } else if (action != skillpad::kEmpty && action != skillpad::kBare) return false;
    if (art && cel >= art->frames_per_direction()) return false;
    const auto* picture = art ? &art->frame(0, cel) : nullptr;
    const int width = int(stone.width), height = int(stone.height);
    if (width <= 0 || height <= 0 || (picture && (picture->width == 0 || picture->height == 0))) return false;
    const float room = named ? 30.f : cut.round && action == skillpad::kInteract ? 41.f : 36.f;   // the shape's, inside the stone's edge; a name takes the foot
    const float zoom = picture ? room / float(std::max(picture->width, picture->height)) : 1.f;
    // The picture's own pixel: a button's is its black figure, the others' whatever they cover.
    const auto dot = [&](int column, int row) -> Shape {
        const int edge = panel >= 0 ? 2 : 0;
        if (column < edge || row < edge || column >= int(picture->width) - edge || row >= int(picture->height) - edge) return {};
        const std::uint8_t index = picture->pixels[std::size_t(row) * picture->width + std::size_t(column)];
        const float bright = brightness(pal[index]);
        if (panel >= 0) return { bright < 48.f ? 1.f : 0.f, 1.f };
        return { index != 0 ? 1.f : 0.f, std::clamp(0.2f + bright / 170.f, 0.f, 1.f) };
    };
    const auto shape = [&](float x, float y) -> Shape {
        if (action == skillpad::kBare) return {};
        const float from_x = x - float(width) / 2.f, from_y = y - float(height) / 2.f + (named ? 2.f : 0.f);
        if (!picture) {                                 // Clear: the close buttons' barred circle
            const float round = named ? 11.f : 13.f;
            const float ring = std::abs(std::hypot(from_x, from_y) - round), bar = std::hypot(from_x, from_y) < round ? std::abs(from_x + from_y) * 0.7071f : 99.f;
            return { std::clamp(3.f - std::min(ring, bar), 0.f, 1.f), 1.f };
        }
        const float column = from_x / zoom + float(picture->width) / 2.f - 0.5f, row = from_y / zoom + float(picture->height) / 2.f - 0.5f;
        const int column_at = int(std::floor(column)), row_at = int(std::floor(row));
        const float part_x = column - float(column_at), part_y = row - float(row_at);
        Shape sum{ 0.f, 0.f };
        for (const auto& [over, under] : { std::pair{ 0, 0 }, std::pair{ 1, 0 }, std::pair{ 0, 1 }, std::pair{ 1, 1 } }) {
            const Shape at_dot = dot(column_at + over, row_at + under);
            const float weight = (over != 0 ? part_x : 1.f - part_x) * (under != 0 ? part_y : 1.f - part_y) * at_dot.cover;
            sum.cover += weight;
            sum.light += weight * at_dot.light;
        }
        if (sum.cover > 0.f) sum.light /= sum.cover;
        sum.cover = std::clamp((sum.cover - 0.35f) / 0.3f, 0.f, 1.f);   // the steps of a small picture rounded off
        return sum;
    };
    constexpr Light kInk{ 236.f, 230.f, 214.f };        // the skill icons' figures
    const int fine = std::max(1, width / std::max(side, 1));
    constexpr int kRaised = 5;
    const auto icon = [&] {
        Sketch sketch(0, 0, side, side);
        for (int row = 0; row < side; ++row) for (int col = std::max(cut.from, 0); col < std::min(cut.to, side); ++col) {
            if (cut.round && std::hypot(float(col) + .5f - float(side) * .5f, float(row) + .5f - float(side) * .5f) > float(side) * .5f) continue;
            Light sum{};
            for (int part_y = 0; part_y < fine; ++part_y)
                for (int part_x = 0; part_x < fine; ++part_x) {
                    const int x = std::min((col * fine + part_x) * width / (side * fine), width - 1), y = std::min((row * fine + part_y) * height / (side * fine), height - 1);
                    // A round button's stone goes to its rim: the square icon's raised edge is left out.
                    const Light ground = cut.round ? icon_stone(stone, pal, kRaised + x * (width - 2 * kRaised) / width, kRaised + y * (height - 2 * kRaised) / height) : icon_stone(stone, pal, x, y);
                    // Larger than the stone, a thumb's figure keeps its own round edge.
                    const bool grown = cut.thumb && side > width;
                    const float at_x = grown ? (float(col) + .5f) * float(width) / float(side) : float(x) + 0.5f, at_y = grown ? (float(row) + .5f) * float(height) / float(side) : float(y) + 0.5f;
                    const Shape figure = shape(at_x, at_y), shadow = shape(at_x - 2.f, at_y - 2.f);
                    for (std::size_t channel = 0; channel < 3; ++channel)
                        sum[channel] += std::lerp(ground[channel] * (1.f - 0.65f * shadow.cover), kInk[channel] * figure.light, figure.cover);
                }
            const auto shade = [&](std::size_t channel) { return std::uint8_t(sum[channel] / float(fine * fine) * float(light) / 4.f); };
            sketch.dot(col, row, { shade(0), shade(1), shade(2), 0xFF });
        }
        return sketch.stamp();
    };
    static StampBook icons(256);
    framebuffer.stamp(icons.of({ std::uint64_t(action), std::uint64_t(side), std::uint64_t(light) << 1 | std::uint64_t(named) | std::uint64_t(cut.round) << 8 | std::uint64_t(cut.thumb) << 9 | std::uint64_t(std::clamp(cut.from, 0, side)) << 16 | std::uint64_t(std::clamp(cut.to, 0, side)) << 32, stone.picture.number, picture ? picture->picture.number : 0, fingerprint(pal) }, icon), left, top, cut.share);
    return true;
}

WheelPlace wheel_place(int screen_width) {
    constexpr int kBand = 32;                           // half the stone: an icon and a rim
    // The feet are 8 above the screen's middle, the body some 35 over them.
    const int ring = ui_height() * 106 / 600;
    return { screen_width / 2, ui_height() / 2 - 43, ring, ring - kBand, ring + kBand };
}

bool draw_wheel_prompts(const Canvas& framebuffer, const Scene& scene, const WheelPlace& place, int foot, const std::array<std::string, 2>& rows) {
    const int size = std::min(g_pad_prompts.size, 1);   // the rows are no further apart
    const auto measure = [&](const std::string& words) { return prompt_width(scene, words, size); };
    const int pitch = prompt_height(size) + 4;
    const bool under = place.centre_y + place.outer + 10 + 2 * pitch < foot;
    const int top = under ? place.centre_y + place.outer + 10 : place.centre_y - place.outer - 2 * pitch - 8;
    const int width = std::max(measure(rows[0]), measure(rows[1])) + 20;
    darken_box(framebuffer, place.centre_x - width / 2, top - 3, width, 2 * pitch + 4, 1);
    for (int row = 0; row < 2; ++row)
        draw_prompt(framebuffer, scene, place.centre_x - measure(rows[std::size_t(row)]) / 2, top + row * pitch, rows[std::size_t(row)], kPromptGold, {}, size);
    return under;
}

void draw_fitted(const Canvas& framebuffer, const d2d::dc6::Frame& frame, const d2d::palette::Palette& pal, const std::array<int, 4>& box, int light) {
    const int wide = int(frame.width), high = int(frame.height);
    if (wide <= 0 || high <= 0) return;
    const float scale = std::max({ 1.f, float(wide) / float(box[2]), float(high) / float(box[3]) });
    const int width = std::max(1, int(float(wide) / scale)), height = std::max(1, int(float(high) / scale));
    const int left = box[0] + (box[2] - width) / 2, top = box[1] + (box[3] - height) / 2;
    static StampBook pictures(256);
    framebuffer.stamp(pictures.of({ frame.picture.number, std::uint64_t(width), std::uint64_t(height), std::uint64_t(light), fingerprint(pal) }, [&] {
        Sketch sketch(0, 0, width, height);
        for (int y = 0; y < height; ++y) for (int x = 0; x < width; ++x) {
            // Every pixel that falls in this one, the clear ones letting the ground through.
            const int from_x = x * wide / width, to_x = std::max(from_x + 1, (x + 1) * wide / width);
            const int from_y = y * high / height, to_y = std::max(from_y + 1, (y + 1) * high / height);
            std::array<int, 3> sum{};
            int solid = 0;
            for (int row = from_y; row < to_y; ++row)
                for (int column = from_x; column < to_x; ++column) {
                    const auto index = frame.pixels[std::size_t(row) * frame.width + std::size_t(column)];
                    if (index == 0) continue;
                    const auto& colour = pal[index];
                    sum[0] += colour.r; sum[1] += colour.g; sum[2] += colour.b;
                    ++solid;
                }
            if (solid == 0) continue;
            const auto shade = [&](std::size_t channel) { return std::uint8_t(sum[channel] * light / (4 * solid)); };
            sketch.cover(x, y, { shade(0), shade(1), shade(2), 0xFF }, float(solid) / float((to_x - from_x) * (to_y - from_y)));
        }
        return sketch.stamp();
    }), left, top, kCover);
}

void draw_wheel_ring(const Canvas& framebuffer, const Scene& scene, int centre_x, int centre_y, int inner, int outer, int wedges, int lit) {
    const auto& pal = scene.act_pal.entries().empty() ? scene.pal : scene.act_pal;
    const auto* stone = scene.store_tabs.frames_per_direction() > 0 ? &scene.store_tabs.frame(0, 0) : nullptr;
    constexpr int kEdge = 8;                            // the tab's own border
    const int wide = stone ? int(stone->width) - 2 * kEdge : 0, high = stone ? int(stone->height) - 2 * kEdge : 0;
    const auto fold = [](int value, int size) { const int step = ((value % (2 * size)) + 2 * size) % (2 * size); return step < size ? step : 2 * size - 1 - step; };
    static StampBook rings(64);
    framebuffer.stamp(rings.of({ std::uint64_t(inner), std::uint64_t(outer), std::uint64_t(wedges), std::uint64_t(lit + 1), stone ? stone->picture.number : 0, fingerprint(pal) }, [&] {
        const int reach = outer + 4;
        Sketch sketch(-reach, -reach, 2 * reach + 1, 2 * reach + 1);
        for (int y = -reach; y <= reach; ++y) for (int x = -reach; x <= reach; ++x) {
            const float from_x = float(x), from_y = float(y), away = std::hypot(from_x, from_y);
            const float rim = std::min(std::abs(away - float(inner)), std::abs(away - float(outer)));
            if ((away < float(inner) || away > float(outer)) && rim > 3.f) continue;
            std::array<int, 3> colour{ 0, 0, 0 };       // the dark line on both sides of the gold
            if (rim <= 1.2f) colour = { kPromptGold[0], kPromptGold[1], kPromptGold[2] };
            else if (rim > 3.f) {
                const float turn = (std::atan2(from_y, from_x) + skillpad::kHalfPi) / skillpad::kTau * float(std::max(wedges, 1));
                const float place = turn < 0 ? turn + float(std::max(wedges, 1)) : turn;
                const float line = std::abs(place - std::round(place)) / float(std::max(wedges, 1)) * skillpad::kTau * away;
                d2d::palette::Rgba ground{ 90, 86, 80, 255 };
                if (wide > 0 && high > 0) ground = pal[stone->pixels[std::size_t(kEdge + fold(y, high)) * stone->width + std::size_t(kEdge + fold(x, wide))]];
                const int light = wedges > 1 && line < 1.f ? 0 : int(place) == lit ? 5 : 2;
                colour = { std::min(255, int(ground.r) * light / 4), std::min(255, int(ground.g) * light / 4), std::min(255, int(ground.b) * light / 4) };
            }
            sketch.dot(x, y, { std::uint8_t(colour[0]), std::uint8_t(colour[1]), std::uint8_t(colour[2]), 0xFF });
        }
        return sketch.stamp();
    }), centre_x, centre_y);
}

void draw_frame(const Canvas& framebuffer, int left, int top, int width, int height, const std::array<std::uint8_t, 3>& tint) {
    const int right = left + width, bottom = top + height;
    framebuffer.outline(left - 1, top - 1, right + 1, bottom + 1, {});
    framebuffer.outline(left, top, right, bottom, { tint[0], tint[1], tint[2], 0xFF }, 2);
    framebuffer.outline(left + 2, top + 2, right - 2, bottom - 2, {});
}

void draw_menu_light(const Canvas& framebuffer, const std::array<int, 4>& box) {
    const auto [left, top, width, height] = box;
    framebuffer.box(left, top, left + width, top + height, { 6, 6, 5, 0xFF }, Share{ .parts = 4, .how = Share::How::times });
    draw_frame(framebuffer, left - 2, top - 2, width + 4, height + 4, kPromptFrame);
}

void darken_box(const Canvas& framebuffer, int left, int top, int width, int height, int kept) {
    framebuffer.darken(left, top, left + width, top + height, kept, 4);
}

}  // namespace d2d::client
