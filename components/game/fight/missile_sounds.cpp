// SPDX-License-Identifier: GPL-3.0-or-later
// Fight (fight.hpp): a missile's sounds (FUN_004cd540, FUN_004d2d70): its TravelSound from its first frame, on it while it
// flies; its HitSound where it struck (gone before its end).
#include <ai/units.hpp>
#include <cues.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <motion.hpp>

#include <algorithm>
#include <cstdint>
#include <iterator>
#include <span>
#include <vector>

namespace d2d::game {

// The level's monster by its unit id, or a player's pet (a revived one lays too); null when it's gone.
static const Monster* layer_of(const Fight& fight, int id) {
    if (const auto found = std::ranges::find(fight.monsters, id, &Monster::id); found != fight.monsters.end()) return &*found;
    for (const auto* hero : fight.heroes)
        if (const auto found = std::ranges::find(hero->pets, id, [](const auto& pet) { return pet.monster.id; }); found != hero->pets.end()) return &found->monster;
    return nullptr;
}

// What sounds as it's made (FUN_004b9a00, no delay): on it, or, one its monster lays (spider_lays), on that monster, where
// it stands (0x4e2ea7).
static void birth_cue(Fight& fight, const Missile& missile, std::uint32_t now_ms) {
    if (missile.birth_sound <= 0) return;
    const bool laid = !missile.visual_only && missile.owner >= 0;
    const auto* layer = laid ? layer_of(fight, missile.owner) : nullptr;
    const float x = layer ? float(layer->unit.x) : missile.x, y = layer ? float(layer->unit.y) : missile.y;
    fight.cues.cue_on(laid ? unit_key(kSoundOnMonster, missile.owner) : unit_key(kSoundOnMissile, missile.sound), missile.birth_sound, now_ms, x, y);
}

// A row's ProgSound (+0x34) plays only where a client function plays it, never on a loop of its
// animation: do 9 (FUN_004d39c0, Meteor's centre with its skill) once at age CltParam1 - 2, FUN_004ba790
// first stopping one playing on it (no do-9 row has a TravelSound); do 51's recycler blast at its birth
// (missiles_update).
// Molten Boulder's (do 47, FUN_004d5950) as each bounce comes off its count (FUN_004da320).
// ponytail: the Andariel control's columns (0x4d5310 -> 0x4ce850 at age 0x13b) aren't made.
auto Fight::flight_sounds(std::uint32_t now_ms) -> std::vector<Flying> {
    std::vector<Flying> flying;
    for (auto& missile : missiles) {
        if (!missile.info) continue;
        const auto prog_sound = [&](int age) {
            cues.cue_on(missile.sound ? unit_key(kSoundOnMissile, missile.sound) : 0, missile.info->prog_sound, now_ms, missile.x, missile.y);
            missile.prog_sound_phase = age;
        };
        const int age = int(now_ms - missile.born) / 40;
        if (missile.info->clt_do == 47 && missile.info->prog_sound > 0 && age > 0 && age != missile.prog_sound_phase
            && d2d::rules::motion_after(missile.motion, age).bounces < d2d::rules::motion_after(missile.motion, age - 1).bounces)
            prog_sound(age);
        if (missile.info->clt_do == 9 && missile.info->prog_sound > 0 && missile.clt_light_to > 0 && age == std::max(missile.info->clt_params[0], 1) - 2
            && age != missile.prog_sound_phase)
            prog_sound(age);
        if (missile.sound == 0) {
            missile.sound = ++missile_sounds;
            cues.cue_on(unit_key(kSoundOnMissile, missile.sound), missile.info->travel_sound, now_ms, missile.x, missile.y, missile.sound);
            birth_cue(*this, missile, now_ms);
        }
        flying.push_back({ missile.sound, missile.dies, missile.x, missile.y, missile.info->hit_sound });
    }
    return flying;
}

auto Fight::landing_sounds(std::span<const Flying> flying, std::uint32_t now_ms) -> void {
    for (const auto& flown : flying)
        if (now_ms < flown.dies && !std::ranges::contains(missiles, flown.sound, &Missile::sound))
            cues.cue_on(unit_key(kSoundOnMissile, flown.sound), flown.hit_sound, now_ms, flown.x, flown.y);
}

// Each missile its sound id (its identity on the client: View::Shot::sound) before any view sees
// it, the frame it's made: its TravelSound starts then too.
auto Fight::join_pending(std::uint32_t now_ms) -> void {
    std::ranges::move(pending, std::back_inserter(missiles));
    pending.clear();
    for (auto& missile : missiles)
        if (missile.info && missile.sound == 0) {
            missile.sound = ++missile_sounds;
            cues.cue_on(unit_key(kSoundOnMissile, missile.sound), missile.info->travel_sound, now_ms, missile.x, missile.y, missile.sound);
            birth_cue(*this, missile, now_ms);
        }
}

}  // namespace d2d::game
