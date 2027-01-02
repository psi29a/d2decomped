// SPDX-License-Identifier: GPL-3.0-or-later
// The game menu and the mini-panel (docs/research/re/menu.md).
#include "panels/gamemenu.hpp"

#include "audio/audio.hpp"
#include "common.hpp"
#include "panels/mini_panel.hpp"
#include "panels/storage_close.hpp"
#include "render/canvas.hpp"
#include "render/draw_list.hpp"
#include "render/perspective.hpp"
#include "render/tile_blit.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "ui.hpp"

#include <dc6.hpp>
#include <extras.hpp>
#include <font.hpp>
#include <palette.hpp>
#include <sound_ids.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

namespace {

// A menu row (0x550 bytes in game.exe): type -1 title, 0 button, 1 choice,
// 2 slider; xp rows are LoD's only; count / def the choices or slider
// steps and the start; centred sliders (+0x128) draw OptBarC.
struct Row {
    int type;
    bool xp;
    std::string_view name;
    int count, def;
    bool centred;
    std::array<std::string_view, 4> choices;
    std::string_view text = {};   // d2d's own rows, which have no picture: drawn in a font
    int extra = -1;               // the extras::kExtras it switches
    int choice = -1;              // the extras::kChoices it steps through
};
struct Menu {
    int step, text_dy, pent_dy, slider_dy;   // the header's {step, text, cursor, slider} y offsets
    std::span<const Row> rows;
};
constexpr std::string_view kExtrasTitle = "D2D OPTIONS";
constexpr Row kMain[] = {                          // 0x713044
    { 0, false, "Options", 0, 0, false, {} },
    { 0, false, "Exit", 0, 0, false, {} },
    { 0, false, "ReturnToGame", 0, 0, false, {} },
};
constexpr Row kOptions[] = {                       // 0x714210
    { 0, false, "SoundOptions", 0, 0, false, {} },
    { 0, false, "VideoOptions", 0, 0, false, {} },
    { 0, false, "AutoMapOptions", 0, 0, false, {} },
    { 0, false, {}, 0, 0, false, {}, kExtrasTitle },   // d2d's, the only row game.exe lacks
    { 0, false, "CfgOptions", 0, 0, false, {} },
    { 0, false, "Previous", 0, 0, false, {} },
};
constexpr Row kSound[] = {                         // 0x714224, rows at 0x715cc8
    { -1, false, "SoundOptions", 0, 0, false, {} },
    { 2, false, "Sound", 21, 0, false, {} },
    { 2, false, "Music", 21, 0, false, {} },
    { 1, false, "3DSound", 2, 1, false, { "SmallOff", "SmallOn" } },
    { 1, false, "EAX", 2, 1, false, { "SmallOff", "SmallOn" } },
    { 2, false, "3DBias", 21, 0, true, {} },
    { 1, false, "NPCSpeech", 3, 2, false, { "AudioOnly", "TextOnly", "AudioText" } },
    { 0, false, "SPrevious", 0, 0, false, {} },
};
constexpr Row kVideo[] = {                         // LoD 0x71875c (classic 0x718748: no Resolution)
    { -1, false, "VideoOptions", 0, 0, false, {} },
    { 1, true, "Resolution", 2, 1, false, { "640x480", "800x600" } },   // FUN_0047d0a0: kept and applied at once
    { 1, false, "LightQuality", 3, 2, false, { "Low", "Medium", "High" } },
    { 1, false, "BlendShadow", 2, 1, false, { "SmallOff", "SmallOn" } },
    { 1, false, "Perspective", 2, 1, false, { "SmallOff", "SmallOn" } },
    { 2, false, "Gamma", 21, 10, true, {} },        // 155 on 55..255 (FUN_0047d230, FUN_0047cc90)
    { 2, false, "Contrast", 100, 99, true, {} },    // 100 on 0..100 (FUN_0047d2f0); both drive FUN_006be190
    { 0, false, "SPrevious", 0, 0, false, {} },
};
constexpr Row kAutomap[] = {                       // LoD 0x71d734 (classic 0x71d720: no AutoMapMode)
    { -1, false, "AutoMapOptions", 0, 0, false, {} },
    { 1, true, "AutoMapMode", 2, 0, false, { "Full", "Mini" } },
    { 1, false, "AutoMapFade", 4, 0, false, { "SmallNo", "Center", "Everything", "Auto" } },
    { 1, false, "AutoMapCenter", 2, 1, false, { "SmallNo", "SmallYes" } },
    { 1, false, "AutoMapParty", 2, 1, false, { "SmallNo", "SmallYes" } },
    { 1, false, "AutoMapPartyNames", 2, 1, false, { "SmallNo", "SmallYes" } },
    { 0, false, "SPrevious", 0, 0, false, {} },
};
// D2D Options: a row for each group's page.
constexpr int kExtrasMenu = 5, kExtrasPages = kExtrasMenu + 1;
constexpr Row kExtrasRows[] = {
    { -1, false, {}, 0, 0, false, {}, kExtrasTitle },
    { 0, false, {}, 0, 0, false, {}, d2d::extras::kGroupNames[0] },
    { 0, false, {}, 0, 0, false, {}, d2d::extras::kGroupNames[1] },
    { 0, false, {}, 0, 0, false, {}, d2d::extras::kGroupNames[2] },
    { 0, false, {}, 0, 0, false, {}, d2d::extras::kGroupNames[3] },
    { 0, false, {}, 0, 0, false, {}, d2d::extras::kGroupNames[4] },
    { 0, false, {}, 0, 0, false, {}, d2d::extras::kGroupNames[5] },
    { 0, false, "SPrevious", 0, 0, false, {} },
};
// How many options are in `group`.
constexpr std::size_t group_size(d2d::extras::Group group) {
    std::size_t count = 0;
    for (const auto& extra : d2d::extras::kExtras) count += extra.group == group ? 1 : 0;
    for (const auto& choice : d2d::extras::kChoices) count += choice.group == group ? 1 : 0;
    return count;
}
// A group's page: its name, its options and Previous.
template <d2d::extras::Group kGroup>
constexpr auto group_page() {   // built from extras::kExtras and kChoices
    std::array<Row, group_size(kGroup) + 2> page{};
    page.front() = { -1, false, {}, 0, 0, false, {}, d2d::extras::kGroupNames[std::size_t(kGroup)] };
    std::size_t filled = 1;
    for (std::size_t index = 0; index < d2d::extras::kCount; ++index) {
        const auto& extra = d2d::extras::kExtras[index];
        if (extra.group == kGroup) page[filled++] = { 1, false, {}, 2, 0, false, { "SmallOff", "SmallOn" }, extra.label, int(index) };
    }
    for (std::size_t index = 0; index < d2d::extras::kChoiceCount; ++index) {
        const auto& choice = d2d::extras::kChoices[index];
        if (choice.group == kGroup) page[filled++] = { 1, false, {}, 0, 0, false, {}, choice.label, -1, int(index) };
    }
    page.back() = { 0, false, "SPrevious", 0, 0, false, {} };
    return page;
}
constexpr auto kPlayPage = group_page<d2d::extras::Group::Play>();
constexpr auto kDisplayPage = group_page<d2d::extras::Group::Display>();
constexpr auto kEffectsPage = group_page<d2d::extras::Group::Effects>();
constexpr auto kControlsPage = group_page<d2d::extras::Group::Controls>();
constexpr auto kWindowPage = group_page<d2d::extras::Group::Window>();
constexpr auto kPicturePage = group_page<d2d::extras::Group::Picture>();
constexpr Menu kMenus[] = {
    { 50, 39, 51, 0, kMain }, { 50, 39, 51, 0, kOptions }, { 45, 34, 49, 36, kSound },
    { 45, 34, 49, 36, kVideo }, { 45, 34, 49, 36, kAutomap }, { 45, 34, 49, 36, kExtrasRows },
    { 45, 34, 49, 36, kPlayPage }, { 45, 34, 49, 36, kDisplayPage }, { 45, 34, 49, 36, kEffectsPage },
    { 45, 34, 49, 36, kControlsPage }, { 45, 34, 49, 36, kWindowPage }, { 45, 34, 49, 36, kPicturePage },
};

const d2d::palette::Palette& palette(const Scene& scene) { return scene.act_pal.entries().empty() ? scene.pal : scene.act_pal; }

// A frame by its bottom (FUN_004f6480); draw mode 1 (half) blends it
// half over what's there, 5 draws it as is.
void cel(const Canvas& framebuffer, const Scene& scene, const d2d::dc6::Sprite& sprite, int frame, int x, int bottom, bool half) {
    if (frame < 0 || frame >= int(sprite.frames_per_direction())) return;
    const auto& image = sprite.frame(0, std::uint32_t(frame));
    framebuffer.picture(image, palette(scene), x, bottom - int(image.height), half ? kHalf : kOver);
}

// A whole cel, its frames side by side 256 apart (FUN_00502680); align 1
// centres on x, 2 ends at it.
void cels(const Canvas& framebuffer, const Scene& scene, const d2d::dc6::Sprite& sprite, int x, int bottom, int align, bool half) {
    const int frames = int(sprite.frames_per_direction());
    unsigned total = 0;
    for (int i = 0; i < frames; ++i) total += sprite.frame(0, std::uint32_t(i)).width;
    if (align == 1) x += -1 - int(total >> 1);
    else if (align == 2) x -= int(total);
    for (int i = 0; i < frames; ++i) cel(framebuffer, scene, sprite, i, x + 0x100 * i, bottom, half);
}

const d2d::dc6::Sprite* text_image(const Scene& scene, std::string_view name) {
    const auto found = scene.menu_text.find(std::string(name));
    return found != scene.menu_text.end() ? &found->second : nullptr;
}

// d2d's own row in a font, its foot where a picture's is; `align` as cels' (1 centres on x, 2 ends at it), `half` dark.
void words(const Canvas& framebuffer, const Scene& scene, const d2d::font::Font& font, std::string_view text, int x, int bottom, int align, bool half = false) {
    if (align == 1) x -= font.measure(text) / 2;
    else if (align == 2) x -= font.measure(text);
    const auto width = std::uint32_t(ui_width()), height = std::uint32_t(ui_height());
    if (half) font.draw_tinted(framebuffer, width, height, palette(scene), x, glyph_top(font, bottom), text, 110, 110, 110);
    else font.draw(framebuffer, width, height, palette(scene), x, glyph_top(font, bottom), text);
}

// What a player reads for a choice's value: its label, or the value itself for one d2d.cfg has that isn't listed.
std::string_view choice_text(const d2d::extras::Choice& choice, std::string_view saved) {
    const std::size_t listed = d2d::extras::value_index(choice, saved);
    return listed < choice.values.size() ? choice.values[listed].label : saved;
}

// A black rect (FUN_0046efd0 -> FUN_004f6300) at draw mode 0 / 1 / 2:
// 25 / 50 / 75% dark.
// unverified: modes 0 and 2 as 25 / 75% (mode 1, half, is npc-talk.md's).
void darken(const Canvas& framebuffer, int x, int y, int width, int height, int mode) {
    framebuffer.darken(x, y, x + width, y + height, 3 - mode, 4);   // quarters of the colour kept
}

// The knob's x past the bar's left end (FUN_0047e260: double -265 / (count-1) * value, truncated).
int knob(int count, int val) { return int(265.0 / double(count - 1) * double(val)); }

}  // namespace

