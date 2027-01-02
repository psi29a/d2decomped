// SPDX-License-Identifier: GPL-3.0-or-later
// A finger's tap on the world acts on what it lands on, as the mouse's click does; a tap on an attribute's button asks
// before a point is spent.
#include "input/touch/feel.hpp"
#include "input/touch/layout.hpp"
#include "session.hpp"

#include "common.hpp"
#include "input/touch/input.hpp"
#include "input/touch/tap.hpp"
#include "netgame.hpp"
#include "render/perspective.hpp"
#include "scene.hpp"
#include "screen.hpp"
#include "ui.hpp"

#include <level_ids.hpp>
#include <protocol.hpp>
#include <skills.hpp>
#include <world.hpp>

#include <algorithm>
#include <cstddef>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

/** What a tap at a viewport spot means: the unit nearest it within a fingertip, and whether that is a foe. */
auto ClientSession::touch_tap_pick(float x, float y) const -> std::pair<PadPick, bool> {
    if (!scene || !level) return {};
    std::vector<touch::TapSpot> spots;
    std::vector<PadPick> picks;
    const Perspective camera{ int(touch::viewport_width) };
    const auto add = [&](const PadPick& pick, float height, bool foe, bool person = false) {
        const auto feet = camera.unit(int(touch::viewport_width) / 2 + int((pick.x - cam_x - pick.y + cam_y) * kIsoW / 2),
                                      camera_screen_y() + int((pick.x - cam_x + pick.y - cam_y) * kIsoH / 2));
        spots.push_back({ float(feet.x), float(feet.y), height * float(feet.scale) / 256.f, foe, person });
        picks.push_back(pick);
    };
    constexpr float kBody = 60.f, kThing = 44.f, kDrop = 20.f;   // a drawn unit's rough height, in pixels
    for (const auto& monster : view.monsters)
        if (monster.targetable() && monster.align != 2 && !monster.ally_not_interact(*scene, level->id))
            add({ PadPick::kMonster, monster.id, monster.unit.x, monster.unit.y }, kBody, true);
    for (const auto& item : view.ground) add({ PadPick::kItem, item.id, item.x, item.y }, kDrop, false);
    for (const auto& thing : usable_things()) {
        if (thing.id > kWarpThings) {
            const bool person = thing.id >= 0 && level->npcs[std::size_t(thing.id)].root != "objects";
            add({ PadPick::kThing, thing.id, thing.x, thing.y }, person ? kBody : kThing, false);
            continue;
        }
        const int warp = kWarpThings - thing.id;           // found by its mouth, walked to at its click spot
        add({ PadPick::kWarp, warp, thing.x, thing.y }, kThing, false);
        const auto [click_x, click_y] = d2d::game::World::warp_click_spot(level->warps[std::size_t(warp)]);
        picks.back().x = click_x;
        picks.back().y = click_y;
    }
    // Another player, to ask for a trade: only in town, where a fight's tap can't land on them.
    if (net_game && net_game->trade.state == 0 && d2d::rules::level_ids::is_town(level->id))
        for (std::size_t index = 0; index < view.others.size(); ++index)
            if (const auto& other = view.others[index]; !other.ghost && !other.dead && !other.hostile)
                add({ PadPick::kThing, -4000 - int(index), other.unit.x, other.unit.y }, kBody, false, true);
    const int hit = touch::pick_tap(spots, x, y);
    if (hit < 0) return {};
    return { picks[std::size_t(hit)], spots[std::size_t(hit)].foe };
}

/** A tap on the field: attack, pick up, talk, open or enter what is under it; walk where nothing is. */
void ClientSession::touch_tap_world(float x, float y) {
    touch_takes.clear();                                     // told to do something else
    touch_takes_now = -1;
    if (!pad_field() || view.dead || !scene || !level) return;
    const auto [pick, foe] = view.ghost ? std::pair{ PadPick{}, false } : touch_tap_pick(x, y);
    touch_mark = { foe ? touch::TapMeans::Attack : pick.kind != PadPick::kNone ? touch::TapMeans::Use : touch::TapMeans::Walk, x, y, wall_ms };
    switch (pick.kind) {
        case PadPick::kMonster: {
            // The big button's skill, where it is one that takes a target; else a plain attack.
            const int bound = touch_bound_skill(touch::kAttackBind);
            const auto* info = scene->skills.get(bound);
            const int skill = info && !info->passive && !info->target_corpse && !touch_stationary(bound) ? bound : 0;
            auto target = resolve_skill(touch_player, skill);
            if (!target.valid) return;
            target.unit = pick.id;
            target.x = pick.x;
            target.y = pick.y;
            touch_player.target = pick.id;              // the skill buttons take the same foe next
            touch_strike(target);
            return;
        }
        case PadPick::kItem: send(cmd::Pickup{ pick.id }); return;
        case PadPick::kThing: send(cmd::Interact{ pick.id }); return;
        case PadPick::kWarp: send(cmd::Move{ pick.x, pick.y, true }); return;
        case PadPick::kNone: break;
    }
    float flat_x = touch::to_legacy_x(x), flat_y = y;
    if (perspective_on()) {
        const auto spot = Perspective(ui_width()).cursor(int(flat_x), int(flat_y));
        flat_x = float(spot[0]);
        flat_y = float(spot[1]);
    }
    const float iso_u = (flat_x - float(ui_width()) / 2) / (kIsoW / 2);
    const float iso_v = (flat_y - float(camera_screen_y())) / (kIsoH / 2);
    send(cmd::Move{ cam_x + (iso_u + iso_v) / 2, cam_y + (iso_v - iso_u) / 2, true });
}

/** The foe a touch button goes at now: the held skill's, else the big button's. */
auto ClientSession::touch_foe_pick() -> PadPick {
    const int unit = touch_input.aiming ? (touch_skill_hold.cancelled ? -1 : touch_input.preview.unit)
                                        : resolve_skill(touch_player, touch_bound_skill(touch::kAttackBind)).unit;
    const auto foe = std::ranges::find(view.monsters, unit, &Monster::id);
    if (unit < 0 || foe == view.monsters.end() || !foe->alive()) return {};
    return { PadPick::kMonster, unit, foe->unit.x, foe->unit.y };
}

void ClientSession::touch_feel(touch::Feel what) const {
    if (last_device == touch::LastDevice::Touch && g_on_touch_feel) g_on_touch_feel(what);
}

void ClientSession::touch_tell(std::string_view line, touch::Feel feel) {
    touch_feel(feel);
    touch_told = line;
    touch_told_no = feel == touch::Feel::Refused;
    touch_told_until = wall_ms + 1500;
}

} // namespace d2d::client
