// SPDX-License-Identifier: GPL-3.0-or-later
// Touch adapter in logical viewport coordinates. No SDL, game rules or saves.
#pragma once

#include "input/touch/feedback.hpp"
#include "input/touch/flick.hpp"
#include "input/touch/layout.hpp"   // IWYU pragma: export

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <utility>
#include <vector>

namespace d2d::client::touch {

enum class Phase { Down, Move, Up, Cancel };

inline bool g_touch_classic_hud = false;

/** Last physical device that drove this seat. Touch HUD shows only for Touch. */
enum class LastDevice { Gamepad, MouseKeyboard, Touch };

[[nodiscard]] inline bool touch_interface_visible(bool enabled, LastDevice last) {
    return enabled && last == LastDevice::Touch;
}

[[nodiscard]] inline bool touch_hud_visible(bool enabled, LastDevice last, bool classic_hud = false) {
    return touch_interface_visible(enabled, last) && !classic_hud;
}

[[nodiscard]] inline bool touch_owns_locomotion(LastDevice last, int fingers, bool item_drag) {
    return last == LastDevice::Touch && (fingers > 0 || item_drag);
}
/** Unused vendor-split leftover; trade/repair and inventory use classic panel X. */
inline constexpr int kTouchInvPanelX = 12, kTouchInvPanelY = 48;
inline constexpr int kNpcLinePad = 14;

/** Finger movement that turns an item tap into a drag-and-drop pickup. */
inline constexpr float kItemDragSlop = 14.f;
inline constexpr std::uint32_t kMoveDoubleTapMs = 320;
inline constexpr float kMoveTapSlop = 18.f;
/** How far over, of 1, the stick takes the hero from a held attack, and gives them back. */
inline constexpr float kPushed = .5f, kPushOver = .35f;
/** How far the thumb goes, in logical units: to set off, back to stop, to the stick's end, and to the end of what tells a walk from a run. */
inline constexpr float kStickStart = 12.f, kStickStop = 6.f, kStickFull = 55.f, kStickRuns = 47.f;

/** Two taps of the same control: close in time and in place, not a drag. */
[[nodiscard]] inline bool deliberate_double_tap(float first_x, float first_y, float second_x, float second_y,
                                                std::uint32_t first_ms, std::uint32_t second_ms,
                                                float slop = kMoveTapSlop, std::uint32_t window = kMoveDoubleTapMs) {
    if (second_ms < first_ms || second_ms - first_ms > window) return false;
    return std::hypot(second_x - first_x, second_y - first_y) <= slop;
}
/** Top-left for a frame centred in `box` (belt and skill icons). */
inline std::pair<float, float> centred_blit_origin(Box box, float frame_w, float frame_h) {
    return { box.x + (box.width - frame_w) * .5f, box.y + (box.height - frame_h) * .5f };
}

/** Scale that fills `box` with an inner margin (Attack). Belt uses 1 unless the frame clips the ring. */
inline float fit_icon_scale(float box_w, float box_h, float frame_w, float frame_h, float margin = 0.10f) {
    if (frame_w <= 0.f || frame_h <= 0.f) return 1.f;
    const float inner_w = box_w * (1.f - 2.f * margin), inner_h = box_h * (1.f - 2.f * margin);
    return std::min(inner_w / frame_w, inner_h / frame_h);
}

enum class ItemAction { None, Use, Sell, Buy, Fill, Confirm, Cancel };

struct ItemSheet {
    bool open = false, confirming = false, show_use = false, show_sell = false, show_buy = false, show_fill = false;
    bool identifying_target = false;
    int belt_index = -1;
    std::int64_t trade_finger = -1;
    ItemAction trade_action = ItemAction::None;
    bool trade_inside = true;
    [[nodiscard]] bool show_confirm() const { return confirm.width > 0.f; }
    bool trade_event(std::int64_t finger, Phase phase, float x, float y, ItemAction& action);
    ItemAction chosen = ItemAction::None;
    Box use{}, sell{}, buy{}, fill{}, confirm{}, cancel{};
    [[nodiscard]] bool contains(float x, float y) const {
        return open && (use.contains(x, y) || sell.contains(x, y) || buy.contains(x, y) || fill.contains(x, y)
                        || confirm.contains(x, y) || cancel.contains(x, y));
    }
    [[nodiscard]] ItemAction hit(float x, float y) const {
        if (!open) return ItemAction::None;
        if (use.contains(x, y)) return ItemAction::Use;
        if (sell.contains(x, y)) return ItemAction::Sell;
        if (buy.contains(x, y)) return ItemAction::Buy;
        if (fill.contains(x, y)) return ItemAction::Fill;
        if (confirm.contains(x, y)) return ItemAction::Confirm;
        if (cancel.contains(x, y)) return ItemAction::Cancel;
        return ItemAction::None;
    }
};

[[nodiscard]] inline bool item_dragged(float origin_x, float origin_y, float x, float y) {
    return std::hypot(x - origin_x, y - origin_y) > kItemDragSlop;
}

/** Inventory/stash/cube grid for nearest-cell snap (same origin as item_cursor_command). */
struct SnapGrid {
    float x = 0, y = 0, box_w = 29, box_h = 29;
    int cols = 0, rows = 0, item_w = 1, item_h = 1;
};

[[nodiscard]] inline bool snap_grid_cell(const SnapGrid& grid, float mouse_x, float mouse_y, int& col, int& row) {
    if (grid.cols <= 0 || grid.rows <= 0 || grid.box_w <= 0.f || grid.box_h <= 0.f) return false;
    const float adj_x = mouse_x - grid.x - float(grid.item_w - 1) * grid.box_w / 2.f;
    const float adj_y = mouse_y - grid.y - float(grid.item_h - 1) * grid.box_h / 2.f;
    col = int(std::floor(adj_x / grid.box_w));
    row = int(std::floor(adj_y / grid.box_h));
    const float left = grid.x, top = grid.y;
    const float right = grid.x + float(grid.cols) * grid.box_w, bottom = grid.y + float(grid.rows) * grid.box_h;
    const float dx = mouse_x < left ? left - mouse_x : (mouse_x > right ? mouse_x - right : 0.f);
    const float dy = mouse_y < top ? top - mouse_y : (mouse_y > bottom ? mouse_y - bottom : 0.f);
    if (dx > grid.box_w || dy > grid.box_h) return false;
    const int max_col = std::max(0, grid.cols - std::max(grid.item_w, 1));
    const int max_row = std::max(0, grid.rows - std::max(grid.item_h, 1));
    col = std::clamp(col, 0, max_col);
    row = std::clamp(row, 0, max_row);
    return true;
}

inline std::pair<float, float> snap_grid_point(const SnapGrid& grid, int col, int row) {
    return { grid.x + float(grid.item_w - 1) * grid.box_w / 2.f + (float(col) + 0.5f) * grid.box_w,
             grid.y + float(grid.item_h - 1) * grid.box_h / 2.f + (float(row) + 0.5f) * grid.box_h };
}

inline ItemSheet make_item_sheet(bool can_use, bool can_sell, bool can_buy, bool can_fill = false) {
    ItemSheet sheet;
    sheet.open = can_use || can_sell || can_buy || can_fill;
    sheet.show_use = can_use;
    sheet.show_sell = can_sell;
    sheet.show_buy = can_buy;
    sheet.show_fill = can_fill;
    constexpr float kWidth = 220.f, kHeight = 40.f, kGap = 8.f;
    float left = band_width * .5f - 110.f, top = viewport_height * .5f - 112.f;
    const auto place = [&](Box& box, bool shown) {
        if (!shown) { box = {}; return; }
        box = { left, top, kWidth, kHeight };
        top += kHeight + kGap;
    };
    place(sheet.use, can_use);
    place(sheet.sell, can_sell);
    place(sheet.buy, can_buy);
    place(sheet.fill, can_fill);
    top += 6.f;
    if (can_use || can_fill) {
        sheet.confirm = { left, top, 100.f, kHeight };
        sheet.cancel = { left + 120.f, top, 100.f, kHeight };
    } else sheet.cancel = { left, top, kWidth, kHeight };
    return sheet;
}

inline ItemSheet make_confirm_sheet() {
    ItemSheet sheet;
    sheet.open = true;
    sheet.identifying_target = true;
    constexpr float kHeight = 40.f;
    float left = band_width * .5f - 110.f, top = viewport_height * .5f - 112.f;
    sheet.confirm = { left, top, 100.f, kHeight };
    sheet.cancel = { left + 120.f, top, 100.f, kHeight };
    return sheet;
}

/** The stick as drawn: its ring, its knob, and how far the knob goes. */
inline constexpr float kStickOuter = 83.f, kStickInner = 37.f, kStickTravel = 38.f;

/** Drag-aim when the skill is directional, or when the pad has no monster in focus. */
[[nodiscard]] inline bool swipe_aims(bool dragged, bool directional, bool has_focus) {
    return dragged && (directional || !has_focus);
}

struct Target {
    int skill = -1, unit = -1;
    float x = 0, y = 0;
    bool left = false, valid = false;
    /** An empty button's, or one with an action, has no place in the world. */
    [[nodiscard]] bool placed() const { return x != 0.f || y != 0.f; }
};


/**
 * One thumb on a globe or the weapon button: a tap acts, and a life or mana globe held opens the belt's four columns
 * round itself, one of them taken by letting go on it.
 */
class GlobePress {
public:
    struct Tap { int button = -1, column = -1; };            // a belt column in place of the button's own act
    Tap event(std::int64_t finger, Phase phase, float x, float y, const Layout& layout, std::uint32_t now_ms);
    /** Opens the fan once the hold is long enough. */
    void update(std::uint32_t now_ms);
    [[nodiscard]] bool owns(std::int64_t finger) const { return owner_ != -1 && finger == owner_; }
    [[nodiscard]] bool fan_open() const { return open_; }
    [[nodiscard]] int button() const { return button_; }
    [[nodiscard]] int column() const { return column_; }      // the one under the thumb, or -1
    [[nodiscard]] static bool takes(int button) { return button == kLife || button == kMana || button == kRejuvenation || button == kWeapon; }
    void clear() { *this = {}; }
private:
    std::int64_t owner_ = -1;
    int button_ = -1, column_ = -1;
    std::uint32_t started_ = 0;
    bool inside_ = true, open_ = false;
    Box globe_{};                                             // as it was pressed: the life globe grows
};
inline constexpr std::uint32_t kFanHoldMs = 300;

/** Build a right-hand cast at the caster without a locked enemy. */
[[nodiscard]] inline Target caster_target(int skill, float x, float y) { return { skill, -1, x, y, false, true }; }

/** A skill a touch may cast; `still` takes no aim. */
struct SkillChoice { Target target; bool still = false; };

/** The name over the hero: what the thumb has in hand, or what became of it. */
struct CastLabel {
    static constexpr std::uint32_t kShownMs = 500;
    int skill = -1;
    bool second = false, cancelled = false;
    std::uint32_t since = 0;
    [[nodiscard]] bool shown(std::uint32_t now) const { return skill >= 0 && now - since < kShownMs; }
};

class Input {
public:
    enum class FlickEnd : std::uint8_t { None, Cast, Missed };