// Every picture the rows name; d2d's own rows have none.
std::vector<std::string_view> game_menu_images() {
    std::vector<std::string_view> out;
    for (const auto& menu : kMenus)
        for (const auto& row : menu.rows) {
            if (!row.name.empty()) out.push_back(row.name);
            for (const auto choice : row.choices) if (!choice.empty()) out.push_back(choice);
        }
    return out;
}

GameMenu::GameMenu() {
    for (std::size_t menu_index = 0; menu_index < std::size(kMenus); ++menu_index)
        for (std::size_t row_index = 0; row_index < kMenus[menu_index].rows.size(); ++row_index) value[menu_index][row_index] = kMenus[menu_index].rows[row_index].def;
}

void GameMenu::show(int which) {
    menu = which;
    sel = int(rows().size()) - 1;
    held = drag = false;
}

std::vector<int> GameMenu::rows() const {
    std::vector<int> out;
    for (std::size_t row_index = 0; row_index < kMenus[menu].rows.size(); ++row_index)
        if (expansion || !kMenus[menu].rows[row_index].xp) out.push_back(int(row_index));
    return out;
}

int GameMenu::top() const {
    const int count = int(rows().size());
    return (ui_height() - 80) / 2 - kMenus[menu].step * count / 2;
}

int GameMenu::step() const { return kMenus[menu].step; }

