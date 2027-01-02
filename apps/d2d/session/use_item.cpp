// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): the item panel an NPC's service opens (use_item.hpp,
// game.exe's .\UI\UseItem.cpp): its clicks, keys and answer. The rest is in
// this directory.
#include "input/touch/input.hpp"
#include "session.hpp"

#include "audio/audio.hpp"
#include "items/use_item.hpp"
#include "platform.hpp"
#include "scene.hpp"
#include "ui.hpp"

#include <d2s_items.hpp>
#include <item_gen.hpp>
#include <item_text.hpp>

#include <algorithm>
#include <cstddef>
#include <utility>
#include <vector>

namespace d2d::client {

// Charsi's, Larzuk's or Anya's menu entry (0x4b35b0 / its twins): the menu
// shuts, the panel opens (0x4c0620 -> FUN_004c0380: Esc's close-all first,
// FUN_00456300) with the inventory beside it. The talk goes on while it's up.
auto ClientSession::open_use_item(int npc) -> void {
    if (!level || std::size_t(npc) >= level->npcs.size()) return;
    use_item::open(use_item, npc, level->npcs[std::size_t(npc)].hc_idx, now_ms);
    char_open = stash_open = cube_open = tree_open = quest_log.open = party.open = hireling.open = false;
    waypoint = {};
    inv_open = true;
}

// S->C 0x58 kind 0 (FUN_004c0550 -> FUN_004c0380): an object's panel (the
// orifice's), the same close-all and the inventory beside it.
auto ClientSession::open_object_item(int object) -> void {
    close_use_item();
    use_item::open_object(use_item, object, now_ms);
    char_open = stash_open = cube_open = tree_open = quest_log.open = party.open = hireling.open = false;
    waypoint = {};
    inv_open = true;
}

// FUN_004c0090: shut; a held item back on the cursor (FUN_00468070).
// The inventory goes with it: the open sets UI 0xe alone (FUN_004c0380, after the close-all), whose
// flag is what draws the inventory beside the panel (FUN_00456ee0), and the close clears it.
auto ClientSession::close_use_item() -> void {
    // By touch the bag stays for an item in the hand or on its way there, whose only other place is the ground.
    const bool by_finger = touch_work().shown();
    if (use_item.open()) inv_open = inv_open && (held || touch_bag.work_item >= 0) && last_device == touch::LastDevice::Touch;
    touch_bag.work_leaves = by_finger && inv_open;           // it shuts once the item is back in its place
    touch_bag.work_next = -1;
    touch_work_ask = TouchWorkAsk::None;
    use_item = {};
}

bool ClientSession::use_item_takes(const d2d::d2s::Item& item) const {
    if (use_item.kind == 0) return use_item::object_takes(item.code, item.identified);
    return item.identified
        && (use_item.hc_idx == use_item::kCharsi   ? d2d::rules::imbuable(scene->rules, item, character.expansion)
            : use_item.hc_idx == use_item::kLarzuk ? d2d::rules::socketable(scene->rules, item)
            : use_item.hc_idx == use_item::kAnya   && d2d::rules::nameable(scene->rules, item));
}

// The panel's handlers come first while it's up (FUN_004c0380 hangs them,
// 0x727950): every press and release is its own, the inventory's only in
// state 1; Esc and Space shut it. The right button's press and release
// (0x204 / 0x205) are the left's (FUN_004bfc50 / FUN_004c04e0).
auto ClientSession::drive_use_item(Mouse& mouse, std::vector<SDL_Keycode>& keys, Audio& audio) -> void {
    if (!use_item.open() || !scene) return;
    const auto play = [&](const use_item::Outcome& out) {
        for (const int sound : out.sounds)
            if (sound > 0) audio.play_sfx(*scene, sound, 1.f, 0);
    };
    const auto act = [&](const use_item::Outcome& out) {
        play(out);
        if (out.act == use_item::Act::kPlace && held) {
            use_item.item = held->id;
            if (const auto found = scene->sound_index.find(d2d::game::item_sound(*scene, *held, false)); found != scene->sound_index.end())
                audio.play_sfx(*scene, found->second, 1.f, 0);   // FUN_004c1d60
        }
        if (out.act == use_item::Act::kSend) {
            if (use_item.kind == 0) send(cmd::ObjectItem{ use_item.npc, use_item.item, true });   // FUN_00478700(object, item, 3)
            else send(cmd::Imbue{ use_item.npc, use_item.item });                                 // FUN_004b2370
        }
        if (out.act == use_item::Act::kClose) {
            if (use_item.kind == 0) send(cmd::ObjectItem{ use_item.npc, -1, false });            // FUN_00478700(object, 0, 2)
            close_use_item();
        }
    };
    if (touch_work().shown()) {                              // by touch: the window beside the bag asks
        using use_item::State;
        const auto ask = std::exchange(touch_work_ask, TouchWorkAsk::None);
        if (ask == TouchWorkAsk::Place && held && use_item.state == State::kOpen && use_item_takes(*held)) {
            use_item.state = State::kPlaced;
            act({ .act = use_item::Act::kPlace });
        } else if (ask == TouchWorkAsk::TakeOut && use_item.state == State::kPlaced) {
            use_item.state = State::kOpen;
            use_item.item = -1;
            play({ .sounds = { use_item::kPass } });
        } else if (ask == TouchWorkAsk::Do && use_item.state == State::kPlaced) {
            use_item.state = State::kWaiting;
            act({ .act = use_item::Act::kSend, .sounds = { use_item::kPass, use_item::kSelect } });
        } else if (ask == TouchWorkAsk::Cancel) {
            use_item::Outcome out;
            use_item::cancel(use_item, out);
            act(out);
            if (!use_item.open()) return;
        }
    }
    if (std::ranges::any_of(keys, [](SDL_Keycode key) { return key == SDLK_ESCAPE || key == SDLK_SPACE; })) {
        act(use_item::key(use_item));
        std::erase_if(keys, [](SDL_Keycode key) { return key == SDLK_ESCAPE || key == SDLK_SPACE; });
        if (!use_item.open()) return;
    }
    if (touch_work().shown()) {
        mouse.down = mouse.press_this_frame = mouse.rpress_this_frame = mouse.release_this_frame = mouse.rrelease_this_frame = false;
        return;
    }
    const Scene::InvLayout lay = touch_enabled ? touch_inv_layout() : scene->layouts().inv_layout[std::size_t(std::max(character.character_class, 0))];
    const bool in_inventory = inv_open && mouse.x >= lay.panel_x && mouse.x < lay.panel_x + 320 && mouse.y >= lay.panel_y && mouse.y < lay.panel_y + 432;
    const int close_x = lay.panel_x + 0x12, close_bottom = lay.panel_y + 416;
    const bool on_close_box = inv_open && mouse.x >= close_x && mouse.x < close_x + 0x20 && mouse.y > close_bottom - 0x20 && mouse.y <= close_bottom;
    const bool accepted = held && use_item_takes(*held);
    bool inventory_press = false;
    for (const bool pressed : { mouse.press_this_frame, mouse.rpress_this_frame }) {
        if (!pressed || !use_item.open()) continue;
        const auto out = use_item::press(use_item, mouse.x, mouse.y, now_ms, in_inventory, on_close_box, held.has_value(), accepted);
        inventory_press = inventory_press || out.act == use_item::Act::kInventory;
        act(out);
    }
    for (const bool released : { mouse.release_this_frame, mouse.rrelease_this_frame })
        if (released && use_item.open()) act(use_item::release(use_item, mouse.x, mouse.y, on_close_box));
    // The inventory takes its own clicks in state 1, nothing else does.
    const bool inventory_own = use_item.state == use_item::State::kOpen && in_inventory && !on_close_box;
    if (!inventory_press && !inventory_own) mouse.down = mouse.press_this_frame = mouse.rpress_this_frame = false;
    if (!inventory_own) mouse.release_this_frame = mouse.rrelease_this_frame = false;
}

// S->C 0x58 for the panel (FUN_004c0550): 6 / 7 shut it, the talk ends with it; 5 plays
// Sounds.txt row 5 (the orifice's +6 set) as the staff goes in.
auto ClientSession::use_item_reply(int kind, Audio* audio) -> void {
    if (kind == 5 && scene && audio) audio->play_sfx(*scene, 5, 1.f, 0);
    const int made = kind == 6 && touch_work().shown() ? use_item.item : -1;
    if (use_item::reply(use_item, kind)) close_use_item();
    if (made >= 0) {                                         // by touch the bag stays, with what was made of the item beside it
        inv_open = true;
        touch_bag.work_leaves = false;
        touch_bag.chosen = made;
    }
}

}  // namespace d2d::client