    GlobePress globe_press;
    FeedbackState feedback;
    bool alternate = false, alternate_once = false;       // the second set is up; and goes after one cast
    bool attack_down = false, attack_press = false;
    bool run_toggle = false;
    int destination = -1;
    float move_x = 0, move_y = 0;
    float knob_x = 0, knob_y = 0;                         // where the stick's knob is, of 1: with the thumb before the hero sets off
    float tilt = 0;                                       // how far over it is, of 1, for a walk or a run (pad::StickGait)
    float stick_x = 0, stick_y = 0;                       // where the stick's finger came down: its centre
    bool field_tap = false;                               // a tap in the stick's area, off its resting place: the world's
    float field_tap_x = 0, field_tap_y = 0;
    bool aiming = false, dragged = false, stationary = false;
    float origin_x = 0, origin_y = 0, aim_x = 0, aim_y = 0;
    Target preview;
    SkillChoice second;                                   // what a flick makes of the press
    SkillDrag drag;
    std::uint32_t event_ms = 0;                           // when the finger moved, not when the frame came to it; 0 for the frame's
    CastLabel label;
    FlickEnd flick_end = FlickEnd::None;
    std::vector<Target> casts;

    /** The stick, its middle where the finger is: for a place of its own, as over the skill list. */
    void take_stick(std::int64_t finger, float x, float y, std::uint32_t now_ms);
    [[nodiscard]] bool move_held() const { return movement_ != -1; }
    /** Once a frame: whether the stick is clearly over. A thumb that only rests on it isn't, and one that is stays so until it's well back. */
    bool judge_push();
    [[nodiscard]] bool pushed() const { return pushed_; }
    [[nodiscard]] bool moves(std::int64_t finger) const { return finger != -1 && finger == movement_; }
    [[nodiscard]] bool owns(std::int64_t finger) const { return finger != -1 && (finger == movement_ || finger == attack_ || finger == skill_ || finger == page_); }
    void consume_release() { release_consumed_ = true; }
    [[nodiscard]] bool owns_skill(std::int64_t finger) const { return finger != -1 && skill_ == finger; }
    /** The button whose skill is in hand, or -1. */
    [[nodiscard]] int pressed_button() const { return skill_ != -1 ? skill_button_ : -1; }
    /** Whether the skill in hand is the other set's: a flick, or a slide from the II button. */
    [[nodiscard]] bool second_in_hand() const { return skill_ != -1 && (drag.flicked() || skill_ == page_); }
    /** Brought back to where it began (the II button, for a slide): letting go casts nothing. */
    [[nodiscard]] bool cancelling() const { return skill_ != -1 && drag.returned(); }