// A row the player can use now.
bool GameMenu::enabled(int row) const {
    if (const int choice = kMenus[menu].rows[std::size_t(row)].choice; choice >= 0)
        return std::popcount(choice_offered[std::size_t(choice)]) > 1;
    const auto name = kMenus[menu].rows[std::size_t(row)].name;
    // EAX: no EAX provider (FUN_004e0000(2) refuses: 0x881770 is 0); 3D Bias only with a 3D mixer
    // on (0x47ce50: FUN_004df980); Perspective: 4f5170, a renderer that has it.
    if (name == "3DBias") return three_d;
    if (name == "Perspective") return g_perspective_offered;
    return name != "EAX";
}

GameMenu::Line GameMenu::line(int index) const {
    constexpr int kHigh = 75, kTitle = 60, kTip = 48;
    const auto shown = rows();
    const int count = int(shown.size());
    const auto row_of = [&](int which) -> const Row& { return kMenus[menu].rows[std::size_t(shown[std::size_t(which)])]; };
    const int title = row_of(0).type == -1 ? kTitle : 0, tip = std::ranges::any_of(shown, [&](int row) { return kMenus[menu].rows[std::size_t(row)].extra >= 0; }) ? kTip : 0;
    const int lines = count - (title > 0 ? 1 : 0), high = std::min(kHigh, (ui_height() - title - tip) / lines);
    const int first = title > 0 ? title : (ui_height() - high * lines) / 2;
    if (title > 0 && index == 0) return { 0, title };
    const int line = index - (title > 0 ? 1 : 0);
    return { first + line * high, high };
}

int GameMenu::row_top(int index) const {
    if (!by_touch) return top() + step() * index;
    const auto [line_top, high] = line(index);
    return line_top + (index == 0 && line_top == 0 ? high - step() : (high - step()) / 2);
}

