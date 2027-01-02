// SPDX-License-Identifier: GPL-3.0-or-later
// The menus outside a game as a finger has them: their old pictures in the middle, and larger buttons over and beside them.
#pragma once

#include "frontend/frontend.hpp"
#include "frontend/wide_select.hpp"
#include "input/touch/menus.hpp"
#include "ui.hpp"

#include <array>
#include <cstdint>
#include <map>
#include <string>
#include <utility>
#include <vector>

namespace d2d::client {

struct Scene;
class TouchPainter;

/** The buttons keep their own Button, and so what they do: these only move them, and put them back once a finger isn't what's used. */
class FingerMenus {
public:
    /** The screens it has; the title's and Other Multiplayer's buttons are larger where they are (title_ui). */
    [[nodiscard]] static bool has(Screen screen);

    /** Each frame, before the screen's own: `keyboard` is the top of the phone's own keyboard. */
    void begin(bool shown, int view_width, float keyboard);
    [[nodiscard]] bool on() const { return on_; }

    void place(CharSelectUI& select_ui);
    void place(CharCreateUI& create_ui);
    void place(TcpIpUI& tcpip);
    void place(CinematicsUI& cinematics);
    void place(CreditsUI& credits);

    /** The characters under a finger: a tap picks one, a slide scrolls them. True: one tapped twice, to play. */
    bool drive_roster(CharSelectUI& select_ui, int count, const Mouse& mouse, std::uint32_t now_ms);
    /** A new character's name and ticks. True: the tap was theirs, not a hero's. */
    bool drive_creation(CharCreateUI& create_ui, const Mouse& mouse);
    /** The address's: a tap on it brings the phone's keyboard back. */
    void drive_address(const Mouse& mouse);
    [[nodiscard]] bool on_ending(const Mouse& mouse) const;

    /** What's typed is being typed, so the phone's keyboard is up. */
    bool typing = false;
    /** Where it's typed, in the view. */
    [[nodiscard]] touch::Box field() const { return touch::typing_places(view_, keyboard_).field; }

    void draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CharSelectUI& select_ui, std::uint32_t elapsed_ms);
    void draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CharCreateUI& create_ui, std::uint32_t elapsed_ms);
    void draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const TcpIpUI& tcpip, std::uint32_t elapsed_ms, bool connecting = false);
    void draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CinematicsUI& cinematics);
    void draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const CreditsUI& credits, std::uint32_t elapsed_ms);
    void draw(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const EndgameUI& endgame);

private:
    void put(Button& button, const touch::Box& box);
    [[nodiscard]] bool under(const touch::Box& box, const Mouse& mouse) const { return box.contains(float(mouse.x) + view_.side(), float(mouse.y)); }
    /** `picture_`, an old 800 x 600 one, into the middle of a black frame. */
    void lay_picture(std::vector<std::uint8_t>& framebuffer) const;
    void draw_button(const TouchPainter& paint, const Button& button, const std::string& words, bool lit = false, bool dead = false) const;
    void make_select(const Scene& scene, const touch::RosterPlaces& places);
    /** A button of light stone with dark letters, as the old screen's. */
    void draw_old_button(std::vector<std::uint8_t>& framebuffer, const Scene& scene, const d2d::font::Font& font, const Button& button, const std::string& words, bool dead = false);
    void draw_field(const TouchPainter& paint, const Scene& scene, const std::string& label, const EditField& edit, std::uint32_t elapsed_ms) const;

    bool on_ = false;
    touch::MenuView view_;
    float keyboard_ = touch::kMenuHigh;
    std::map<Button*, std::array<int, 4>> old_places_;
    touch::ListSlide slide_;
    std::vector<std::uint8_t> picture_;

    /** The character screen's art in this view's size, made again when the view, the palette or the display's ramp changes. */
    struct SelectArt {
        std::array<std::uint64_t, 4> made_for{};
        Picture screen, chosen;
        std::map<std::pair<std::string, bool>, Picture> buttons;   // by their words and whether they're pressed
    };
    SelectArt select_art_;
};

}  // namespace d2d::client