    /**
     * Follows the finger that holds a skill. True as the second skill takes over: `preview` is then it, and
     * the caller aims it afresh.
     */
    bool track_skill(std::int64_t finger, float x, float y, std::uint32_t now_ms, bool lifted = false);
    /** A blow's aim in hand: SkillDrag::point. */
    void point_aim(std::uint32_t now_ms);
    /**
     * Follows the finger that went down on the II button. The slot whose second skill it has just come to, for
     * the caller to put in `preview`; else -1.
     */
    int slide(std::int64_t finger, float x, float y, std::uint32_t now_ms);

    /** Drop ownership for a finger that lifted (routes that skip event() must call this). */
    void release_finger(std::int64_t finger);
    void clear();
    /** All but the stick: a page that opens doesn't stop the hero. */
    void clear_buttons();
    void frame() { attack_press = run_toggle = field_tap = false; destination = -1; flick_end = FlickEnd::None; casts.clear(); }
    void event(std::int64_t finger, Phase phase, float x, float y, Target target = {}, bool immediate = false, bool editor = false, std::uint32_t now_ms = 0,
               const SkillChoice& other = {});

private:
    void press_skill(std::int64_t finger, int button, float x, float y, const Layout& layout, const Target& target, bool immediate, const SkillChoice& other, std::uint32_t now_ms);
    void lift_skill(float x, float y, std::uint32_t now_ms);
    void lift_page(std::uint32_t now_ms);

    bool release_consumed_ = false;
    int skill_button_ = -1;
    std::int64_t movement_ = -1, skill_ = -1, attack_ = -1, page_ = -1;
    bool page_left_ = false, slide_aims_ = false;
    std::uint32_t page_tap_ms_ = 0;
    bool move_dragged_ = false, pushed_ = false;
    std::uint32_t move_down_ms_ = 0, move_tap_ms_ = 0;
    float move_tap_x_ = 0, move_tap_y_ = 0;
};

} // namespace d2d::client::touch