int GameMenu::hit(int mouse_y) const {
    const auto shown = rows();
    if (by_touch) {
        for (int at = 0; at < int(shown.size()); ++at)
            if (const auto [line_top, high] = line(at); mouse_y >= line_top && mouse_y < line_top + high) {
                const int row = shown[std::size_t(at)];
                return kMenus[menu].rows[std::size_t(row)].type == -1 || !enabled(row) ? -1 : at;
            }
        return -1;
    }
    const int count = int(shown.size()), step = kMenus[menu].step;
    const int mid = (ui_height() - 80) / 2, half = step * count / 2;
    if (mouse_y <= mid - half || mouse_y >= mid + half) return -1;
    int found = -1;
    for (int k = 0; k < count; ++k)
        if (mouse_y >= top() + step * k + count) found = k;     // sic: + count, not + step
    if (found < 0) return -1;
    const auto& row = kMenus[menu].rows[std::size_t(shown[std::size_t(found)])];
    if (row.type == -1 || !enabled(shown[std::size_t(found)])) return -1;
    return found;
}

// A row's new value goes where it counts: the sound, the picture, or extra_on for one of d2d's options.
void GameMenu::changed(Audio& audio, int row) {
    if (const int extra = kMenus[menu].rows[std::size_t(row)].extra; extra >= 0) {
        extra_on[std::size_t(extra)] = value[std::size_t(menu)][std::size_t(row)] != 0;
        extra_changed[std::size_t(extra)] = true;
        if (d2d::extras::kExtras[std::size_t(extra)].name != d2d::extras::kLook) return;
        for (std::size_t part = 0; part < d2d::extras::kCount; ++part)   // its parts go with it
            if (d2d::extras::in_look(d2d::extras::kExtras[part].name)) {
                extra_on[part] = extra_on[std::size_t(extra)];
                extra_changed[part] = true;
            }
        return;
    }
    const auto name = kMenus[menu].rows[std::size_t(row)].name;
    // 47cda0 / 47cdf0: "Master Volume" / "Music Volume" = value * 100 / 20
    if (name == "Sound") audio.master_volume = value[std::size_t(menu)][std::size_t(row)] * 100 / 20;
    else if (name == "Music") audio.music_volume = value[std::size_t(menu)][std::size_t(row)] * 100 / 20;
    // 0x4e00d0: the mixer 1 from 0, else 0 (FUN_004e0000 reopens the slots of the new kind).
    else if (name == "3DSound") {
        audio.sound_mixer = audio.sound_mixer == 0 ? 1 : 0;
        audio.slots_again();
        three_d = audio.three_d();
        value[std::size_t(menu)][std::size_t(row)] = three_d ? 1 : 0;
    }
    // 0x47ce70: FUN_0047cd00(position, 0, 100) -> "Positional Bias" (FUN_00514d30).
    else if (name == "3DBias")
        audio.positional_bias = d2d::palette::slider_value(kMenus[menu].rows[std::size_t(row)].count, 0, 100, value[std::size_t(menu)][std::size_t(row)]);
    else if (name == "NPCSpeech") g_npc_speech = value[std::size_t(menu)][std::size_t(row)];      // FUN_0047cef0
    // FUN_0047d0a0: the registry's Resolution, then the screen at once (FUN_0044ba20, index 0 or 2).
    else if (name == "Resolution") {
        g_resolution_setting = value[std::size_t(menu)][std::size_t(row)];
        g_resolution_picked = resolution_changed = true;
        return;
    }
    else if (name == "Perspective") {                         // 0x47d130: kept and drawn from the next frame
        g_perspective = value[std::size_t(menu)][std::size_t(row)] != 0;
        perspective_changed = perspective_picked = true;
        return;
    }
    else if (name == "BlendShadow") {                         // FUN_0047d040: kept, then the drivers' record
        g_blended_shadows = value[std::size_t(menu)][std::size_t(row)] != 0;
        shadows_changed = true;
        return;
    }
    else if (name == "Gamma" || name == "Contrast") {
        const int steps = kMenus[menu].rows[std::size_t(row)].count;
        const int position = value[std::size_t(menu)][std::size_t(row)];
        // 0x4f5230: the gamma set.
        if (name == "Gamma")                     // FUN_0047d230 -> FUN_004776c0 (0x47d29c): the renderer's gamma
            d2d::palette::Palette::set_ramp(d2d::palette::slider_value(steps, d2d::palette::kGammaMin, d2d::palette::kGammaMax, position), d2d::palette::Palette::contrast());
        else
            // 0x47d2b0
            // 0x4f52b0: Contrast set.
            d2d::palette::Palette::set_ramp(d2d::palette::Palette::gamma(), d2d::palette::slider_value(steps, d2d::palette::kContrastMin, d2d::palette::kContrastMax, position));
        if (name == "Gamma") gamma_changed = true;
        else contrast_changed = contrast_picked = true;
        return;
    }
    else return;
    audio.apply_volume();
    volume_changed = true;
}

// One of d2d's options with a value each, `steps` a value on (1) or back (-1).
bool GameMenu::choose(int row, int steps) {
    const auto choice = std::size_t(kMenus[menu].rows[std::size_t(row)].choice);
    const auto picked = d2d::extras::step(d2d::extras::kChoices[choice], choice_now[choice], steps, choice_offered[choice]);
    if (picked == choice_now[choice]) return false;
    choice_now[choice] = picked;
    choice_changed[choice] = true;
    return true;
}

// Enter or a click on the row (FUN_0047d5c0): the next choice, another menu, or what the caller does.
GameMenu::Action GameMenu::activate(const Scene& scene, Audio& audio) {
    const int row_index = rows()[std::size_t(sel)];
    const auto& row = kMenus[menu].rows[std::size_t(row_index)];
    if (!enabled(row_index)) return kNone;
    if (row.type == 1) {
        if (row.choice >= 0) choose(row_index, 1);
        else {
            auto& val = value[std::size_t(menu)][std::size_t(row_index)];
            if (++val > row.count - 1) val = 0;
            changed(audio, row_index);
        }
        audio.play_sfx(scene, d2d::rules::sound_ids::kCursorPass, 1.f, 0);
        return kNone;
    }
    if (row.type != 0) return kNone;
    Action action = kNone;
    if (row.name == "Options") show(1);                       // 0x47f2a0
    else if (row.name == "Exit") action = kExit;              // 0x47f2d0
    else if (row.name == "ReturnToGame") action = kClose;     // 0x47f300
    else if (row.name == "SoundOptions") {                    // 0x47f310; the sliders' init 47cdc0 / 47ce10
        value[2][1] = (audio.master_volume + 1) * 20 / 100;
        value[2][2] = (audio.music_volume + 1) * 20 / 100;   // 0x47cdc0, 0x47ce10
        three_d = audio.three_d();
        value[2][3] = three_d ? 1 : 0;
        value[2][4] = audio.sound_mixer == 2 ? 1 : 0;
        value[2][5] = d2d::palette::slider_position(kMenus[2].rows[5].count, 0, 100, audio.positional_bias);   // 0x47ce90: FUN_0047cc90(bias, 100, 0)
        value[2][6] = g_npc_speech;
        show(2);
    }
    else if (row.name == "VideoOptions") {                // the sliders' init, as the sound rows do
        constexpr std::size_t video = 3;
        for (std::size_t video_row = 0; video_row < kMenus[video].rows.size(); ++video_row) {
            const auto video_name = kMenus[video].rows[video_row].name;
            const int steps = kMenus[video].rows[video_row].count;
            if (video_name == "Resolution")
                value[video][video_row] = g_resolution_setting != 0 ? 1 : 0;
            else if (video_name == "Perspective")               // 0x47d180: on only where it's offered
                value[video][video_row] = perspective_on() ? 1 : 0;
            else if (video_name == "BlendShadow")
                value[video][video_row] = g_blended_shadows ? 1 : 0;
            else if (video_name == "Gamma")
                value[video][video_row] = d2d::palette::slider_position(steps, d2d::palette::kGammaMin, d2d::palette::kGammaMax, d2d::palette::Palette::gamma());
            else if (video_name == "Contrast")
                value[video][video_row] = d2d::palette::slider_position(steps, d2d::palette::kContrastMin, d2d::palette::kContrastMax, d2d::palette::Palette::contrast());
        }
        show(3);
    }
    else if (row.name == "AutoMapOptions") show(4);
    else if (row.name == "CfgOptions") action = kControls;    // 0x47f400: UI 0xb
    else if (row.name == "Previous") show(0);                 // 0x47f430
    else if (row.name == "SPrevious") show(menu >= kExtrasPages ? kExtrasMenu : 1);   // 0x47f460
    else if (menu == kExtrasMenu) {                           // a group's page, its rows as the options are
        const int page = kExtrasPages + row_index - 1;
        const auto page_rows = kMenus[page].rows;
        for (std::size_t option = 0; option < page_rows.size(); ++option)
            if (const int extra = page_rows[option].extra; extra >= 0) value[std::size_t(page)][option] = extra_on[std::size_t(extra)] ? 1 : 0;
        show(page);
    }
    else if (row.text == kExtrasTitle) show(kExtrasMenu);
    audio.play_sfx(scene, d2d::rules::sound_ids::kCursorSelect, 1.f, 0);
    return action;
}

void GameMenu::slide(const Scene& scene, Audio& audio, int mouse_x, int mouse_y) {
    if (!drag && hit(mouse_y) != sel) return;
    const int row_index = rows()[std::size_t(sel)];
    const auto& row = kMenus[menu].rows[std::size_t(row_index)];
    auto& val = value[std::size_t(menu)][std::size_t(row_index)];
    const int old = val;
    if (enabled(row_index) && row.type == 2) {
        const bool labelled = text_image(scene, row.name) != nullptr;
        const int strip = ui_width() / 2 + (labelled ? -0x3b + spread() : -0x90), base = ui_width() / 2 + (labelled ? -0x3c + spread() : -0x91) + 12;
        const bool on_bar = mouse_x > strip && mouse_x < strip + 0x121;
        if (by_touch && !drag) {
            beside_bar = !on_bar;
            slide_x = mouse_x;
            slide_from = val;
        }
        if (by_touch && beside_bar) {
            val = std::clamp(slide_from + int(std::lround(double(mouse_x - slide_x) * double(row.count - 1) / 265.0)), 0, row.count - 1);
            drag = true;
        } else if (drag || on_bar) {
            if (mouse_x < base) val = 0;
            else if (mouse_x > base + 0x109) val = row.count - 1;
            else val = int(double(mouse_x - base) / double(float(265.0 / double(row.count - 1) * 0.5)) + 1.0) / 2;
            drag = true;
        }
    }
    if (val != old) { changed(audio, row_index); audio.play_sfx(scene, d2d::rules::sound_ids::kCursorPass, 1.f, 0); }
}

GameMenu::Action GameMenu::input(const Scene& scene, Audio& audio, const Mouse& mouse, const std::vector<SDL_Keycode>& keys, std::uint32_t now_ms) {
    Action action = kNone;
    for (const auto key : keys) {
        const auto shown = rows();                         // each key's: the one before may have opened another menu
        const int count = int(shown.size());
        if (key == SDLK_DOWN || key == SDLK_UP) {          // 0x47d8a0 / 0x47d920: past titles and greyed rows
            const int dir = key == SDLK_DOWN ? 1 : count - 1;
            int next = sel;
            do next = (next + dir) % count;
            while (next != sel && (kMenus[menu].rows[std::size_t(shown[std::size_t(next)])].type == -1 || !enabled(shown[std::size_t(next)])));
            sel = next;
            audio.play_sfx(scene, d2d::rules::sound_ids::kCursorPass, 1.f, 0);
        } else if (key == SDLK_LEFT || key == SDLK_RIGHT) {   // 0x47d9a0 / 0x47da90
            const int row_index = shown[std::size_t(sel)];
            const auto& row = kMenus[menu].rows[std::size_t(row_index)];
            auto& val = value[std::size_t(menu)][std::size_t(row_index)];
            const int old = val;
            if (!enabled(row_index)) continue;
            if (row.choice >= 0) {
                if (choose(row_index, key == SDLK_LEFT ? -1 : 1)) audio.play_sfx(scene, d2d::rules::sound_ids::kCursorPass, 1.f, 0);
                continue;
            }
            if (row.type == 1) val = key == SDLK_LEFT ? (val == 0 ? row.count - 1 : val - 1) : (val + 1 > row.count - 1 ? 0 : val + 1);
            else if (row.type == 2) val = std::clamp(val + (key == SDLK_LEFT ? -1 : 1), 0, row.count - 1);
            if (val != old) { changed(audio, row_index); audio.play_sfx(scene, d2d::rules::sound_ids::kCursorPass, 1.f, 0); }
        } else if (key == SDLK_RETURN || key == SDLK_KP_ENTER) {   // 0x47db80
            if (const auto done = activate(scene, audio); done != kNone) return done;
        }
    }
    if (mouse.press_this_frame) {                          // 0x47d7f0
        if (const int over = hit(mouse.y); over != -1) sel = over;
        slide(scene, audio, mouse.x, mouse.y);
        held = true;
    }
    if (mouse.release_this_frame) {                        // 0x47d840
        if (held && hit(mouse.y) == sel) action = activate(scene, audio);
        held = drag = false;
    }
    if (mouse.x != last_x || mouse.y != last_y) {          // FUN_0047e3d0: a move drags or hovers
        last_x = mouse.x; last_y = mouse.y;
        if (held) slide(scene, audio, mouse.x, mouse.y);
        else if (const int over = hit(mouse.y); over != -1) sel = over;
    }
    // FUN_00454850: one step a frame once more than 50 ms have passed, the clock restarting then (no catch-up).
    if (now_ms - pent_ms > 50) { pent_ms = now_ms; pent = (pent + 1) & 7; }
    return action;
}

// The menu's rows, d2d's in fonts, and the pentagrams (FUN_0047e3d0).
void GameMenu::draw(const Canvas& framebuffer, const Scene& scene) const {
    // FUN_00453aa0 supplies game.exe's pentagram sprite to FUN_0047e3d0; d2d owns it as scene.pentspin.
    const auto& def = kMenus[menu];
    const auto shown = rows();
    const int out = spread();
    for (std::size_t k = 0; k < shown.size(); ++k) {
        const int row_index = shown[k];
        const auto& row = def.rows[std::size_t(row_index)];
        const int y = row_top(int(k)), text_y = y + def.text_dy;
        const bool half = !enabled(row_index);              // draw mode 1, else 5
        const auto* label = text_image(scene, row.name);
        if (by_touch && row.type > 0) {                     // a line under it, for the eye
            const auto [line_top, high] = line(int(k));
            constexpr int kMargin = 4;
            framebuffer.box(kMargin, line_top + high - 1, ui_width() - kMargin, line_top + high, { 142, 106, 44, 0xFF }, kHalf);
        }
        if (row.type <= 0) {
            if (label) cels(framebuffer, scene, *label, ui_width() / 2, text_y, 1, half);
            else if (!row.text.empty()) words(framebuffer, scene, scene.font42, row.text, ui_width() / 2, text_y, 1);
        } else if (row.type == 1) {
            if (label) cels(framebuffer, scene, *label, ui_width() / 2 - 230 - out, text_y, 0, half);
            else if (!row.text.empty()) words(framebuffer, scene, scene.font30, row.text, ui_width() / 2 - 230 - out, text_y, 0, half);
            if (row.choice >= 0) {
                const auto choice = std::size_t(row.choice);
                words(framebuffer, scene, scene.font30, choice_text(d2d::extras::kChoices[choice], choice_now[choice]), ui_width() / 2 + 230 + out, text_y, 2, half);
            } else if (const auto* choice = text_image(scene, row.choices[std::size_t(value[std::size_t(menu)][std::size_t(row_index)])]))
                cels(framebuffer, scene, *choice, ui_width() / 2 + 230 + out, text_y, 2, half);
        } else {
            if (label) cels(framebuffer, scene, *label, ui_width() / 2 - 230 - out, text_y, 0, half);
            // FUN_0047e260: the strip darkened either side of the knob, the
            // bar, the skull.
            const int val = value[std::size_t(menu)][std::size_t(row_index)];
            const int slider_y = y + def.slider_dy;
            const int bar_x = ui_width() / 2 + (label ? -0x3c + out : -0x91);
            const int knob_x = bar_x + knob(row.count, val);
            const int strip_x = ui_width() / 2 + (label ? -0x3b + out : -0x90), filled = knob_x - bar_x + 12;
            darken(framebuffer, strip_x, slider_y - 30, filled, 30, row.centred ? 1 : 2);
            darken(framebuffer, strip_x + filled, slider_y - 30, 0x121 - filled, 30, row.centred ? 1 : 0);
            cels(framebuffer, scene, row.centred ? scene.opt_bar_c : scene.opt_bar, label ? ui_width() / 2 + 0xe6 + out : ui_width() / 2, slider_y, label ? 2 : 1, half);
            cel(framebuffer, scene, scene.opt_skull, 0, knob_x, slider_y - (row.centred ? 0 : 1) - 1, half);
        }
    }
    // What the option under the pentagrams does, below the page.
    const auto& picked = def.rows[std::size_t(shown[std::size_t(sel)])];
    if (picked.extra >= 0 || picked.choice >= 0) {
        const bool is_choice = picked.choice >= 0;
        const auto index = std::size_t(is_choice ? picked.choice : picked.extra);
        const auto when = is_choice ? d2d::extras::kChoices[index].when : d2d::extras::kExtras[index].when;
        std::string tip(is_choice ? d2d::extras::kChoices[index].tip : d2d::extras::kExtras[index].tip);
        if (when == d2d::extras::When::NextGame) tip += " A change counts from the next game.";
        if (when == d2d::extras::When::NextStart) tip += " A change counts the next time D2D starts.";
        if (is_choice ? choice_unsaved[index] : extra_unsaved[index])
            tip += when == d2d::extras::When::NextStart ? " Couldn't save this: it won't be kept." : " Couldn't save this: it counts until you quit.";
        const auto width_of = [&](char16_t unit) {
            const auto* glyph = scene.font.find(unit);
            return glyph ? int(glyph->width) : 0;
        };
        constexpr int kLine = 16;
        const auto last = line(int(shown.size()) - 1);
        int line_foot = by_touch ? last.top + last.high + kLine : row_top(int(shown.size())) + kLine + 8;
        for (const auto& line : d2d::font::wrap_edit_box(tip, 560, width_of)) {
            words(framebuffer, scene, scene.font, line, ui_width() / 2, line_foot, 1);
            line_foot += kLine;
        }
    }
    // The pentagrams either side of the selection, spinning opposite ways.
    // The frames differ in size; each sits at its DC6 offset (x 21 for the
    // 9-wide edge-on one), so the spin stays about the middle. widest is
    // LAB_0047de80's 0x7bc95c.
    int widest = 0;
    for (std::uint32_t i = 0; i < scene.pentspin.frames_per_direction(); ++i) widest = std::max(widest, int(scene.pentspin.frame(0, i).width));
    // By touch a setting's words reach the edges: they stay by Previous there.
    const int marked = by_touch && def.rows[std::size_t(shown[std::size_t(sel)])].type > 0 ? int(shown.size()) - 1 : sel;
    const int pent_y = row_top(marked) + def.pent_dy;
    const auto spin = [&](int frame, int x) {
        if (frame < 0 || frame >= int(scene.pentspin.frames_per_direction())) return;
        const auto& image = scene.pentspin.frame(0, std::uint32_t(frame));
        cel(framebuffer, scene, scene.pentspin, frame, x + image.offset_x, pent_y + image.offset_y, false);
    };
    spin(pent ? 8 - pent : 0, ui_width() / 2 - widest - 0xf9);
    spin(pent, ui_width() / 2 + 0xf9);
}

namespace {

bool on_menu_button(int mouse_x, int mouse_y) {           // FUN_00497780
    return mouse_x >= ui_width() / 2 - 8 && mouse_x <= ui_width() / 2 + 5 && mouse_y >= ui_height() - 0x27 && mouse_y <= ui_height() - 0xd;
}

}  // namespace

bool MiniPanel::input(const Scene& scene, Audio& audio, const Mouse& mouse, bool left, bool right, int& action, bool npc_dialog_up) {
    action = -1;
    bool took = false;
    // The HUD button: a press holds it with a click (0x499621), let go over
    // it and the mini-panel opens or closes (0x499a82): FUN_00455f20 with
    // UI 0x15 and EDX 1 (shut) when it's up, else 2 (0x499aaa..0x499ab9), and
    // FUN_00453910 refuses only a mode-2 open, with an NPC's UI 8 up too.
    if (mouse.press_this_frame && on_menu_button(mouse.x, mouse.y)) {
        button_down = true;
        audio.play_sfx(scene, d2d::rules::sound_ids::kCursorButtonClick, 1.f, 0);
        took = true;
    }
    if (mouse.release_this_frame && button_down) {
        if (on_menu_button(mouse.x, mouse.y) && (open || !npc_dialog_refuses(kUiMiniPanel, npc_dialog_up))) open = !open;
        button_down = false;
        took = true;
    }
    if (!open || (left && right)) { down.fill(false); return took; }   // both sides open: hidden (0x7bc970)
    const int centre = ui_width() / 2 + (right ? -0x76 : 0) + (left ? 0x77 : 0);
    const bool in_box = mouse.x > centre - 0x54 && mouse.x < centre + 0x59 && mouse.y > ui_height() - 0x45 && mouse.y < ui_height() - 0x2f;
    const auto actions = mini_panel::buttons(party);
    const int buttons_x = mini_panel::first_button_x(ui_width(), left, right, party);
    if (mouse.press_this_frame && in_box) {                // FUN_0047ef30
        for (std::size_t i = 0; i < actions.size(); ++i) {
            const int button_x = buttons_x + 0x15 * int(i);
            if (mouse.x > button_x && mouse.x < button_x + 0x14) { down[i] = true; audio.play_sfx(scene, d2d::rules::sound_ids::kCursorButtonClick, 1.f, 0); }
        }
        took = true;
    }
    if (mouse.release_this_frame && std::ranges::any_of(down, [](bool held) { return held; })) {   // FUN_0047ed90
        for (std::size_t i = 0; i < actions.size(); ++i) {
            const int button_x = buttons_x + 0x15 * int(i);
            if (in_box && mouse.x > button_x && mouse.x < button_x + 0x14) action = actions[i];
        }
        down.fill(false);
        took = true;
    }
    return took;
}

int MiniPanel::hovered(bool left, bool right, int mouse_x, int mouse_y, int& button_x) const {
    if (!open || (left && right)) return -1;
    const int centre = ui_width() / 2 + (right ? -0x76 : 0) + (left ? 0x77 : 0);
    if (!(mouse_x > centre - 0x54 && mouse_x < centre + 0x59 && mouse_y > ui_height() - 0x45 && mouse_y < ui_height() - 0x2f)) return -1;
    const auto actions = mini_panel::buttons(party);
    for (std::size_t i = 0; i < actions.size(); ++i)
        if (const int x = mini_panel::first_button_x(ui_width(), left, right, party) + 0x15 * int(i); mouse_x > x && mouse_x < x + 0x14) { button_x = x; return actions[i]; }
    return -1;
}

void MiniPanel::draw(const Canvas& framebuffer, const Scene& scene, bool left, bool right, int mouse_x, int mouse_y, bool show_strip) const {
    const bool contents = open && show_strip && !(left && right);   // FUN_0047f710. The pad hides the strip; open is kept.
    if (contents) {
        cel(framebuffer, scene, party ? scene.minipanel_wide : scene.minipanel, 0, mini_panel::bar_x(ui_width(), left, right, party), mini_panel::bar_y(ui_height()), false);
        const auto actions = mini_panel::buttons(party);
        const int buttons_x = mini_panel::first_button_x(ui_width(), left, right, party);
        for (std::size_t i = 0; i < actions.size(); ++i)
            // 0x47e9a0
            cel(framebuffer, scene, scene.minipanel_btn, 2 * actions[i] + (down[i] ? 1 : 0), buttons_x + 0x15 * int(i), mini_panel::button_y(ui_height()), false);
    }
    // FUN_004977c0: frames 0 / 1 closed, 2 / 3 open, the odd one held down.
    const int frame = (contents ? 2 : 0) + (button_down && on_menu_button(mouse_x, mouse_y) ? 1 : 0);
    cel(framebuffer, scene, scene.menu_button, frame, ui_width() / 2 - 8, ui_height() - 16, false);
}

}  // namespace d2d::client
