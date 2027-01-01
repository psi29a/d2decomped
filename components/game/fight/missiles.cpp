// SPDX-License-Identifier: GPL-3.0-or-later
// Fight (fight.hpp): ammo, wear, missiles, bursts and auras. The rest is in this directory.
#include "fight.hpp"

#include "ai.hpp"
#include "ai/units.hpp"
#include "character.hpp"
#include "client_missiles.hpp"
#include "cues.hpp"
#include "gamedata.hpp"
#include "inventory.hpp"
#include "item_text.hpp"
#include "level.hpp"
#include "npc.hpp"
#include "skill_text.hpp"
#include "spawning.hpp"

#include <ammo.hpp>
#include <aura_filter.hpp>
#include <combat.hpp>
#include <d2s_items.hpp>
#include <item_price.hpp>
#include <leap.hpp>
#include <level_ids.hpp>
#include <missile_damage.hpp>
#include <missile_hits.hpp>
#include <missiles.hpp>
#include <monsters.hpp>
#include <overlays.hpp>
#include <points.hpp>
#include <replenish.hpp>
#include <rules.hpp>
#include <set_list.hpp>
#include <skills.hpp>
#include <sound_ids.hpp>
#include <uniques.hpp>
#include <wear.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <functional>
#include <iterator>
#include <limits>
#include <memory>
#include <optional>
#include <ranges>
#include <span>
#include <string>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::game {

namespace {

constexpr int kTerror = 77;                     // Skills.txt Terror: Howl's state (FUN_005ddd00, 0x4d)
constexpr int kFanSideEventTag = std::numeric_limits<int>::min();

}  // namespace

// FUN_005db410 gives the fan's side requests flag 0x10000. FUN_0059fa30
// turns it into missile flag 2; FUN_005ad730 turns that into damage-record
// flag 0x80; and FUN_0057c6c0 then skips the shooter's event 6. target_id is
// otherwise unused by a friendly fan missile (guided monster missiles use it).
auto fan_side_event_tag(bool side) -> int { return side ? kFanSideEventTag : -1; }

// The event-6 item effects d2d has ported. The hit's ordinary weapon damage,
// elements, leech, deadly / critical strike and skill knockback are not event
// callbacks and remain on a side missile.
auto missile_owner_event_fighter(d2d::rules::Fighter fighter, int event_tag) -> d2d::rules::Fighter {
        if (event_tag != kFanSideEventTag) return fighter;
        fighter.crushing = 0;
        fighter.open_wounds = 0;
        fighter.item_slow = 0;
        fighter.item_freeze = fighter.item_howl = 0;
        fighter.hit_events = false;                      // and its skill on hit
        fighter.knockback = false;
        return fighter;
    }

// Howl's run (FUN_005ddd00): on a monster swaps_ai lets, alive, Terror's state (0x38, skill 77 level 1) for
// `frames` with no AI toggle at its end (FUN_0056e900), special AI 11 (FUN_005b0e00) and a think next frame.
auto Fight::howl_run(Monster& howled, int frames, std::uint32_t now_ms) -> void {
        if (!howled.alive() || !swaps_ai(*game_data, howled)) return;
        put_state(*game_data, howled, { kTerror, 1, now_ms + std::uint32_t(frames) * 40 }, now_ms);
        ai_toggle(*game_data, howled, 11);
        howled.next_act = now_ms + 40;
        howled.scheduled_older_think_ms.reset();   // FUN_00540e60(2, 0), then filed anew (FUN_005417d0): behind a run already due then
    }

// Concentration's share at (x, y) of a skill with that Param1, % (FUN_006461d0): Blessed Hammer's.
auto Fight::concentration_share(float x, float y, int param1) const -> int {
        const auto auras = friendly_auras(x, y);
        const AuraOn* strongest = nullptr;
        for (const auto& aura : auras)
            if (aura.skill->aurastate == "concentration" && (!strongest || aura.level > strongest->level)) strongest = &aura;
        if (strongest)
            for (std::size_t i = 0; i < strongest->skill->aurastat.size(); ++i)
                if (strongest->skill->aurastat[i] == d2d::d2s::kDamagePercent)
                    return d2d::rules::aura_influence(d2d::rules::eval_calc(game_data->skills, strongest->skill->aura_calc[i], strongest->env, strongest->skill->id, strongest->level), param1);
        return 0;
    }

auto Fight::other_target() -> void {
        const auto reach = in_reach();
        if (reach.empty()) { actor->attack_mon = -1; return; }
        actor->attack_mon = pick_after(reach, actor->attack_mon);   // FUN_0056bd10
        turn_toward(monsters[std::size_t(actor->attack_mon)].unit.x, monsters[std::size_t(actor->attack_mon)].unit.y);
    }

// Ammo (FUN_0056c4e0 has it, FUN_0056c3f0 spends one of its quantity,
// stat 70): with a bow or crossbow (ItemTypes bow / xbow) the quiver or
// throwable in either hand (right first), else the weapon itself when
// it's a throwable.

// Its index in the items with some left, or -1; at -1 the cast is
// refused and a spent stack in hand swapped out (FUN_005da8b0 ->
// FUN_00580310, cast_missile).
// 0x4c54f0: the client's.
auto Fight::ammo_index() const -> int {
        using namespace d2d::d2s;
        const auto& tables = game_data->rules;
        auto arm = [&](int slot) -> int {
            for (std::size_t i = 0; i < actor->character.items.size(); ++i)
                if (actor->character.items[i].location == item_location::kEquipped && actor->character.items[i].slot == slot) return int(i);
            return -1;
        };
        const int right = arm(body_location::kRightArm), left = arm(body_location::kLeftArm);
        auto type_of = [&](int index) -> std::string {
            const auto found = index >= 0 ? tables.item_info.find(actor->character.items[std::size_t(index)].code) : tables.item_info.end();
            return found != tables.item_info.end() ? found->second.type : std::string{};
        };
        auto bow = [&](int index) { return d2d::rules::type_is(tables, type_of(index), "bow") || d2d::rules::type_is(tables, type_of(index), "xbow"); };
        auto ammo = [&](int index) { return index >= 0 && (d2d::rules::type_is(tables, type_of(index), "misl") || throwable(*game_data, actor->character.items[std::size_t(index)].code)); };
        int found = -1;
        if (bow(right) || bow(left)) found = ammo(right) && !bow(right) ? right : ammo(left) && !bow(left) ? left : -1;
        else found = right >= 0 && throwable(*game_data, actor->character.items[std::size_t(right)].code) ? right
                   : left >= 0 && throwable(*game_data, actor->character.items[std::size_t(left)].code) ? left : -1;
        // FUN_0062a310. Its write of quantity 0 (stat 0x7d) changes nothing here: d2d's quantity is never under 0 but for none.
        return found >= 0 && d2d::rules::quantity_left(tables, actor->character.items[std::size_t(found)]) ? found : -1;
    }

// A bow's or crossbow's shot (FUN_00645f00): magicarrow with stat 157
// (item_magicarrow), explodingarrow with 158, else arrow / bolt; null
// for any other weapon. `shot_level`, for magicarrow and explodingarrow, gets that
// stat's value: Attack's do (FUN_0056f070) makes the shot at it (FUN_0056ecb0's
// level), not at the skill's.

// The plain attack (do 1, FUN_0056f070) fires it from where the player
// stands.
auto Fight::weapon_missile(int* shot_level) const -> const GameData::MissileInfo* {
        using namespace d2d::d2s;
        const auto& tables = game_data->rules;
        bool crossbow = false, bow = false;   // 0x4c6030: the client's Attack
        for (const auto& item : actor->character.items)
            if (item.location == item_location::kEquipped && (item.slot == body_location::kRightArm || item.slot == body_location::kLeftArm))
                if (const auto found = tables.item_info.find(item.code); found != tables.item_info.end()) {
                    crossbow = crossbow || d2d::rules::type_is(tables, found->second.type, "xbow");
                    bow = bow || d2d::rules::type_is(tables, found->second.type, "bow");
                }
        if (!bow && !crossbow) return nullptr;
        int magic = 0, exploding = 0;
        for (const auto& prop : gear_props(*game_data, actor->character.items)) {
            if (prop.stat == kItemMagicArrow) magic += prop.value;
            if (prop.stat == kItemExplosiveArrow) exploding += prop.value;
        }
        const char* name = magic > 0 ? "magicarrow" : exploding > 0 ? "explodingarrow" : crossbow ? "bolt" : "arrow";
        if (shot_level && (magic > 0 || exploding > 0)) *shot_level = magic > 0 ? magic : exploding;
        const auto found = game_data->missiles.find(name);
        return found != game_data->missiles.end() ? &found->second : nullptr;
    }

// Whether the shot takes ammo: the plain attack's (not a magic arrow:
// FUN_0056f070's 0x1b), a skill with decquant (FUN_0056f7f0), Throw
// (FUN_0056f460); the ammo checks (srvstfunc 4, FUN_005da8b0) too.
auto Fight::needs_ammo(const d2d::rules::Skill& skill) const -> bool {
        if (skill.srvdofunc == ServerDoFunction::kAttack) {
            const auto* shot = weapon_missile();
            return shot && shot != &game_data->missiles.at("magicarrow");
        }
        return skill.decquant || skill.srvdofunc == ServerDoFunction::kThrow || skill.srvdofunc == ServerDoFunction::kLeftHandThrow || skill.srvstfunc == ServerStartFunction::kCheckAmmo;
    }

auto Fight::spend_ammo(int index) -> void {
        if (index < 0) index = ammo_index();
        if (index < 0) return;
        auto& spent = actor->character.items[std::size_t(index)];
        const auto shot = d2d::rules::shot_spent(spent.quantity, d2d::rules::max_durability(spent));   // FUN_0056c310
        spent.quantity = shot.quantity;
        d2d::rules::replenish_arm(game_data->rules, spent, d2d::rules::kReplenishQuantity);   // FUN_0056c310 -> FUN_00558580
        spent.durability = shot.durability;                                                   // 0x56c39f: back at its max (FUN_00625e00)
        if (spent.quantity <= 0) out_of_ammo(std::size_t(index));
    }

// Ammo run out (FUN_00580310 -> FUN_00580030): a magic or better weapon
// (quality 4..9, FUN_0062a0f0) breaks and stays; anything else goes, and
// the inventory's first of its code (not broken) takes its slot if it
// can be worn (FUN_00562a30 -> FUN_0062eaf0), else none does; then,
// none taking it, ReEquip (reequip).
auto Fight::out_of_ammo(std::size_t index) -> void {
        using namespace d2d::d2s;
        auto& item = actor->character.items[index];
        const auto& tables = game_data->rules;
        item.quantity = 0;
        const auto info = tables.item_info.find(item.code);
        const auto base = tables.item_base.find(item.code);
        const auto kind = info != tables.item_info.end() ? tables.types.find(info->second.type) : tables.types.end();
        const bool typed = kind != tables.types.end();
        const auto spent = d2d::rules::spent_fate({ base != tables.item_base.end() && base->second.stackable, typed && kind->second.throwable,
                                                    d2d::rules::own_stat(tables, item, d2d::rules::kItemThrowable) != 0, item.quantity,
                                                    info != tables.item_info.end() && d2d::rules::type_is(tables, info->second.type, "weap"),
                                                    item.quality >= 4 && item.quality <= 9, d2d::rules::broken(item), typed && kind->second.reload,
                                                    typed && kind->second.reequip });
        if (spent.fate == d2d::rules::SpentFate::stays || spent.fate == d2d::rules::SpentFate::emptied) return;
        if (spent.fate == d2d::rules::SpentFate::breaks) {
            d2d::rules::wield_leaves(game_data->rules, actor->character.items, item);   // FUN_0055f850 -> FUN_0063d2b0
            item.flags |= 0x100u;
            item.durability = 0;
            settle_requirements(*game_data, actor->character);   // FUN_0055f850 -> FUN_0055dbc0
            d2d::rules::free_set_list(game_data->rules, actor->character.items, item);   // FUN_0055f850 -> FUN_00663cc0(.., 1, 1)
            return;
        }
        // FUN_00560cd0 refuses with an item on the cursor (FUN_0063c1e0 at 0x560d23): the spent stack
        // stays in its slot, so no reload takes it (0x5801a3); the next refused shot tries again.
        const bool taken_off = !actor->held;
        bool took = false;
        if (taken_off) {
            const std::string code = item.code;
            const auto slot = item.slot;
            d2d::rules::wield_leaves(game_data->rules, actor->character.items, item);
            actor->character.items.erase(actor->character.items.begin() + std::ptrdiff_t(index));
            // The reload (0x580120, the type's Reload): rules::reload_pick, the pack's first of its code that isn't broken.
            const auto next = !spent.reload ? actor->character.items.end() : std::ranges::find_if(actor->character.items, [&](const Item& other) {
                return other.code == code && other.location == item_location::kStored && other.panel == item_panel::kInventory && !d2d::rules::broken(other); });
            // Only the first is tried, and only if it can be worn (FUN_00562a30 -> FUN_0062eaf0).
            if (next != actor->character.items.end()
                && d2d::rules::can_wear(game_data->rules, *next, slot, wearer(*game_data, actor->character.header.cls, actor->character.items, actor->character.stats), required_level(*game_data, *next, actor->character.header.cls))) {
                next->location = item_location::kEquipped; next->slot = slot; next->panel = 0;
                d2d::rules::wield_enters(game_data->rules, actor->character.items, *next);   // FUN_00562a30 -> FUN_0063d1d0
                took = true;
            }
        }
        // 0x5801bb: no reload took the slot (the cursor's refusal too) and the type has ReEquip.
        const bool reequipped = !took && spent.reequip && reequip();
        if (taken_off || reequipped) settle_requirements(*game_data, actor->character);   // FUN_00562a30 -> FUN_0055dbc0
    }

auto Fight::reequip() -> bool {
        using namespace d2d::d2s;
        auto& items = actor->character.items;
        const auto& tables = game_data->rules;
        d2d::rules::KeptWeapon weapon{ .id = std::exchange(actor->kept_weapon, 0) };   // FUN_00623410; cleared at 0x58001d (FUN_006233a0)
        const auto found = weapon.id != 0 ? std::ranges::find(items, weapon.id, &Item::id) : items.end();
        if (found != items.end()) {
            weapon.of_game = weapon.ours = true;   // FUN_00552f60 / FUN_0063ad50: the player's items are the game's and theirs
            weapon.page = found->location == item_location::kStored && found->panel == item_panel::kInventory ? 0 : 0xff;   // FUN_00628250
            if (weapon.page == 0)
                weapon.found_slot = d2d::rules::auto_equip_slot(tables, items, *found, wearer(*game_data, actor->character.header.cls, items, actor->character.stats),
                                                              required_level(*game_data, *found, actor->character.header.cls));   // FUN_0055d710 mode 0
        }
        const int slot = d2d::rules::reequip_slot(weapon);
        if (slot < 0) return false;
        found->location = item_location::kEquipped; found->slot = slot; found->panel = found->column = found->row = 0;
        d2d::rules::wield_enters(tables, items, *found);   // FUN_00562a30 -> FUN_0063d1d0
        return true;
    }

// One item's wear (FUN_00559e30): armour 10 %, a throwable 10 %, any
// other weapon 4 % to lose 1 durability. A classic game's throwable doesn't
// wear (0x559e88).

// At 0 armour breaks; a stack loses one of its quantity and comes back
// whole (its last: out of ammo); any other weapon stays at 0.
auto Fight::wear(std::size_t index, std::uint32_t now_ms) -> void {
        using namespace d2d::d2s;
        auto& item = actor->character.items[index];
        const auto& tables = game_data->rules;
        const auto info = tables.item_info.find(item.code);
        if (info == tables.item_info.end()) return;
        const bool armor = d2d::rules::type_is(tables, info->second.type, "armo"), weapon = d2d::rules::type_is(tables, info->second.type, "weap");
        if ((!armor && !weapon) || !d2d::rules::has_durability(tables, item) || d2d::rules::broken(item)) return;   // FUN_00629930
        const bool thrown = throwable(*game_data, item.code);
        if (!armor && thrown && !game_expansion) return;   // 0x559e88: a classic game's, no draw
        const int chance = armor || thrown ? 10 : 4;
        if (int(actor->seed(100)) >= chance) return;
        if (item.durability - 1 >= 1) {
            item.durability = std::min(item.durability - 1, d2d::rules::max_durability(item));
            d2d::rules::replenish_arm(tables, item, d2d::rules::kReplenishDurability);   // 0x559ef4
            return;
        }
        if (armor) {
            item.flags |= 0x100u; item.durability = 0;
            settle_requirements(*game_data, actor->character);   // FUN_0055f850 -> FUN_0055dbc0
            d2d::rules::free_set_list(game_data->rules, actor->character.items, item);   // FUN_0055f850 -> FUN_00663cc0(.., 1, 1)
            cues.cue(d2d::rules::sound_ids::kCursorDurabilityBreak, now_ms, actor->player.x, actor->player.y);
            return;
        }
        const auto base = tables.item_base.find(item.code);
        if (base == tables.item_base.end() || !base->second.stackable) {
            item.durability = 0;
            cues.cue(d2d::rules::sound_ids::kCursorDurabilityBreak, now_ms, actor->player.x, actor->player.y);
            return;
        }
        // 0x55a040: a stack with a max (FUN_006295b0 above 0) queues the durability timer, whichever way it went.
        if (d2d::rules::stack_most(tables, item) > 0) d2d::rules::replenish_arm(tables, item, d2d::rules::kReplenishDurability);
        if (item.quantity < 2) { out_of_ammo(index); return; }
        --item.quantity;
        item.durability = d2d::rules::max_durability(item);
    }

// A landed hit's wear (FUN_0057d4f0 -> FUN_0057d3d0): the player's
// weapon when the player hits, one worn armour when the player is hit —
// picked by weight (0x732b90: head 3, torso 5, either arm 4, belt / feet
// / gloves 2) among the slots holding armour.
// The slot and weight draws (FUN_0045c3e0 twice, 0x57d48c / 0x57d497)
// and FUN_00559e30's % 100 (0x559e98) step the player's seed (+0x20).
auto Fight::wear_weapon(std::uint32_t now_ms) -> void {
        using namespace d2d::d2s;
        for (std::size_t i = 0; i < actor->character.items.size(); ++i)
            if (actor->character.items[i].location == item_location::kEquipped && (actor->character.items[i].slot == body_location::kRightArm || actor->character.items[i].slot == body_location::kLeftArm)
                && game_data->rules.item_info.contains(actor->character.items[i].code) && game_data->rules.item_info.at(actor->character.items[i].code).kind == 2) { wear(i, now_ms); return; }
    }

auto Fight::wear_armor(std::uint32_t now_ms) -> void {
        using namespace d2d::d2s;
        static constexpr std::array<std::pair<int, int>, 7> kSlots{ { { body_location::kHead, 3 }, { body_location::kTorso, 5 }, { body_location::kRightArm, 4 },
            { body_location::kLeftArm, 4 }, { body_location::kBelt, 2 }, { body_location::kFeet, 2 }, { body_location::kGloves, 2 } } };
        std::array<int, 7> worn{};
        int total = 0;
        for (std::size_t slot_index = 0; slot_index < kSlots.size(); ++slot_index) {
            worn[slot_index] = -1;
            for (std::size_t i = 0; i < actor->character.items.size(); ++i)
                if (const auto& item = actor->character.items[i]; item.location == item_location::kEquipped && item.slot == kSlots[slot_index].first && game_data->rules.item_info.contains(item.code)
                    && d2d::rules::type_is(game_data->rules, game_data->rules.item_info.at(item.code).type, "armo")) { worn[slot_index] = int(i); total += kSlots[slot_index].second; }
        }
        if (total <= 0) return;
        auto slot_index = std::size_t(actor->seed(int(kSlots.size())));
        int pick = actor->seed(total);
        for (;; slot_index = (slot_index + 1) % kSlots.size()) {
            if (worn[slot_index] < 0) continue;
            if (pick < kSlots[slot_index].second) { wear(std::size_t(worn[slot_index]), now_ms); return; }
            pick -= kSlots[slot_index].second;
        }
    }

// Impale's price (FUN_005daa40), at its start when the to-hit rolled there hits (FUN_005dab40): calc2 % of the time the weapon loses
// calc3 durability (stat 72); a throwing weapon (FUN_006289f0) one of
// its quantity (stat 70, FUN_0056c3f0) instead. The roll, `% 100` on the
// player's own seed (ESI +0x20, 0x5daa70 / 0x5daabc), comes only for a
// throwing weapon with some quantity or another with durability.

// At 0 durability the weapon breaks (FUN_0055f850).
auto Fight::impale_wear(const d2d::rules::Skill& skill, std::uint32_t now_ms) -> void {
        const int lvl = skill_level ? skill_level(skill.id) : 1;
        const auto env = calc_env();
        const int chance = d2d::rules::eval_calc(game_data->skills, skill.calc[1], env, skill.id, lvl);
        for (std::size_t i = 0; i < actor->character.items.size(); ++i)
            if (auto& item = actor->character.items[i]; item.location == d2d::d2s::item_location::kEquipped && (item.slot == d2d::d2s::body_location::kRightArm || item.slot == d2d::d2s::body_location::kLeftArm)
                && game_data->rules.item_info.contains(item.code) && game_data->rules.item_info.at(item.code).kind == 2) {
                const auto found = game_data->rules.item_base.find(item.code);
                const bool thrown = found != game_data->rules.item_base.end() && found->second.stackable;
                if (thrown ? item.quantity <= 0 : item.max_durability <= 0 || d2d::rules::indestructible(game_data->rules, item)) return;
                if (int(actor->seed.next() % 100) >= chance) return;
                if (thrown) {
                    const auto shot = d2d::rules::shot_spent(item.quantity, d2d::rules::max_durability(item));   // FUN_0056c310
                    item.quantity = shot.quantity;
                    d2d::rules::replenish_arm(game_data->rules, item, d2d::rules::kReplenishQuantity);   // FUN_0056c310 -> FUN_00558580
                    item.durability = shot.durability;                                                   // 0x56c39f
                    if (item.quantity <= 0) out_of_ammo(i);
                }
                else {
                    item.durability -= d2d::rules::eval_calc(game_data->skills, skill.calc[2], env, skill.id, lvl);
                    if (item.durability <= 0) {
                        d2d::rules::wield_leaves(game_data->rules, actor->character.items, item);
                        item.durability = 0; item.flags |= 0x100u;             // FUN_0055f850: it breaks
                        settle_requirements(*game_data, actor->character);
                        d2d::rules::free_set_list(game_data->rules, actor->character.items, item);   // FUN_0055f850 -> FUN_00663cc0(.., 1, 1)
                        cues.cue(d2d::rules::sound_ids::kCursorDurabilityBreak, now_ms, actor->player.x, actor->player.y);
                    }
                }
                return;
            }
    }

// The missile a skill fires, when d2d builds it: its srvmissile after
// its do (FUN_0056f7f0 with no srvdofunc: FUN_0056ecb0 / FUN_0056ee90
// -> FUN_0059fa30, from the caster toward the target; srvstfunc 4,
// FUN_005da8b0, only checks the ammo), or its srvmissilea from its do:
// 8 (a fan), 17 (Charged Bolt), 22 (a nova), 10 (Guided Arrow, Bone
// Spirit), 12 (Strafe), 26 (Chain Lightning), 28 (Meteor, Blizzard,
// Eruption), 24 (Fire Wall), 19 (Inferno, Arctic Blast), 73 (Blessed
// Hammer), 80 (Fist of the Heavens), 117 (Firestorm), 118 (Twister,
// Tornado), 123 (Volcano), 43 (Shock Web), 48 (Blade Fury). The row
// carries the skill's damage (Skill) or none (the weapon's at
// SrcDamage: Multiple Shot, Strafe); its hit functions: `burst`.
// `any_owner`: a trap's shot, whose row names the player's skill.
// Do 8 / 10 / 12 (FUN_005db410 0x5db51e..0x5db53d, FUN_005db6d0 0x5db74f..0x5db76b, FUN_005dba40 0x5dbb20..0x5dbb3f)
// take srvmissileb (+0x4a) when it's set and the caster's weapon class (FUN_00623c60: its ItemsTxt wclass through
// the map at 0x7446a0) isn't bow's 1: a crossbow's Multiple Shot and Strafe shoot bolts. tools/emu/bolt_pick.py runs
// do 8. The weapon is the player's: the merc casts none of them.
auto Fight::skill_missile(const d2d::rules::Skill& skill, bool any_owner ) const -> const GameData::MissileInfo* {
        static constexpr ServerDoFunction kDo[] = { ServerDoFunction::kMissileFan, ServerDoFunction::kScatteredBolts, ServerDoFunction::kNova, ServerDoFunction::kGuidedMissile,
            ServerDoFunction::kStrafe, ServerDoFunction::kChainLightning, ServerDoFunction::kMissileAtTarget, ServerDoFunction::kMissileWall,
            ServerDoFunction::kBreath, ServerDoFunction::kBlessedHammer, ServerDoFunction::kFistOfTheHeavens, ServerDoFunction::kFirestorm,
            ServerDoFunction::kWindMissile, ServerDoFunction::kVolcano, ServerDoFunction::kShockField, ServerDoFunction::kBladeFury,
            ServerDoFunction::kWarCry, ServerDoFunction::kGrimWard, ServerDoFunction::kBladeSentinel, ServerDoFunction::kWakeOfDestruction,
            ServerDoFunction::kMonsterBreath };
        static constexpr ServerStartFunction kSt[] = { ServerStartFunction::kNone, ServerStartFunction::kCheckAmmo, ServerStartFunction::kStrafe,
            ServerStartFunction::kCheckMana, ServerStartFunction::kBladeFury, ServerStartFunction::kTargetCorpse };
        if (skill.srvdofunc == ServerDoFunction::kAttack) return weapon_missile();
        const bool plain = (skill.srvstfunc == ServerStartFunction::kNone || skill.srvstfunc == ServerStartFunction::kCheckAmmo) && skill.srvdofunc == ServerDoFunction::kNone;
        const bool multi = std::ranges::contains(kSt, skill.srvstfunc) && std::ranges::contains(kDo, skill.srvdofunc);
        const bool by_weapon = skill.srvdofunc == ServerDoFunction::kMissileFan || skill.srvdofunc == ServerDoFunction::kGuidedMissile
                            || skill.srvdofunc == ServerDoFunction::kStrafe;
        const auto& name = plain ? skill.srvmissile
                         : by_weapon && !actor->player_combat.bow && !skill.srvmissileb.empty() ? skill.srvmissileb : skill.srvmissilea;
        if ((!plain && !multi) || name.empty()) return nullptr;
        const auto found = game_data->missiles.find(name);
        static constexpr int kHit[] = { 0, 1, 2, 3, 4, 7, 9, 10, 12, 13, 14, 17, 18, 20, 21, 22, 26, 29, 36, 37, 47, 48, 56 };
        if (found == game_data->missiles.end() || !std::ranges::contains(kHit, found->second.hit_func)) return nullptr;
        return any_owner || found->second.skill == skill.name || found->second.skill.empty() ? &found->second : nullptr;
    }

auto Fight::missile_skill(const d2d::rules::Skill& skill) const -> bool { return skill_missile(skill) != nullptr; }

// Casting one at (tx, ty): its mana, then its animation (A1 at the
// attack's speed for the bow skills, else SC with FCR); the missiles
// leave on the action frame (fire), which starts the skill's delay
// (+400, FUN_0056ef90: start_delay).

// A cast sequence (anim SQ, seqtrans SC: Lightning) holds SC for its
// steps (rules::cast_sequence_ticks), its action its event-1 step and each
// step's frame drawn (set_pmode).
auto Fight::cast_missile(int skill, float target_x, float target_y, std::uint32_t now_ms, std::optional<std::pair<float, float>> sight) -> bool {
        using namespace d2d::d2s;
        const auto* skill_row = game_data->skills.get(skill);
        if (skill_row && !dead() && channelled(*skill_row) && actor->pmode >= 0 && actor->swing_skill == skill
            && actor->channel == skill && now_ms < actor->burning)
            return breath_again(*skill_row, target_x, target_y, now_ms);
        if (!skill_row || dead() || actor->pmode >= 0 || (!missile_skill(*skill_row) && !spot_skill(*skill_row))) return false;
        // Throw is a spot skill: a held one (engage) whose last one's gone, or the weapons
        // swapped since the command, stops here (FUN_004610c0's status 2).
        if (ask(skill, now_ms) != skill) { actor->attack_mon = -1; return false; }
        // lineofsight, before the start function: from the named unit's spot (FUN_0056d2c0), else the point.
        const auto [sight_x, sight_y] = sight.value_or(std::pair{ target_x, target_y });
        if (!start_sight_open(*skill_row, sight_x, sight_y)) return false;
        const int lvl = cast_level(skill);
        // Telekinesis's and Dragon Flight's start (srvstfunc 12, FUN_005c9030): the unit it names at most aurarange
        // (+0x64) subtiles off, the squared distance between the two subtiles (FUN_006492a0) against the range
        // squared (a negative range too); farther, the start fails before its cost, and the click is spent.
        if (skill_row->srvstfunc == d2d::rules::ServerStartFunction::kUnitInReach && actor->attack_mon >= 0 && std::size_t(actor->attack_mon) < monsters.size()) {
            const auto& named = monsters[std::size_t(actor->attack_mon)].unit;
            const int across = named.x.subtile() - actor->player.x.subtile(), down = named.y.subtile() - actor->player.y.subtile();
            const int reach = calc(*skill_row, skill_row->aurarange, lvl);
            if (across * across + down * down > reach * reach) { actor->attack_mon = -1; return false; }
        }
        if (needs_ammo(*skill_row) && ammo_index() < 0) {
            // FUN_005da8b0 (srvstfunc 4): refused, and a spent stack in either hand (right first;
            // stackable, FUN_006289f0) goes as one run out (FUN_00580310), so the next has ammo.
            // Then FUN_00580380: a worn weapon (ItemTypes weap) with durability (FUN_00629930) worn
            // to 0 and not broken yet breaks (FUN_0055f850).
            for (const int slot : { body_location::kRightArm, body_location::kLeftArm }) {
                const auto& items = actor->character.items;
                const auto spent = std::ranges::find_if(items, [&](const Item& item) {
                    const auto base = game_data->rules.item_base.find(item.code);
                    return item.location == item_location::kEquipped && item.slot == slot && item.quantity < 1 && base != game_data->rules.item_base.end() && base->second.stackable;
                });
                if (spent != items.end() && !d2d::rules::broken(*spent)) out_of_ammo(std::size_t(spent - items.begin()));
            }
            for (auto& item : actor->character.items) {
                const auto base = game_data->rules.item_base.find(item.code);
                const auto info = game_data->rules.item_info.find(item.code);
                if (item.location != item_location::kEquipped || base == game_data->rules.item_base.end() || info == game_data->rules.item_info.end()
                    || !d2d::rules::type_is(game_data->rules, info->second.type, "weap") || base->second.no_durability || base->second.durability <= 0
                    || d2d::rules::max_durability(item) == 0 || d2d::rules::indestructible(game_data->rules, item) || item.durability > 0 || d2d::rules::broken(item))
                    continue;
                d2d::rules::wield_leaves(game_data->rules, actor->character.items, item);   // FUN_0055f850 -> FUN_0063d2b0
                item.flags |= 0x100u;
                settle_requirements(*game_data, actor->character);
                d2d::rules::free_set_list(game_data->rules, actor->character.items, item);   // FUN_0055f850 -> FUN_00663cc0(.., 1, 1)
                cues.cue(d2d::rules::sound_ids::kCursorDurabilityBreak, now_ms, actor->player.x, actor->player.y);
            }
            actor->attack_mon = -1;
            return false;
        }
        // Corpse / Poison Explosion's start (srvstfunc 17, LAB_005c31c0), Grim Ward's and Find Potion's (33, 0x5d80c0)
        // and Find Item's (34, 0x5d8760) refuse a cast with no corpse their test passes, before any cost.
        if ((skill_row->srvstfunc == d2d::rules::ServerStartFunction::kCorpseBlast || skill_row->srvstfunc == d2d::rules::ServerStartFunction::kTargetCorpse
             || skill_row->srvstfunc == d2d::rules::ServerStartFunction::kFindItem)
            && corpse_near(target_x, target_y, skill_row->srvstfunc) < 0) return false;
        // Leap's start (srvstfunc 40, FUN_005d9d50) asks FUN_005d9ce0 of the point as sent, before it's pulled back:
        // in the caster's room or its near list, not a town room (leap_point_open). A refusal fails the start, and
        // FUN_0056f640 returns before the cost (FUN_0056bfe0): nothing paid, no cast mode.
        if (skill_row->srvstfunc == d2d::rules::ServerStartFunction::kLeap && level
            && !leap_point_open(*game_data, *level, actor->player.x, actor->player.y, int(std::floor(target_x * 5)), int(std::floor(target_y * 5)),
                                skill_row->in_town, &spawning))
            return false;
        // Then its landing (FUN_005d9a10), held till it's down; none fails the start too, and the client says so (FUN_004c83c0).
        if (skill_row->srvstfunc == d2d::rules::ServerStartFunction::kLeap && level && !in_town(level)) {
            const auto spot = leap_spot(*skill_row, lvl, target_x, target_y);
            if (!spot) { impossible(now_ms); return false; }
            hold_landing(*spot);
        }
        owe(*skill_row, lvl);
        // Inferno's start (srvstfunc 11 -> FUN_005c8e30) with state 0xc off: the state's list for 20 frames
        // and the skill entry's +0x18 at 0, so its first do makes no flame (breath_do).
        if (skill_row->srvdofunc == ServerDoFunction::kBreath) { actor->burning = now_ms + 20 * 40; actor->channel_armed = false; }
        // Blade Fury's (srvstfunc 26 -> FUN_005d69d0): 21 frames, and its first do throws.
        if (skill_row->srvdofunc == ServerDoFunction::kBladeFury) { actor->burning = now_ms + 21 * 40; actor->blade_wait = 0; }
        actor->swing_skill = skill;
        actor->cast_player = -1;
        actor->cast_x = target_x; actor->cast_y = target_y;
        if (skill_row->srvstfunc == d2d::rules::ServerStartFunction::kCorpseBlast) actor->attack_mon = -1;   // its do takes the corpse at the point, not one still targeted
        turn_toward(target_x, target_y);
        // A spot skill whose anim is an attack sequence (Double Throw) runs it (start_sequence: the 30-point
        // rate, rules::sequence_sias) and its do on each event (player_modes). One whose sequence counts as a
        // cast (seqtrans SC: Lightning, Chain Lightning; FUN_006216e0) stays on the cast's FCR timing.
        const bool attack_sequence = skill_row->anim == "SQ" && skill_row->seqtrans != "SC";
        const int mode = attack_sequence && !skill_sequence().empty() ? kModeSQ : skill_row->anim == "A1" || skill_row->anim == "TH" || attack_sequence ? kModeA1 : kModeSC;
        set_pmode(mode, now_ms);
        if (attack_sequence) start_sequence(now_ms);
        actor->pstruck = false;
        return true;
    }

auto Fight::leap_spot(const d2d::rules::Skill& skill, int lvl, float x, float y) -> std::optional<std::pair<int, int>> {
        const int from_x = actor->player.x.subtile(), from_y = actor->player.y.subtile();
        Crowd around;
        crowd_around(around, actor->player.x, actor->player.y);
        return d2d::rules::leap_landing(from_x, from_y, int(std::floor(x * 5)), int(std::floor(y * 5)), calc(skill, skill.aurarange, lvl),
            [&](int at_x, int at_y) { return free_spot_near(*level, around, &actor->player, at_x, at_y, 2, 0x1c09); },
            [&](int at_x, int at_y) {
                return !d2d::rules::sight_blocked(from_x, from_y, 0, at_x, at_y, 0,
                                                  [this](int wall_x, int wall_y) { return level->blocked((float(wall_x) + 0.5f) / 5, (float(wall_y) + 0.5f) / 5, 0x804); });
            });
    }

// A skill missile of row `mi` from (x, y) toward (x + dx, y + dy) for
// `range` ticks (0 velocity: it stays put).
// FUN_0059f940's chance (skill_pierce + item_pierce) and whether either stat
// is set (FUN_005adf10 asks only then). A merc's come from its gear.
auto Fight::pierce_chance(bool for_merc) const -> int {
        using namespace d2d::d2s;
        if (!for_merc) return int(actor->psum[kSkillPierce] + actor->psum[kItemPierce]);
        const auto gear = merc_gear();
        return int(gear.sum[kSkillPierce] + gear.sum[kItemPierce]);
    }

auto Fight::pierce_armed(bool for_merc) const -> bool {
        using namespace d2d::d2s;
        if (!for_merc) return actor->psum[kSkillPierce] != 0 || actor->psum[kItemPierce] != 0;
        const auto gear = merc_gear();
        return gear.sum[kSkillPierce] != 0 || gear.sum[kItemPierce] != 0;
    }

// FUN_0059f940: a Pierce row's charges from the owner's skill_pierce + item_pierce,
// seeded by its stat 0x148. Chance 0 sets nothing (the count stays 0).
auto Fight::seed_pierce(Missile& missile, bool for_merc) -> void {
        if (!missile.info->pierce) return;
        const int chance = pierce_chance(for_merc);
        if (chance == 0) return;
        missile.pierce = d2d::rules::pierce_charges(chance, for_merc ? actor->merc_pierce_idx : actor->pierce_idx);
    }

auto Fight::launch(const GameData::MissileInfo& missile_info, const d2d::rules::Skill& skill, int lvl, float x, float y, float dx, float dy,
                    int range, std::uint32_t now_ms) -> Missile& {
        const float speed = missile_speed(missile_info, lvl), distance = std::max(std::hypot(dx, dy), 0.01f);
        Missile missile{ &missile_info, x, y, dx / distance * speed, dy / distance * speed, missile_facing(x, y, dx, dy), now_ms, now_ms + std::uint32_t(std::max(range, 1)) * 40, {} };
        missile.friendly = true; missile.caster = actor->id; missile.skill = skill.id; missile.level = lvl; missile.by_merc = casting_merc; missile.striker = casting_unit;
        missile.subtile_x = int(std::floor(x * 5)); missile.subtile_y = int(std::floor(y * 5));   // the subtile it starts in (the trail makers')
        // Every caller hands FUN_0059fa30 a target: the point it's sent at, unless the caller sets its own after.
        // Without one missile_fly takes the start plus (1, 1), straight down the screen.
        if (dx != 0 || dy != 0) missile.aim_at = std::pair{ x + dx, y + dy };
        if (actor->two_hands && !casting_merc && casting_unit < 0
            && std::ranges::contains(std::array{ ServerDoFunction::kThrow, ServerDoFunction::kLeftHandThrow, ServerDoFunction::kDoubleThrow }, skill.srvdofunc)) missile.hand = blow_hand_of(&skill);
        maker_way(missile);
        seed_pierce(missile, casting_merc);
        seed_made(missile);
        meteor_centre(missile, skill, calc(skill, skill.calc[0], lvl), lvl);
        pending.push_back(std::move(missile));
        return pending.back();
    }

auto Fight::seed_missiles(std::size_t from) -> void {
        for (std::size_t k = from; k < missiles.size(); ++k) seed_made(missiles[k]);
    }

// A town NPC's A1 at its action frame (FUN_005a7670 -> FUN_005a6d50: no skill set, so its MonStats MissA1,
// FUN_0063e6b0) through FUN_0056ecb0 with skill 0 at level MonsterSkillBonus + 1, as a monster's MissA1 (ai.cpp
// monster_update): Flavie's rogue1 (MonStats 266). It's hers (alignment 2: MonStats Align 1), so it strikes the
// monsters hostile to her (missiles_update), and a kill is no player's (Fight::killed with no credit: FUN_0057e7b0).
// Its blow carries her A1 damage at SrcDamage / 128 (0 on stock data: the row's own 1) as her stats make it.
// Her unit id stands apart from the monsters' (kNpcOwner + her index); her to-hit rolls on her unit seed (Npc::seed).
auto Fight::npc_shot(const Npc& npc, int npc_index, float x, float y, float to_x, float to_y, std::uint32_t now_ms) -> void {
        const auto& types = game_data->monsters.types;
        if (npc.hc_idx < 0 || std::size_t(npc.hc_idx) >= types.size()) return;
        const auto& type_info = types[std::size_t(npc.hc_idx)];
        const auto fired = type_info.miss_a1.empty() ? game_data->missiles.end() : game_data->missiles.find(type_info.miss_a1);
        if (fired == game_data->missiles.end()) return;
        const auto& missile_info = fired->second;
        const int lvl = d2d::rules::monster_skill_level(1, game_difficulty);
        d2d::rules::Rng scratch = npc.seed;                 // her stats were made with her: the roll here moves no seed
        const auto stats = d2d::rules::monster_stats(game_data->monsters, npc.hc_idx, game_difficulty, scratch);
        const float aim_x = to_x - x, aim_y = to_y - y, distance = std::max(std::hypot(aim_x, aim_y), 0.01f);
        const float speed = missile_speed(missile_info, lvl);
        auto& shot = missiles.emplace_back();
        shot.info = &missile_info; shot.x = x; shot.y = y; shot.velocity_x = aim_x / distance * speed; shot.velocity_y = aim_y / distance * speed;
        shot.dir = missile_facing(x, y, aim_x, aim_y); shot.born = now_ms; shot.dies = now_ms + std::uint32_t(missile_info.range) * 40;
        shot.level = lvl; shot.aim_at = { to_x, to_y }; shot.owner = kNpcOwner + npc_index;
        shot.owner_align = d2d::rules::unit_alignment(type_info.align);
        shot.src = monster_shot_stats(missile_info, stats, true, false, false, lvl);
        seed_missiles(missiles.size() - 1);
    }

// The record FUN_0064b860 makes as the missile is (FUN_0064ac60 puts it on): a row taking the weapon's
// damage (SrcDamage, +0x12d, over 0) rolls its crit on the caster's seed (0x64bad3) with the weapon's
// mastery; the row's +0x12e owner branch (0x64bd15, no mastery) isn't d2d's.
auto Fight::owner_seed(const Missile& missile) -> d2d::rules::Rng& {
        if (missile.by_merc && actor->merc) return actor->merc->seed;
        if (missile.striker >= 0)
            for (auto& pet : actor->pets)
                if (pet.monster.id == missile.striker) return pet.monster.seed;
        // An owner d2d no longer keeps (the merc's Fight::merc_turn, a revived pet's Fight::pets_turn,
        // both at their DT's end) still has its own seed in game.exe (missile_flight.hpp "an owner d2d
        // has dropped"): Missile::owner_unit_seed, stamped there, before the fight's own.
        if (missile.owner_unit_seed) return *missile.owner_unit_seed;
        return actor->seed;
    }

// FUN_0064b860 and FUN_005adf10 read the missile's owner unit's stats (FUN_00552fd0): the merc's, a Shadow's (its
// gear, shadow_gear_fighter, with its buffs), another pet's (its to-hit alone: no gear), the player's.
auto Fight::missile_owner_fighter(const Missile& missile) const -> d2d::rules::Fighter {
        if (missile.by_merc) return merc_fighter();
        if (const Pet* pet = missile_pet(missile))
            return pet->mirror ? shadow_fighter(*pet, shadow_gear_fighter(*pet, false)) : d2d::rules::simple_fighter(0, 0, pet->monster.stats.to_hit);
        return pet_made(missile) ? d2d::rules::simple_fighter(0, 0, 0)
             : missile.hand >= 0 && actor->two_hands ? actor->hand_combat[std::size_t(missile.hand)] : actor->player_combat;
    }

// A friendly missile a pet made (Missile::pet, or a Shadow's or trap's striker id). The attacker FUN_005ad730 hands on
// is whatever FUN_00552fd0 finds as it strikes: with the pet gone, none (its stat reads 0), never the player.
auto Fight::pet_made(const Missile& missile) -> bool {
        return missile.friendly && !missile.by_merc && (missile.pet >= 0 || missile.striker >= 0);
    }

auto Fight::missile_pet(const Missile& missile) const -> const Pet* {
        const int pet_id = missile.by_merc ? -1 : missile.pet >= 0 ? missile.pet : missile.striker;
        if (pet_id < 0) return nullptr;
        const auto pet = std::ranges::find_if(actor->pets, [&](const Pet& held) { return held.monster.id == pet_id; });
        return pet == actor->pets.end() ? nullptr : &*pet;
    }

auto Fight::seed_made(Missile& missile) -> void {
        if (!missile.seed && !missile.visual_only) missile.seed = d2d::rules::Rng{ spawning.game.next() };
        if (missile.crit || !missile.friendly || missile.visual_only || !missile.info || missile.info->src_damage <= 0) return;
        // Another summon's carries none of these stats: its draw still comes.
        const auto fighter = missile_owner_fighter(missile);
        missile.crit = d2d::rules::missile_crit(owner_seed(missile), fighter.critical, fighter.deadly, fighter.mastery_crit);
    }

auto Fight::strafe_reach(const d2d::rules::Skill& skill, int lvl) -> std::vector<int> {
        return foes_within(calc(skill, skill.aurarange, lvl));
    }

// FUN_0056bd10's walk with flags 3 (| 0xa783: enemies, a clear line, no town): the monsters within `radius` subtiles
// of the player, for ring_pick (Strafe's aurarange, Charge's 3).
auto Fight::foes_within(int radius) -> std::vector<int> {
        // FUN_0056bd10 walks through FUN_0056b7e0 (0x56bd65): whole subtiles off the charger's or archer's (area_reach),
        // none at a radius of 0 or less (0x56b80d).
        std::vector<int> nearby;
        if (radius <= 0) return nearby;
        const int origin_x = actor->player.x.subtile(), origin_y = actor->player.y.subtile();
        for (std::size_t i = 0; i < monsters.size(); ++i)
            if (monsters[i].targetable() && d2d::rules::area_reach(monsters[i].unit.x.subtile() - origin_x, monsters[i].unit.y.subtile() - origin_y, radius)
                && filter_takes(0xa783, monsters[i], actor->player.x, actor->player.y, monsters[i].align == 2))   // FUN_0056bd10's walk: flags 3 | 0xa783 (enemies, a clear line, no town)
                nearby.push_back(int(i));
        return nearby;
    }

// FUN_0056bd10's callback (0x56bcd0, rules::ring_pick) compares the units' ids (+0xc, unsigned), not where d2d
// keeps them: the ids go in and the pick comes back as its index.
auto Fight::pick_after(std::span<const int> found, int last) const -> int {   // 0x4c5eb0: the client's
        std::vector<int> ids;
        ids.reserve(found.size());
        for (const int index : found) ids.push_back(monsters[std::size_t(index)].id);
        const int last_id = last >= 0 && std::size_t(last) < monsters.size() ? monsters[std::size_t(last)].id : -1;
        const int picked = d2d::rules::ring_pick(ids, last_id);
        if (picked < 0) return -1;
        const auto where = std::ranges::find(ids, picked);
        return found[std::size_t(where - ids.begin())];
    }

// Strafe's next arrow (do 12, FUN_005dba40): at strafe_at, calc2 its damage %; then, with arrows
// left, the next target (FUN_0056bd10 within aurarange from this one), none ending the run.

// Do 12 (FUN_005dba40): the unit it keeps by id (FUN_00552f60), gone or dead the pick from it
// (FUN_0056bd10, aurarange, flags 3); none: no arrow. The arrow at it (faced, FUN_00620c10), one fewer;
// with some left the next pick from it is kept, and only then does the swing start over (FUN_0056e210).
auto Fight::strafe_shot(const d2d::rules::Skill& skill, std::uint32_t now_ms) -> void {   // 0x4f4a30: the client's
        if (actor->strafe_left <= 0) return;
        const int lvl = skill_level ? skill_level(skill.id) : 1;
        int target = actor->strafe_at;
        if (target < 0 || std::size_t(target) >= monsters.size() || !monsters[std::size_t(target)].alive()) target = pick_after(strafe_reach(skill, lvl), target);
        if (target < 0) { actor->strafe_left = 0; return; }
        const auto& missile_info = *skill_missile(skill);
        const float target_x = monsters[std::size_t(target)].unit.x, target_y = monsters[std::size_t(target)].unit.y;
        turn_toward(target_x, target_y);
        auto& arrow = launch(missile_info, skill, lvl, actor->player.x, actor->player.y, target_x - actor->player.x, target_y - actor->player.y, missile_info.range + missile_info.lev_range * lvl, now_ms);
        arrow.ed_pct = calc(skill, skill.calc[1], lvl);
        arrow.aim_at = std::pair{ target_x, target_y };                      // its flight's aim (FUN_0059fa30), as a cast arrow's
        if (--actor->strafe_left <= 0) return;
        actor->strafe_at = pick_after(strafe_reach(skill, lvl), target);
        if (actor->strafe_at < 0) actor->strafe_left = 0;
    }

auto Fight::calc(const d2d::rules::Skill& skill, const d2d::rules::Calc& calc_row, int lvl) -> int {
        return d2d::rules::eval_calc(game_data->skills, calc_row, calc_env(), skill.id, lvl);
    }

// The missiles leave the caster at their velocity for Range + LevRange x
// level ticks: one toward the cast point; do 8 (FUN_005db410) calc1 of
// them at subtiles a step apart across the line to it, calc3 in the
// middle (rules::missile_fan); do 17 (FUN_005c9300) calc1
// toward it, each wandering (FUN_005c9290); do 22 (FUN_005c9b50 ->
// FUN_0056d400) 64 all round, for Range + calc1 ticks.
// Do 10 (FUN_005db6d0: Guided Arrow, Bone Spirit): one at the monster
// clicked, which it seeks (missile do 7); calc1 is its damage %
// (stat 25 through the callback 0x5db6a0). Do 12 (FUN_005dba40,
// Strafe): st 8 (FUN_005dacd0) counts the monsters within aurarange
// and clamps that between min(calc3, calc1) and calc1; each do then
// shoots one at the next of them (FUN_0056bd10), calc2 its damage %.
// Do 26 (FUN_005ca1b0, Chain Lightning): one carrying calc1 hops. Do 28
// (FUN_005ca3e0 -> FUN_0056ede0: Meteor, Blizzard, Eruption): the row
// at the cast point. Do 24 (FUN_005c9ea0, Fire Wall): from the target
// two makers out across the line from the caster, and srvmissileb on
// it. Do 19 (FUN_005c8ca0, Inferno): a flame of calc1 ticks per frame
// while the cast lasts.
// The nova aims at rules::kNovaRing (0x6e1288 / 0x6e1388).
// Strafe's arrows: one a do, the swing starting over between them (strafe_shot, restart_swing).
auto Fight::fire(const d2d::rules::Skill& skill, std::uint32_t now_ms, const Caster& caster) -> void {
        const auto& missile_info = *skill_missile(skill);
        int lvl = caster.level;
        if (skill.srvdofunc == ServerDoFunction::kAttack && !caster.merc && !caster.pet) static_cast<void>(weapon_missile(&lvl));   // a magic or exploding arrow at its stat's level
        casting_merc = caster.merc; casting_unit = caster.unit_id;
        struct Reset { bool& flag; int& unit; ~Reset() { flag = false; unit = -1; } } reset{ casting_merc, casting_unit };
        const int calc1 = calc(skill, skill.calc[0], lvl);
        const auto shared = std::make_shared<std::vector<int>>();
        const float dx = caster.to_x - caster.x, dy = caster.to_y - caster.y;
        const int range = missile_info.range + missile_info.lev_range * lvl;
        const int target = caster.target >= 0 && monsters[std::size_t(caster.target)].alive() ? caster.target : -1;
        auto send = [&](float ddx, float ddy, int reach) -> Missile& {
            auto& missile = launch(missile_info, skill, lvl, caster.x, caster.y, ddx, ddy, reach, now_ms);
            missile.target_x = caster.to_x; missile.target_y = caster.to_y;                    // where it was sent (Molten Boulder's roll)
            missile.aim_at = { caster.x + ddx, caster.y + ddy };                         // its flight's aim (FUN_0059fa30)
            return missile;
        };
        if (skill.srvdofunc == ServerDoFunction::kMissileFan) {
            // The client's own do 17 (FUN_004f4610, its step FUN_004c5390 then FUN_004c53d0) sends the same fan.
            // FUN_005db410: calc1 of them across the line from the caster's subtile to the point's, calc3 in the
            // middle (rules::missile_fan), each aimed at its subtile's centre.
            // A side one's flag 0x10000 (Multiple Shot's) skips the shooter's domissiledamage events in game.exe
            // (0x59fe8d -> hit flag 0x80 -> 0x57c7bd). calc2's activation delay isn't modelled.
            const int from_x = int(std::floor(caster.x * 5)), from_y = int(std::floor(caster.y * 5));
            for (const auto& shot : d2d::rules::missile_fan(from_x, from_y, int(std::floor(caster.to_x * 5)), int(std::floor(caster.to_y * 5)), calc1,
                                                            calc(skill, skill.calc[2], lvl))) {
                const float aim_x = (float(shot.x) + 0.5f) / 5, aim_y = (float(shot.y) + 0.5f) / 5;
                // One at the caster's own subtile: FUN_0059fa30 aims it a subtile on (+1, +1), as missile_fly does;
                // it needs a direction to launch.
                const bool own = shot.x == from_x && shot.y == from_y;
                auto& missile = send(own ? 0.2f : aim_x - caster.x, own ? 0.2f : aim_y - caster.y, range);
                missile.aim_at = std::pair{ aim_x, aim_y };
                missile.target_id = fan_side_event_tag(shot.side);
            }
        } else if (skill.srvdofunc == ServerDoFunction::kScatteredBolts) {
            // Each wandering (FUN_005c9290); the client's own do 23 (FUN_004e2f40, the callback FUN_004e2ed0) too.
            for (int k = 0; k < std::max(calc1, 1); ++k) send(dx, dy, range).bolt = k;
        } else if (skill.srvdofunc == ServerDoFunction::kNova || skill.srvdofunc == ServerDoFunction::kWarCry) {
            // A war cry (do 68, FUN_005d83e0): the nova of its missile (range
            // its row's), then its state on the caster (FUN_005d8290). The client's own ring: do 25 (FUN_004e34e0 -> FUN_004c70d0).
            // A nova's calc1 is added to the velocity, not the range (do 22, FUN_005c9b50 -> FUN_0056d400's velocity,
            // FUN_00663270 + calc1: Howl's; tools/emu/release_missiles.py).
            const int faster = skill.srvdofunc == ServerDoFunction::kNova ? calc1 : 0;
            const float speed = missile_speed(d2d::rules::missile_velocity(missile_info.vel + faster, missile_info.vel_lev, lvl));
            for (int k = 0; k < 64; ++k) {
                const auto [aim_x, aim_y] = d2d::rules::kNovaRing[std::size_t(k)];
                auto& shot = send(float(aim_x), float(aim_y), missile_info.range + missile_info.lev_range * lvl);
                const float length = std::hypot(float(aim_x), float(aim_y));
                shot.velocity_x = float(aim_x) / length * speed;
                shot.velocity_y = float(aim_y) / length * speed;
                // FUN_0056d400 passes an explicit target offset in subtiles.
                shot.aim_at = { (std::floor(caster.x * 5) + float(aim_x) + 0.5f) / 5,
                            (std::floor(caster.y * 5) + float(aim_y) + 0.5f) / 5 };
                shot.struck = shared;
            }
            if (skill.srvdofunc == ServerDoFunction::kWarCry && !skill.aurastate.empty()) {
                start_state(skill, lvl, now_ms);   // its allies as the nova reaches them (missile_tick)
            }
        } else if (skill.srvdofunc == ServerDoFunction::kGuidedMissile) {
            // Do 10 (FUN_005db6d0; the client's own do 18, FUN_004f47b0): at its unit; with none, flags 0x420, its range the frames to the point
            // (flag 0x400, FUN_0056ee90: FUN_006417f0's subtile distance, at least 1, << 16 over velocity << 4),
            // and nothing to seek (do 7 steers only at a unit).
            // Named at the cast, its unit is the target yet though it died before the do: the corpse is still a unit (FUN_00553540).
            const int named = caster.target >= 0 && !monsters[std::size_t(caster.target)].gone ? caster.target : -1;
            int reach = range;
            const bool at_player = named < 0 && caster.target_player >= 0;
            if (named < 0 && !at_player) {
                const int velocity = d2d::rules::missile_velocity(missile_info.vel, missile_info.vel_lev, lvl);
                const int apart = std::max(d2d::rules::ai_distance(int(std::floor(caster.to_x * 5)) - int(std::floor(caster.x * 5)), int(std::floor(caster.to_y * 5)) - int(std::floor(caster.y * 5))), 1);
                if (velocity > 0) reach = std::max(int((std::int64_t(apart) << 16) / (std::int64_t(velocity) << 4)), 1);
            }
            auto& missile = send(dx, dy, reach);
            missile.target = named; missile.ed_pct = calc1;
            if (at_player) missile.hunted = caster.target_player;
            else if (named < 0) missile.guide = Missile::Guide::kToPoint;
        } else if (skill.srvdofunc == ServerDoFunction::kStrafe) {
            // St 8 (FUN_005dacd0): the clicked unit, else FUN_0056bd10's pick from -1 within aurarange; as many
            // arrows as monsters there, held between min(calc3, calc1) and calc1.
            const auto nearby = strafe_reach(skill, lvl);   // 0x4c5e30: the client's
            const int high = calc1, low = std::min(calc(skill, skill.calc[2], lvl), high);
            actor->strafe_left = std::clamp(int(nearby.size()), low, high);   // 0x4f4170: the client's
            actor->strafe_at = target >= 0 ? target : pick_after(nearby, -1);
            strafe_shot(skill, now_ms);                         // the first on this action frame, the rest each restart's
        } else if (skill.srvdofunc == ServerDoFunction::kChainLightning) {
            send(dx, dy, range).hops = calc1;                             // the client's own do 27 (FUN_004e3720) too
        } else if (skill.srvdofunc == ServerDoFunction::kMissileAtTarget) {
            launch(missile_info, skill, lvl, caster.to_x, caster.to_y, 0, 0, range, now_ms);   // the client's own do 28 (FUN_004e3910) too
        } else if (skill.srvdofunc == ServerDoFunction::kMissileWall) {
            const float around_x = target >= 0 ? monsters[std::size_t(target)].unit.x : caster.to_x;
            const float around_y = target >= 0 ? monsters[std::size_t(target)].unit.y : caster.to_y;
            // FUN_005c9ea0 (the client's own do 26, FUN_004e3590) in subtiles: each maker starts on the point and aims at the point plus
            // (-(caster y - point y), caster x - point x), the other at the point minus that.
            const int point_x = int(std::floor(around_x * 5)), point_y = int(std::floor(around_y * 5));
            const int across_x = point_y - int(std::floor(caster.y * 5)), across_y = int(std::floor(caster.x * 5)) - point_x;
            for (const int side : { 1, -1 }) {
                const float aim_x = (float(point_x + side * across_x) + 0.5f) / 5, aim_y = (float(point_y + side * across_y) + 0.5f) / 5;
                const float start_x = (float(point_x) + 0.5f) / 5, start_y = (float(point_y) + 0.5f) / 5;
                launch(missile_info, skill, lvl, start_x, start_y, aim_x - start_x, aim_y - start_y, range, now_ms).aim_at = std::pair{ aim_x, aim_y };
            }
            if (const auto found = game_data->missiles.find(skill.srvmissileb); found != game_data->missiles.end())
                launch(found->second, skill, lvl, around_x, around_y, 0, 0, found->second.range + found->second.lev_range * lvl, now_ms);
        } else if (skill.srvdofunc == ServerDoFunction::kBreath || skill.srvdofunc == ServerDoFunction::kBladeFury) {
            if (caster.merc || caster.pet) send(dx, dy, range);            // one a cast: the channel is the player's (missile_tick)
            else {
                actor->channel = skill.id;
                if (skill.srvdofunc == ServerDoFunction::kBreath) breath_do(skill, now_ms);   // the action frame's do
                else static_cast<void>(blade_do(skill, now_ms));                              // paid as the cast's (settle_cast)
            }
        } else if (skill.srvdofunc == ServerDoFunction::kBlessedHammer) {                      // Blessed Hammer (FUN_005d0040; the client's own do 35, FUN_004c95e0): path 14, a spiral out
            // Its path ignores the aim; a click on the caster aims one subtile on each axis (FUN_0059fa30's
            // target = start moves + (1, 1)), so it still has a speed and flies. The aim still sets path flag 1
            // (the room follows it, missile.follow) as game.exe's does: FUN_00648cf0(path, 0xe) keeps bits 0..7
            // and type 0xe's set-up (FUN_00649760 -> FUN_0067a140) doesn't run FUN_006492f0 again.
            const bool on_caster = dx == 0 && dy == 0;
            auto& missile = send(on_caster ? 0.2f : dx, on_caster ? 0.2f : dy, range);
            missile.route = d2d::rules::hammer_route(level->world_x * 5 + int(std::floor(missile.x * 5)), level->world_y * 5 + int(std::floor(missile.y * 5)));
            // FUN_006461d0: the caster's state 0x2a (Concentration), its damagepercent x Param1 / 8. The unit
            // holds one list per state: each aura's put (FUN_005cedc0 -> FUN_0056e970) fails under a higher
            // stored level and only extends an equal one, so of two sources the higher level's stands.
            if (!caster.merc && !caster.pet) missile.influence = concentration_share(caster.x, caster.y, skill.par[0]);
        } else if (skill.srvdofunc == ServerDoFunction::kFistOfTheHeavens) {                      // Fist of the Heavens (FUN_005d0670; the client's own do 36, FUN_004c96d0): on the target
            // FUN_005d0670 saves both unit type and id. For type 0 keep the
            // hero id in target_id, separate from the monster index.
            if (caster.target_player >= 0) {
                auto* player = hero_of(caster.target_player);
                if (!player || !may_strike(*player)) return;
                launch(missile_info, skill, lvl, player->player.x, player->player.y, 0, 0, range, now_ms).target_id = player->id;
                if (const int overlay = game_data->overlay_row(skill.srvoverlay); overlay >= 0) d2d::rules::add_one_shot(player->one_shots, overlay, now_ms);
                return;
            }
            if (target < 0) return;
            auto& target_monster = monsters[std::size_t(target)];
            launch(missile_info, skill, lvl, target_monster.unit.x, target_monster.unit.y, 0, 0, range, now_ms).target = target;
            // Its srvoverlay (+0x4e, handofgod) on the target when the row is in Overlay.txt (0x5d0734..0x5d0752,
            // FUN_00621e40): a one-shot.
            if (const int overlay = game_data->overlay_row(skill.srvoverlay); overlay >= 0) d2d::rules::add_one_shot(target_monster.one_shots, overlay, now_ms);
        } else if (skill.srvdofunc == ServerDoFunction::kFirestorm || skill.srvdofunc == ServerDoFunction::kWindMissile) {
            // Firestorm (FUN_005c7160): one straight at the point (FUN_0056ecb0), then calc1 - 1; Twister / Tornado
            // (FUN_005c72f0 -> FUN_005c7040, param_7 0): calc1. Each of those wanders as Charged Bolt's (the create
            // callback FUN_005c9290: path type 10 on {target x + its index, 666}), its index from 0.
            const bool firestorm = skill.srvdofunc == ServerDoFunction::kFirestorm;
            // The client's own (cltdo 67..69: FUN_004f1850, FUN_004f18f0, FUN_004f1990 -> FUN_004f16f0) send the same:
            // Firestorm's makers and Tornado at 0x200, Twister at 0x100 (FUN_00621780).
            const int rate = skill.clt_do_func == 67 || skill.clt_do_func == 69 ? 0x200 : skill.clt_do_func == 68 ? 0x100 : 0;
            if (calc1 > 0 && firestorm) send(dx, dy, range).anim_rate = rate;
            for (int k = 0; k < calc1 - (firestorm ? 1 : 0); ++k) {
                auto& wanderer = send(dx, dy, range);
                wanderer.bolt = k;
                wanderer.anim_rate = rate;
            }
        } else if (skill.srvdofunc == ServerDoFunction::kBladeSentinel) {                      // Blade Sentinel (FUN_005d6020): its bladecreeper
            blade_sentinel(skill, lvl, caster.x, caster.y, caster.to_x, caster.to_y, int(actor->character.stats.get(d2d::d2s::kLevel)), now_ms);
        } else if (skill.srvdofunc == ServerDoFunction::kGrimWard) {
            // Grim Ward (FUN_005d89b0; the client's own FUN_004c7f50): the corpse, used up, becomes the totem: its
            // start row by the corpse's size, on the free spot nearest it.
            const int used = corpse_near(caster.to_x, caster.to_y, skill.srvstfunc);
            if (used < 0 || !level) return;
            auto& corpse = monsters[std::size_t(used)];
            const auto& type_info = game_data->monsters.types[std::size_t(corpse.type)];
            const auto& row = type_info.large ? skill.srvmissilec : type_info.small ? skill.srvmissileb : skill.srvmissilea;
            const auto found = game_data->missiles.find(row);
            const Crowd nobody;
            const auto spot = free_spot_near(*level, frame_crowd ? *frame_crowd : nobody, nullptr,
                                             int(std::floor(corpse.unit.x * 5)), int(std::floor(corpse.unit.y * 5)), 2, 0x1000);
            if (found == game_data->missiles.end() || !spot) return;
            launch(found->second, skill, lvl, (float(spot->first) + 0.5f) / 5, (float(spot->second) + 0.5f) / 5, 0, 0, found->second.range, now_ms);
            corpse.corpse_used = true;
        } else if (skill.srvdofunc == ServerDoFunction::kVolcano) {                     // Volcano (FUN_005c8080): at the target point
            // rand(0x100) on the caster's seed (0x5c8100) as its data +0x28, the seed of its throws.
            const auto throws = std::uint32_t(caster_seed(caster)(0x100));
            launch(missile_info, skill, lvl, caster.to_x, caster.to_y, 0, 0, range, now_ms).data = throws;
            lay_sight(skill.clt_missile_abc[0], lvl, caster.to_x, caster.to_y, now_ms);   // the client's (prg 91, FUN_004f1f20): the fire over it
        } else if (skill.srvdofunc == ServerDoFunction::kShockField) {                      // Shock Web (FUN_005d5d70 -> FUN_005d5bf0): scattered round the target
            // The client's own do 5 (FUN_004f2340, its count FUN_004f2260 -> FUN_004c7700) scatters the same.
            // FUN_005d5d70: the count is prgcalc1 (FUN_005d3da0, skill +0x38), none sent at 0 or less (0x5d5dcf); the
            // radius aurarangecalc (+0x64, 0x5d5ddb) as it is. FUN_005d5bf0 with the caster as the unit (EDX = EDI):
            // its seed set to {target x, 666}, then rules::scatter_targets' draws and its 2-subtile test from the
            // caster's subtile; each sent at its spot's centre.
            if (const int count = calc(skill, skill.prgcalc[0], lvl); count > 0) {
                const std::pair from{ int(std::floor(caster.x * 5)), int(std::floor(caster.y * 5)) };
                const std::pair aimed{ int(std::floor(caster.to_x * 5)), int(std::floor(caster.to_y * 5)) };
                for (const auto& [spot_x, spot_y] : d2d::rules::scatter_targets(caster_seed(caster), from, aimed, count, calc(skill, skill.aurarange, lvl))) {
                    const float to_x = (float(spot_x) + 0.5f) / 5 - caster.x, to_y = (float(spot_y) + 0.5f) / 5 - caster.y;
                    auto& web = send(to_x, to_y, range);
                    if (level) lob(*level, web);
                }
            }
        } else {
            // 0x4c5470: the client's, to the clicked spot.
            // 0x4e3a30: the client's Frozen Orb.
            auto& sent = send(dx, dy, range);
            if (skill.lob && level) lob(*level, sent);
        }
    }

// Once a frame for the player's skill missiles (their pSrvDoFunc):
// 7 (FUN_005ae780) turns a guided one to its target on its frames
// left's multiples of Param1, 4..24 off; 6 (FUN_005ae680, Fire Wall's maker) and 23 (FUN_005af790,
// Firestorm) leave SubMissile1 at their subtile on a frame they entered
// a new one (FUN_006505c0); 10 / 25 (FUN_005aea60 / FUN_005af880 -> FUN_005a9820:
// Blizzard, Eruption) every calc2 frames drop SubMissile1 at a random
// point -(calc1 - 1)..(calc1 - 2) subtiles from it on each axis; 5
// (FUN_005ae520: the flames of Fire Wall, Meteor, Blaze) burns whoever
// stands in its footprint (standing_struck) every frame, CollideKill 0. Hit function 14 (FUN_005aabb0,
// Meteor) goes off where the row's Range ends: the skill's damage on
// everything within sHitPar1 (else aurarange) subtiles, then
// HitSubMissile1 at the 18 offsets of 0x6e2550 / 0x6e2598 (every
// sHitPar2th; FUN_005aaa90), each burning Param3 + Param4 x (level - 1)
// 256ths a frame (FUN_004cc7c0).
// Also Strafe's queued arrows and Inferno's flames.
// A guided one cast at nothing (do 10) flies to the point and looks for a unit there (guide_arrives).
// The acting player's own shots this frame: Strafe's arrows due, a
// channelled skill's (Inferno, Blade Fury).
// 0x5aa180: 8's test: Blaze's flames pass their own caster.
auto Fight::player_shots(std::uint32_t now_ms) -> void {
        const int frame = int(now_ms / 40);
        if (frame == actor->last_frame) return;
        actor->last_frame = frame;
        if (actor->channel >= 0) {
            const auto* skill = game_data->skills.get(actor->channel);
            if (!skill || (actor->pmode != kModeSC && !attack_mode(actor->pmode)) || actor->swing_skill != actor->channel) actor->channel = -1;   // Inferno's sequence plays as SQ (an attack mode)
            else {
                if (now_ms >= actor->burning) actor->channel = -1;                          // the state's list is over: the rest of the sequence plays out
                else if (skill->srvdofunc == ServerDoFunction::kBreath) breath_do(*skill, now_ms);   // the do FUN_00553c70 filed a tick on
                else if (!can_pay(*skill)) actor->channel = -1;                              // no do, and none filed after it
                else if (blade_do(*skill, now_ms)) pay(*skill, cast_level(skill->id));
            }
        }
    }

// The do table's slot 19 is FUN_005c9640: with a srvmissilea (+0x48) inside Missiles.txt it runs FUN_005c8ca0
// on that row, else it returns 0 and does nothing (d2d reaches breath_do only through skill_missile's row).
// Inferno's and Arctic Blast's do (srvdofunc 19, FUN_005c8ca0): a flame of calc1 frames (flags 0x8020) at
// the target point once the skill entry's +0x18 is set; the first do after a fresh start only sets it. A
// player's then files the next do a tick on (FUN_00553c70(game, unit, 1): the mode's start, so its end
// too, one tick later, its events filed again from there; tools/emu run: the do's marker a tick on, the
// end event pushed with it), so the cast stands on its do frame and flames each tick. The re-filed do
// has no end of its own: the server start's list (FUN_005c8e30, state 0xc, 6 frames a renewal) ends
// through LAB_005c8bf0, which turns the state off and sets unit flag 0x40 (+0xc4); the mode's action
// (FUN_00580460, modes 7, 8, 10..16 and 18) then skips the do runner (FUN_0056fc50 at 0x5804e2) for an
// event 1 / 2 with that flag set (0x5804c2), so no do re-files it and the sequence's frames after the
// do play out. d2d: the dos stop once Hero::burning runs out (player_shots).
auto Fight::breath_do(const d2d::rules::Skill& skill, std::uint32_t now_ms) -> void {
        actor->last_frame = int(now_ms / 40);          // this tick's do: no second one from player_shots
        actor->player.mode_ms += 40;                   // FUN_00553c70(.., 1)
        actor->pmode_until += 40;
        if (!std::exchange(actor->channel_armed, true)) return;
        const int lvl = skill_level ? skill_level(skill.id) : 1;
        const auto& missile_info = *skill_missile(skill);
        const int frames = std::max(calc(skill, skill.calc[0], lvl), 1);
        auto& flame = launch(missile_info, skill, lvl, actor->player.x, actor->player.y, actor->cast_x - actor->player.x, actor->cast_y - actor->player.y, frames, now_ms);
        // The client's (cltdo 24, FUN_004e3330 -> FUN_004e31c0): cltmissileb's look on the caster's rand(2), its
        // animation run once over its frames (FUN_004e3170).
        if (const auto other = game_data->missiles.find(skill.clt_missile_abc[1]); other != game_data->missiles.end() && actor->player.client_seed(2) != 0)
            flame.look = &other->second;
        flame.anim_rate = missile_info.anim_len * 256 / frames;
    }

// Blade Fury's do (srvdofunc 48, FUN_005d68a0): past the wait it throws a blade and waits prgcalc1 - 1 frames more (a
// blade in five), costing its mana only then (usemanaondo); while the state is on the mode stands a tick on
// (FUN_00553c70(1)), so it comes again next tick, as Inferno's.
auto Fight::blade_do(const d2d::rules::Skill& skill, std::uint32_t now_ms) -> bool {
        const int frame = int(now_ms / 40);
        actor->last_frame = frame;
        if (now_ms < actor->burning) { actor->player.mode_ms += 40; actor->pmode_until += 40; }
        const int lvl = skill_level ? skill_level(skill.id) : 1, wait = calc(skill, skill.prgcalc[0], lvl);
        if (wait < 2 || frame <= actor->blade_wait) return false;
        const auto& missile_info = *skill_missile(skill);
        launch(missile_info, skill, lvl, actor->player.x, actor->player.y, actor->cast_x - actor->player.x, actor->cast_y - actor->player.y, missile_info.range, now_ms);
        actor->blade_wait = frame + wait - 1;
        return true;
    }

// A held Inferno's next cast while its state is on (C->S 0x0c / 0x0f): from SQ the server's mode switch
// takes it while a mode-end event is queued (FUN_0057edd0), as a channel always has one. Its start
// (FUN_0056f640 -> srvstfunc 11 FUN_005c8fa0 -> FUN_005c8e30) finds the state's list: the list 6 frames
// on (FUN_006260b0, event 0xc), the do run at once (0x5c8f84); then the cost (d2d_skills_mana_cost,
// 0x56f72b). A cast the ask refuses (no mana) sends nothing: the channel runs on till the list ends.
auto Fight::breath_again(const d2d::rules::Skill& skill, float target_x, float target_y, std::uint32_t now_ms) -> bool {
        if (ask(skill.id, now_ms) != skill.id) return false;
        if (skill.srvdofunc == ServerDoFunction::kBladeFury) {     // FUN_005d69d0: 7 frames on, its do at once when it's due
            actor->cast_x = target_x; actor->cast_y = target_y;
            turn_toward(target_x, target_y);
            actor->burning = now_ms + 7 * 40;
            actor->pstruck = true;
            if (blade_do(skill, now_ms)) pay(skill, cast_level(skill.id));
            return true;
        }
        if (skill.clt_st_func == 15) inferno_client_start(skill, now_ms);   // the client's start: the list on, 7 frames
        actor->cast_x = target_x; actor->cast_y = target_y;
        turn_toward(target_x, target_y);
        actor->burning = now_ms + 6 * 40;
        actor->pstruck = true;                         // the do has run: the action frame's won't again
        actor->player.mode_ms += 40;                   // the start's own FUN_00553c70(.., 1) (0x5c8f4c), then the do's
        actor->pmode_until += 40;
        breath_do(skill, now_ms);
        pay(skill, cast_level(skill.id));
        return true;
    }

// Holy Bolt's party heal (hit 7, FUN_005a9fb0): TargetAlly (FUN_00554d20, the same party: local
// co-op's one) on another player its flight crossed this frame (a player is size 2, FUN_00620510),
// sHitPar1 set: calc1 whole points in 256ths plus a draw below (calc2 - calc1) x 256 on the
// missile's seed, capped at max life, and the row's ProgOverlay on it. True: the bolt ends there
// (it returns 1) and strikes nothing. Asked in the flight's collision, before the monsters.
auto Fight::bolt_heals_ally(Missile& missile, std::uint32_t now_ms) -> bool {
        using namespace d2d::d2s;
        const auto* skill = game_data->skills.get(missile.skill);
        if (!skill || !missile.info || missile.info->hit_func != 7 || !skill->target_ally || missile.info->hit_par1 == 0 || missile.by_merc || heroes.size() < 2) return false;
        for (Hero* ally : heroes) {
            if (ally->id == missile.caster || ally->character.stats.values[kLife] <= 0 || !missile_struck(*level, missile, ally->player.x, ally->player.y, 2)) continue;
            const int low_points = calc(*skill, skill->calc[0], missile.level), high_points = calc(*skill, skill->calc[1], missile.level);
            const int amount = (missile.seed ? (*missile.seed)((high_points << 8) - (low_points << 8)) : 0) + (low_points << 8);
            auto& life = ally->character.stats.values[kLife];
            if (amount > 0) life = std::min(life + amount, ally->character.stats.values[kMaxLife]);
            if (const int overlay = game_data->overlay_row(missile.info->prog_overlay); overlay > 0) d2d::rules::add_one_shot(ally->one_shots, overlay, now_ms);
            return true;
        }
        return false;
    }

// Hit 50 (FUN_005ac800, Poison Creeper's trail): it strikes (2) but for its last sHitPar1 frames (0).
static bool vine_wilts(const Missile& missile, std::uint32_t now_ms) {
        if (!missile.info || missile.info->hit_func != 50) return false;
        const int flown = int(now_ms - missile.born) / 40 - 1, total = int(missile.dies - missile.born) / 40;
        return flown >= total - missile.info->hit_par1;
    }

// Re-aimed at its subtile plus its way (FUN_00648ad0, FUN_00649970).
static void aim_way(Missile& missile) {
        const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
        missile.retarget = std::pair{ (float(at_x + missile.way_x) + 0.5f) / 5, (float(at_y + missile.way_y) + 0.5f) / 5 };
        const float speed = std::hypot(missile.velocity_x, missile.velocity_y), length = std::max(std::hypot(float(missile.way_x), float(missile.way_y)), 0.01f);
        missile.velocity_x = float(missile.way_x) / length * speed; missile.velocity_y = float(missile.way_y) / length * speed;
        missile.dir = missile_facing(missile.x, missile.y, missile.velocity_x, missile.velocity_y);
    }

// The point reached with no unit struck (FUN_005aa650 -> FUN_005aa5b0, the client's FUN_004ccbe0 -> FUN_004ccb50): of
// the foes within Param2 of it the lowest id (FUN_0056bd10 from -1) becomes its target, else it flies on the way it was
// sent; either with its whole Range again, once (FUN_005aa460, the client's FUN_004cca00).
auto Fight::guide_arrives(Missile& missile, std::uint32_t now_ms) -> void {
        const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
        std::vector<int> about;
        for (std::size_t i = 0; i < monsters.size(); ++i)
            if (monsters[i].targetable() && d2d::rules::area_reach(monsters[i].unit.x.subtile() - at_x, monsters[i].unit.y.subtile() - at_y, missile.info->param2)
                && filter_takes(0xa783, monsters[i], actor->player.x, actor->player.y, monsters[i].align == 2)) about.push_back(int(i));
        missile.target = pick_after(about, -1);
        missile.guide = missile.target >= 0 ? Missile::Guide::kFound : Missile::Guide::kOnward;
        missile.dies = now_ms + std::uint32_t(missile.info->range + missile.info->lev_range * (missile.level - 1)) * 40;
        if (missile.target < 0) return;
        const auto& found = monsters[std::size_t(missile.target)].unit;
        const float speed = std::hypot(missile.velocity_x, missile.velocity_y), dx = found.x - missile.x, dy = found.y - missile.y, distance = std::max(std::hypot(dx, dy), 0.01f);
        missile.velocity_x = dx / distance * speed; missile.velocity_y = dy / distance * speed;
        missile.dir = missile_facing(missile.x, missile.y, dx, dy);
        missile.retarget = std::pair{ found.x, found.y };
    }

// FUN_005ae520 -> FUN_005ae1f0: update standing burners, including
// LAB_005a8850 -> FUN_005a8730's unit and hostility filter.
auto Fight::missile_tick(std::uint32_t now_ms) -> void {
        const int frame = int(now_ms / 40);
        if (frame == missile_frame) return;
        missile_frame = frame;
        // The player's side's are seeded as made (launch); a visual-only one takes none: some are
        // the server's (the Cairn Stones', seeded where made), others the client's (do 55's clouds, the ice).
        // A monster's are seeded as its think returns (Fight::world); here only what neither seeded.
        seed_missiles(0);
        std::vector<Missile> client_made;                   // the client's shards, after the walk (it holds references)
        for (std::size_t k = 0; k < missiles.size(); ++k) {
            auto& missile = missiles[k];
            // A shrine's potion (AlwaysExplode): its hit function where the Range runs out, as a skill missile's below.
            if (missile.friendly && missile.row && !missile.row_cloud && missile.frame < 0 && now_ms + 40 >= missile.dies) {
                if (Hero* caster = hero_of(missile.caster)) act_as(*caster);
                shrine_potion_burst(missiles[k], now_ms);
                continue;
            }
            if (!missile.friendly || missile.skill < 0 || !missile.info) continue;   // the player's side's (a monster's carries its skill too)
            if (Hero* caster = hero_of(missile.caster)) act_as(*caster);              // its caster's skills, credit and leech
            merc_blow = casting_merc = missile.by_merc;                              // a merc's burst kills and fires as the merc's
            const auto* skill = game_data->skills.get(missile.skill);
            if (!skill) continue;
            // The dos below count FUN_0064a3b0's frames passed (Range less those left, FUN_005ae1f0 taking one after
            // the do): 0 on a missile's first run, which here is at age 1.
            const int age = int(now_ms - missile.born) / 40, passed = age - 1;
            const auto& missile_info = *missile.info;
            // A war cry's nova reaching an ally (hit 18, FUN_005ab0b0: FUN_00554de0)
            // gives it the state too, the caster's auralen and level
            // (FUN_005d8290, aurastats FUN_005c6cc0): the merc, the pets.
            if (missile_info.hit_func == 18 && skill->srvdofunc == ServerDoFunction::kWarCry && !skill->aurastate.empty()) {
                const auto reached = [&](const Monster& ally) {
                    return ally.type >= 0 && missile_struck(*level, missile, ally.unit.x, ally.unit.y, game_data->monsters.types[std::size_t(ally.type)].size);
                };
                const int len = calc(*skill, skill->auralen, missile.level);
                const std::uint32_t until = len > 0 ? now_ms + std::uint32_t(len) * 40 : ~0u;
                if (actor->merc && actor->merc->mode != "DT" && reached(*actor->merc)) {
                    const int before = merc_max_life();
                    actor->merc_cry = { skill->id, missile.level, until };
                    actor->merc->hit_points += std::max(merc_max_life() - before, 0);
                }
                for (auto& pet : actor->pets)
                    if (pet.monster.alive() && reached(pet.monster)) {
                        std::erase_if(pet.buffs, [&](const SelfState& buff) { return buff.skill == skill->id; });
                        pet.buffs.push_back({ skill->id, missile.level, until });
                        pet_buffs(pet);
                    }
            }
            // The recycler delays (missile do 29 / 33, FUN_005afd70 / FUN_005afec0): on their Param1th
            // frame (+0x38: 45) the owner, alive, under its max life (29) or mana (33) in whole points, takes
            // MulDiv(max, calc1, 100) of its skill at the missile's level (0x5afe5f), up to the max, then the
            // row's ProgOverlay (+0x36: steallife / stealmana) on the owner (FUN_00621e40).
            if ((missile_info.srv_do == 29 || missile_info.srv_do == 33) && passed == missile_info.param1 && !missile.healed && !dead()) {
                missile.healed = true;
                using namespace d2d::d2s;
                const bool life = missile_info.srv_do == 29;
                auto& value = actor->character.stats.values[life ? kLife : kMana];
                const int most = int(actor->character.stats.values[life ? kMaxLife : kMaxMana] >> 8), now_whole = int(value >> 8);
                if (now_whole < most) {
                    value = std::int64_t(std::min(now_whole + d2d::rules::mul_div(most, calc(*skill, skill->calc[0], missile.level), 100), most)) << 8;
                    if (const int overlay = game_data->overlay_row(missile_info.prog_overlay); overlay > 0) d2d::rules::add_one_shot(actor->one_shots, overlay, now_ms);
                }
            }
            // 7 (FUN_005ae780, Guided Arrow / Bone Spirit): rules::guided_frame, at its target's FUN_006416d0
            // distance (the missile's Size 1 halves to 0); when it ends, the server half goes and the drawn half flies on.
            if (missile_info.srv_do == 7) {
                const Monster* monster = missile.target >= 0 && std::size_t(missile.target) < monsters.size() ? &monsters[std::size_t(missile.target)] : nullptr;
                const Hero* hunted = missile.hunted >= 0 ? hero_of(missile.hunted) : nullptr;
                const UnitState* target = monster ? &monster->unit : hunted ? &hunted->player : nullptr;
                const bool foe = monster ? monster->alive() : hunted && may_strike(*hunted);
                const int size = hunted ? 2 : monster && monster->type >= 0 ? game_data->monsters.types[std::size_t(monster->type)].size : 0;
                const int apart = target ? d2d::rules::unit_range(int(std::floor(target->x * 5)) - int(std::floor(missile.x * 5)),
                                                                  int(std::floor(target->y * 5)) - int(std::floor(missile.y * 5)), 0, size) : 0;
                // Made on frame N, game.exe first runs it on N + 1 with all its frames left; d2d's first run is at age 1.
                const int frames_left = int(missile.dies - missile.born) / 40 - age + 1;
                const bool owner_alive = missile.by_merc ? actor->merc && actor->merc->alive() : !dead();
                const auto guided = d2d::rules::guided_frame(owner_alive, d2d::rules::level_ids::is_town(level->id), foe, missile_info.param1, frames_left, apart);
                if (guided == d2d::rules::GuidedFrame::ends) { missile.visual_only = true; continue; }
                if (missile.guide == Missile::Guide::kToPoint && now_ms + 40 >= missile.dies) { guide_arrives(missile, now_ms); continue; }
                if (guided == d2d::rules::GuidedFrame::turns) {
                    const float speed = std::hypot(missile.velocity_x, missile.velocity_y), dx = target->x - missile.x, dy = target->y - missile.y, distance = std::max(std::hypot(dx, dy), 0.01f);
                    missile.velocity_x = dx / distance * speed; missile.velocity_y = dy / distance * speed; missile.dir = missile_facing(missile.x, missile.y, dx, dy);
                    missile.retarget = std::pair{ target->x, target->y };
                }
            }
            const auto sub = missile_info.sub.empty() ? game_data->missiles.end() : game_data->missiles.find(missile_info.sub);
            // 6 (FUN_005ae680, Fire Wall's maker) and 23 (FUN_005af790, Firestorm): SubMissile1 at its own
            // subtile, only on a frame its path entered a new one (FUN_006505c0: path +0x34 & 8).
            const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
            const bool new_subtile = at_x != missile.subtile_x || at_y != missile.subtile_y;
            if ((missile_info.srv_do == 6 || missile_info.srv_do == 23) && sub != game_data->missiles.end() && new_subtile) {
                missile.subtile_x = at_x; missile.subtile_y = at_y;
                const int life = missile_info.srv_do == 6 ? sub->second.range + sub->second.lev_range * missile.level : sub->second.range;
                auto& fire = launch(sub->second, *skill, missile.level, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0, 0, life, now_ms);
                if (level) fire_look(*level, missile, fire);
            }
            // 2 (FUN_005ae400, Poison Javelin's; the client's own do 3 through FUN_004ce050): on a frame its path entered a new subtile (FUN_005a9720:
            // FUN_006505c0), SubMissile1 standing there (create flags 5) at the missile's skill and level, for
            // its Range + LevRange x level frames; when the row's SrvCalc1 (FUN_0064b7c0) is over 0 (create
            // flag 8) and the sub has SubLoop, (SubStop - SubStart) x (level x 2 - 2) more (FUN_0059fa30: its
            // [0xd], the calc at 0x5a9770, then level x 2 - 2 at 0x5a97fd). Then it strikes as do 1.
            if (missile_info.srv_do == 2 && sub != game_data->missiles.end() && new_subtile) {
                missile.subtile_x = at_x; missile.subtile_y = at_y;
                const int over = missile_info.srv_calc.empty() ? 0 : calc(*skill, missile_info.srv_calc, missile.level);
                const int loops = over > 0 ? sub->second.loop_frames(missile.level * 2 - 2) : 0;
                launch(sub->second, *skill, missile.level, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0, 0,
                       sub->second.range + sub->second.lev_range * missile.level + loops, now_ms);
            }
            // 26 (FUN_005af980, the vines; the client's own do 49, FUN_004d5ba0 -> FUN_004ced20): every Param1 frames (at least 1) SubMissile1 at its subtile
            // (FUN_0056ede0), at its level; a sub row naming a Skill carries that skill (Plague Poppy's trail).
            if (missile_info.srv_do == 26 && sub != game_data->missiles.end() && passed % std::max(missile_info.param1, 1) == 0) {
                const auto* trail_skill = skill_named(sub->second.skill);
                launch(sub->second, trail_skill ? *trail_skill : *skill, missile.level, (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0, 0,
                       sub->second.range + sub->second.lev_range * missile.level, now_ms);
            }
            if (missile_info.clt_do == 13 && !missile_info.clt_sub_rows.empty() && level) {
                // The client's calcs: FUN_00646ca0(owner, ...) hands the owner (FUN_004639d0, 0x4d3fb0) to the calc,
                // so a rand() in one steps the caster's client seed (as hurricane_debris's), never the game's.
                auto client_env = calc_env();
                client_env.rng = &actor->player.client_seed;
                const auto client_calc = [&](const d2d::rules::Calc& calc_row) {
                    return d2d::rules::eval_calc(game_data->skills, calc_row, client_env, skill->id, missile.level);
                };
                const int radius = client_calc(skill->calc[0]);    // calc1 (+0x138) first, 0x4d3fce
                const int every = client_calc(skill->calc[1]);     // then calc2 (+0x13c), 0x4d3fe6
                if (auto shard = client_shard(*level, missile, radius, every, passed, now_ms))
                    client_made.push_back(std::move(*shard));
            }
            // 17 (FUN_005af240, the Cairn Stones' missile 288): while its frames left are under Range - Param1 and over
            // Param1, FUN_005a9820 every Param2 frames passed: SubMissile1 (cairnstonessky) standing at a point
            // -(Param3 - 1)..(Param3 - 2) subtiles off on each axis, drawn as Blizzard's below, its owner the missile's
            // and its skill and level too; none where the point's mask 5 is set (FUN_0064cb30).
            if (missile_info.srv_do == 17 && sub != game_data->missiles.end() && level) {
                const int left = missile_info.range - passed;
                if (passed >= 0 && left < missile_info.range - missile_info.param1 && left > missile_info.param1
                    && missile_info.param2 > 0 && passed % missile_info.param2 == 0) {
                    const int reach = missile_info.param3 - 1;
                    auto& drop = missile.seed.emplace(std::uint32_t(level->world_x * 5 + at_x + passed));
                    const int to_x = at_x + int(drop(2 * reach)) - reach;
                    const int to_y = at_y + int(drop(2 * reach)) - reach;
                    const float spot_x = (float(to_x) + 0.5f) / 5, spot_y = (float(to_y) + 0.5f) / 5;
                    if (!level->blocked(spot_x, spot_y, 5))
                        launch(sub->second, *skill, missile.level, spot_x, spot_y, 0, 0, sub->second.range, now_ms);
                }
            }
            if ((missile_info.srv_do == 10 || missile_info.srv_do == 25) && sub != game_data->missiles.end()) {
                const int every = std::max(calc(*skill, skill->calc[1], missile.level), 1), radius = std::max(calc(*skill, skill->calc[0], missile.level), 1);
                // FUN_005a9820: rand(2r) - r with r = radius - 1 on each axis, x first: -r..r-1 subtiles,
                // on the missile's seed set to {its subtile x + the frames passed, 666} (FUN_0045adf0 + FUN_0064a3b0, 0x5a9877).
                // No missile where the spot's room word has a bit of the mask (FUN_0064cb30): do 10 asks 5 (0x5aeb39),
                // do 25 0x45 (0x5af957).
                if (passed % every == 0) {
                    const int reach = radius - 1;
                    auto& drop = missile.seed.emplace(std::uint32_t(level->world_x * 5 + int(std::floor(missile.x * 5)) + passed));
                    const float offset_x = float(int(drop(2 * reach)) - reach) / 5, offset_y = float(int(drop(2 * reach)) - reach) / 5;
                    const float spot_x = missile.x + offset_x, spot_y = missile.y + offset_y;
                    if (!level->blocked(spot_x, spot_y, missile_info.srv_do == 10 ? 0x05 : 0x45)) {
                        auto& dropped = launch(sub->second, *skill, missile.level, spot_x, spot_y, 0, 0, sub->second.range, now_ms);
                        dropped.unseen = missile_info.clt_do == 13;    // Blizzard's aren't ClientSend: client_shard's are seen
                        // The client's do 48 (FUN_004d59e0, Eruption's): the crack, facing anywhere, and its smoke.
                        if (missile_info.clt_do == 48 && missile_info.clt_sub2_info) {
                            const auto facing = [&] { return client_unit_seed(*level, room_of(*level, spot_x, spot_y))(64); };
                            dropped.dir = facing();
                            Missile smoke = missile_from(dropped, *missile_info.clt_sub2_info, spot_x, spot_y, 0, 0, now_ms);
                            smoke.visual_only = true;
                            smoke.dir = facing();
                            client_made.push_back(std::move(smoke));
                        }
                    }
                }
            }
            if (missile_info.srv_do == 5) {
                // A row with no Skill (Meteor's, Immolation Arrow's fire) burns its own element with its synergy.
                const auto* hurts_by = damage_skill(missile);
                const auto damage = missile.fixed >= 0 ? d2d::rules::MissileDamage{ .etype = 0, .elo = missile.fixed, .ehi = missile.fixed }
                                  : !hurts_by ? row_damage(missile_info, missile.level, calc_env(), missile.skill)
                                              : d2d::rules::missile_damage(game_data->skills, *hurts_by, calc_env(), missile.level);
                // Each flame its own (FUN_005ae1f0 -> FUN_00641cb0): the first unit its footprint finds, then
                // FUN_005adf10 on it and no other this frame; overlapping flames each burn (no list across
                // missiles: FUN_0064a470 is the missile's own last unit, for LastCollide rows, none of these).
                // A room's units run newest first (its list's head, FUN_0064c2c0). FUN_00641cb0
                // walks the missile's room and near list in order and stops at the first callback hit.
                std::vector<int> rooms;
                std::vector<d2d::rules::RoomUnit> units;
                if (level) {
                    for (const auto& [room_level, near_room] : near_rooms(*game_data, *level, missile.x, missile.y))
                        if (room_level == level) rooms.push_back(near_room);
                    restamp();
                    units.reserve(monsters.size());
                    for (const auto& monster : monsters)
                        units.push_back({ room_of(*level, monster.unit.x, monster.unit.y),
                                          monster.targetable() && (missile_info.collide_friend || !d2d::rules::friends(2, monster.align))
                                              && !(missile_info.next_hit && now_ms <= monster.just_hit_until)
                                              && standing_struck(missile, monster.unit.x, monster.unit.y,
                                                                 game_data->monsters.types[std::size_t(monster.type)].size),
                                          monster.unit.room_stamp });
                }
                // LAB_005a8850 -> FUN_005a8730: CollideType 3/8 accepts a targetable player or monster
                // hostile to the owner (or any side with CollideFriend). Every stock do-5 row has
                // CollideFriend clear; not one in state 0x56 when the row has NextHit (+0x188; no burner row
                // does); no burner row is LastCollide, so no last unit is passed by. The first accepted footprint
                // in FUN_00641cb0's walk burns.
                if (const auto order = d2d::rules::room_order(units, rooms); !order.empty())
                    burn(std::size_t(order.front()), damage, now_ms, missile);
            }
            // 13 (FUN_005aeda0, Bone Wall's maker): while it has pieces left and the first piece
            // (FUN_00552f60 on its id) stands, one at its own subtile on a frame it entered a new one
            // (path +0x34 & 8), at the skill's level; its flight stops at a wall (CollideType 8).
            if (missile_info.srv_do == 13 && missile.hops > 0) {
                const bool first_stands = std::ranges::any_of(actor->pets, [&](const auto& pet) { return pet.monster.id == missile.target_id && pet.monster.alive(); });
                if (new_subtile && first_stands) {
                    missile.subtile_x = at_x; missile.subtile_y = at_y;
                    if (const int type = game_data->monsters.row(skill->summon); type >= 0) {
                        summon_one(*skill, type, missile.level, calc_env(), (float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, now_ms);
                        --missile.hops;
                    }
                }
            }
            // The Range runs out: the hit function goes off with no unit.
            if (now_ms + 40 >= missile.dies && missile.frame < 0 && std::ranges::contains(kNoUnitHit, missile_info.hit_func)) burst(missile, now_ms);
            // 15 (FUN_005af030, Frozen Orb; the client's own do 19, FUN_004d46d0): every Param1 frames SubMissile1
            // toward direction `turn` of 64 (0x6e2b78 / 0x6e2a78), turning
            // Param2 on.
            if (missile_info.srv_do == 15 && sub != game_data->missiles.end() && passed % std::max(missile_info.param1, 1) == 0) {
                const auto [aim_x, aim_y] = d2d::rules::kNovaRing[std::size_t(missile.turn & 63)];
                launch(sub->second, *skill, missile.level, missile.x, missile.y, float(aim_x), float(aim_y), sub->second.range, now_ms).aim_at
                    = offset_target(missile.x, missile.y, aim_x, aim_y);   // FUN_0059fa30 flag 2, from the orb
                missile.turn += missile_info.param2;
            }
            // 14 (Grim Ward's totem): every Param1 frames the monsters within
            // aurarange of it run for auralen frames.
            // 14 (FUN_005aef70, Grim Ward's totem): every Param1 frames skill
            // srvdofunc Param2 (FUN_0056d810: 30, the curse) at the missile's
            // skill and level, the missile its caster and its spot the point
            // (FUN_0056d2c0, no target unit): Terror round it, aurarangecalc
            // wide, auralencalc / AiCurseDivisor long, the AI swap with it.
            if (missile_info.srv_do == 14 && passed % std::max(missile_info.param1, 1) == 0 && missile_info.param2 == int(ServerDoFunction::kCurse)) {
                auto curse = *skill;
                curse.srvdofunc = ServerDoFunction::kCurse;
                spot(curse, now_ms, Caster{ .x = missile.x, .y = missile.y, .level = missile.level, .to_x = missile.x, .to_y = missile.y });
            }
            // 20 (FUN_005af540, Blade Sentinel's blade; the client's own do 43, FUN_004d3070): on its rider's subtile (FUN_005a99e0) with 10 frames
            // left (FUN_0064a330) while the rider stands (FUN_005541b0: alive, not in DT / DD); else it ends.
            if (missile_info.srv_do == 20 && missile.rider >= 0) {
                const auto rider = std::ranges::find(actor->pets, missile.rider, [](const Pet& pet) { return pet.monster.id; });
                if (rider == actor->pets.end() || !rider->monster.alive() || rider->monster.mode == "DT" || rider->monster.mode == "DD") missile.dies = now_ms;
                else {
                    const int ride_x = int(std::floor(rider->monster.unit.x * 5)), ride_y = int(std::floor(rider->monster.unit.y * 5));
                    missile.x = (float(ride_x) + 0.5f) / 5; missile.y = (float(ride_y) + 0.5f) / 5;
                    if (missile.launched) {                               // FUN_00650910 moves its path there
                        missile.flight.x = (std::uint32_t(level->world_x * 5 + ride_x) << 16) + 0x8000;
                        missile.flight.y = (std::uint32_t(level->world_y * 5 + ride_y) << 16) + 0x8000;
                    }
                    missile.dies = now_ms + 10 * 40;
                }
            }
            if (missile_info.srv_do == 30 && missile.infected != -1) rabies_plague(missile, *skill, age, now_ms);
            // 31 (FUN_005b01f0, Wake of Fire's maker; the client's own do 52, FUN_004d5f80): on a new subtile two
            // SubMissile1 from it, sent its way (across the line to its target) and the other way (flag 2).
            if (missile_info.srv_do == 31 && sub != game_data->missiles.end() && new_subtile) {
                missile.subtile_x = at_x; missile.subtile_y = at_y;
                for (const int side : { 1, -1 }) {
                    const auto aim = offset_target(missile.x, missile.y, side * missile.way_x, side * missile.way_y);
                    const bool still = missile.way_x == 0 && missile.way_y == 0;      // its own subtile: FUN_0059fa30 aims a subtile on
                    launch(sub->second, *skill, missile.level, missile.x, missile.y, still ? 0.2f : aim.first - missile.x, still ? 0.2f : aim.second - missile.y,
                           sub->second.range + sub->second.lev_range * missile.level, now_ms).aim_at = aim;
                }
            }
            // 35 (FUN_005b0640, Royal Strike's chaos ice; the client's own do 58): every Param1 frames its way swerves
            // and it's re-aimed at its subtile plus that. Its first run is at age 0, as 16's.
            // 0x4d63e0: the client's.
            if (missile_info.srv_do == 35 && (age - 1) % std::max(missile_info.param1, 1) == 0) {
                d2d::rules::Rng turn{ missile.way_seed };
                std::tie(missile.way_x, missile.way_y) = d2d::rules::swerved_way({ missile.way_x, missile.way_y }, turn);
                missile.way_seed = turn.low;
                aim_way(missile);
            }
            // 16 (FUN_005af170, the Frozen Orb's last ring; the client's own do 20, FUN_004d47f0): under age Param1,
            // every Param2 frames its way (data +0x28 / +0x2c) turns an eighth and it's re-aimed at its subtile plus that.
            // game.exe's first run is at age 0, d2d's at 1 (do 7's note above).
            if (missile_info.srv_do == 16 && age - 1 < missile_info.param1 && (age - 1) % std::max(missile_info.param2, 1) == 0) {
                std::tie(missile.way_x, missile.way_y) = d2d::rules::curled_way(missile.way_x, missile.way_y);
                aim_way(missile);
            }
            // 27 (FUN_005afa30, Tornado): every Param1 (else calc4) frames its
            // damage within Param2 (else aurarange) subtiles.
            if (missile_info.srv_do == 27 && passed % std::max(missile_info.param1 > 0 ? missile_info.param1 : calc(*skill, skill->calc[3], missile.level), 1) == 0)
                area(missile, missile.x, missile.y, missile_info.param2 > 0 ? missile_info.param2 : std::max(calc(*skill, skill->aurarange, missile.level), 1), now_ms);
            // 28 (FUN_005afb80, Volcano; the client's own do 50, FUN_004d5c10): every Param1 (else calc4) frames
            // SubMissile1 thrown at a point within Param2 (else aurarange),
            // between frames Param3 and Param4 (both out) passed: FUN_0064a3b0 is its
            // range (+0xe) less the frames left (+0x10, ticked down by FUN_005ae1f0).
            if (missile_info.srv_do == 28 && sub != game_data->missiles.end() && passed > missile_info.param3 && passed < missile_info.param4
                && passed % std::max(missile_info.param1 > 0 ? missile_info.param1 : calc(*skill, skill->calc[3], missile.level), 1) == 0) {
                const int radius = std::max(missile_info.param2 > 0 ? missile_info.param2 : calc(*skill, skill->aurarange, missile.level), 1);
                // Its seed set to {data +0x28, 666} (0x5afcb7), rand(2r + 1) - r on each axis, x first; the low word
                // kept as the next throw's (FUN_0064a710).
                auto& thrown = missile.seed.emplace();
                const auto [throw_x, throw_y] = d2d::rules::volcano_throw(thrown, missile.data, radius);
                const float offset_x = float(throw_x) / 5, offset_y = float(throw_y) / 5;
                auto& rock = launch(sub->second, *skill, missile.level, missile.x, missile.y, offset_x, offset_y, sub->second.range, now_ms);
                if (level) lob(*level, rock, missile_info.clt_params[4] != 0 ? missile_info.clt_params[4] : kLobHeight);
            }
        }
        merc_blow = casting_merc = false;
        std::ranges::move(client_made, std::back_inserter(missiles));
    }

// An element in 256ths a frame on monster i (a burner's): less its
// resistance, gathered until whole points come off (no hit recovery:
// its record has result flag 1 alone). `soft`: pSrvDmgFunc 3's roll gave
// it 0x4000 (FUN_0057cee0's monster branch: the last command 0x13,
// FUN_005734c0, and the mods' event 4, FUN_005a43a0: Lightning
// Enchanted's bolts); without it a burn sets off neither.
// FUN_005adf10: the record first (0x5ae150, FUN_005a89a0 -> FUN_005a8910 on the missile, ESI), then
// FUN_005adcd0 -> FUN_005ad730, whose damage function makes the soft hit (FUN_005ad220).
auto Fight::burn(std::size_t monster_index, const d2d::rules::MissileDamage& damage, std::uint32_t now_ms, Missile& missile) -> void {
        auto& own = missile_seed(missile, spawning.game);
        const int low = std::min(damage.elo, damage.ehi), high = std::max(damage.elo, damage.ehi);
        const int roll = low > 0 ? low + own(high - low) : 0;
        const bool soft = soft_hit(missile, spawning.game);
        burn_roll(monster_index, damage.ehi > 0 ? damage.etype : -1, roll, now_ms, soft);
    }

auto Fight::burn_roll(std::size_t monster_index, int etype, int roll, std::uint32_t now_ms, bool soft) -> void {
        static constexpr int kRes[5] = { 2, 3, 4, 5, 1 };
        if (etype < 0 || etype > 4) return;
        auto& monster = monsters[monster_index];
        const auto target = target_of(monster_index);
        int res = target.res[std::size_t(kRes[etype])];
        if (etype < 4 && res < 100) res = std::max(res - pierce()[std::size_t(etype)], -100);
        monster.dot_acc += double(d2d::rules::resisted(roll, res)) / 256;
        if (soft) { monster.left_mode = "hit"; monster.struck_event = monster.struck_event || monster.mode != "GH"; }   // event 4 tests mode 3 at the hit
        const int whole = int(monster.dot_acc);
        if (whole <= 0) return;
        monster.dot_acc -= whole;
        monster.hit_points -= whole;                                    // a burn's own drop sets off no event 4 (flag 1 alone)
        monster.aware = true;
        if (!monster.alive()) { set_mode(*game_data, monster, "DT", now_ms); killed(monster_index, now_ms, true, KillRecord::other); }   // the missile's record, no hit flag 0x20
    }

auto Fight::pierce() const -> std::array<int, 4> { return { int(actor->psum[d2d::d2s::kPassiveFirePierce]), int(actor->psum[d2d::d2s::kPassiveLightningPierce]), int(actor->psum[d2d::d2s::kPassiveColdPierce]), int(actor->psum[d2d::d2s::kPassivePoisonPierce]) }; }

// FUN_005ad730 hands FUN_0057c6c0 / FUN_0057cee0 the missile's owner (FUN_00552fd0, EDX 0x5ad8bc / 0x5ad8cb) as the
// attacker, whose stats 333..336 FUN_0057be00 takes off the resistance: the unit that made it, a pet's shot its pet.
auto Fight::missile_pierce(const Missile& missile) const -> std::array<int, 4> {
        using namespace d2d::d2s;
        const auto pierce_of = [](const d2d::rules::StatSum& sum) {
            return std::array<int, 4>{ int(sum[kPassiveFirePierce]), int(sum[kPassiveLightningPierce]), int(sum[kPassiveColdPierce]), int(sum[kPassivePoisonPierce]) };
        };
        if (missile.by_merc) return pierce_of(merc_gear().sum);
        const Pet* pet = missile_pet(missile);
        if (!pet) return pet_made(missile) ? std::array<int, 4>{} : pierce();
        return pet->mirror ? pierce_of(worn_gear(pet->gear, pet->monster.stats.level).sum) : std::array<int, 4>{};
    }

// A skill's missile reaching monster i (FUN_0064b860's record): with a
// weapon share (the skill's SrcDam, or a row with no Skill its
// SrcDamage) the weapon's blow at that share; only a ToHit row rolls
// the attack rating (FUN_005adf10 0x5ae04c); then the skill's damage (missile_blow). With no unit it goes off at a wall or
// where its Range runs out too (burst, kNoUnitHit).

// True: it's spent — a CollideKill missile is, unless it may pierce
// (Missiles.txt Pierce) and stat 328's chance lets it fly on. Hit
// function 1 (FUN_005a9a70) explodes instead: every monster within
// sHitPar1 subtiles (else the skill's calc1) of the missile takes the
// skill's damage (FUN_0056bad0 -> FUN_0056b7e0: squared subtile
// distance against the radius squared). A row with no Skill takes its
// own damage (FUN_0064b860: Fight::row_damage), its physical columns
// and DmgSymPerCalc (FUN_0064af20 / FUN_0064aff0) with its element and
// EDmgSymPerCalc.
auto Fight::skill_missile_hits(Missile& missile, std::size_t monster_index, std::uint32_t now_ms) -> bool {
        const auto* skill = game_data->skills.get(missile.skill);
        if (!skill || !missile.info) return true;
        const auto& missile_info = *missile.info;
        if (missile_info.srv_do == 5) return false;                    // a burner: missile_tick's
        // 30 (rabiesplague): owned by the unit it rides (FUN_005c7ce0), its record empty (no Skill, no damage
        // columns, SrcDamage 0: FUN_0064b860's plain branch), so its touch gives nothing.
        if (missile_info.srv_do == 30) return false;
        // Hit function 10 (FUN_005aa650): a guided one passes by all but its target, dead or gone too.
        if (missile_info.hit_func == 10 && (missile.guide == Missile::Guide::kToPoint || missile.hunted >= 0
                                            || (missile.target >= 0 && missile.target != int(monster_index)))) return false;
        // 36 (FUN_005abf70: Fire Blast, Shock Web in the air), 14 / 22 / 29 /
        // 48 (Meteor, Fist of the Heavens, Frozen Orb, Molten Boulder rising)
        // pass over units and act where they come down.
        if (missile_info.hit_func == 36 || missile_info.hit_func == 14 || missile_info.hit_func == 22 || missile_info.hit_func == 29 || missile_info.hit_func == 48) return false;
        // 7 (FUN_005a9fb0: Holy Bolt, the Fist's bolts): sHitPar1 (+0x4c) non-zero
        // and an owner, then TargetPet (flag bit 0x19, FUN_005542c0) or
        // TargetAlly (bit 0x1a, FUN_00554d20). TargetPet is a monster whose
        // owner is that player: here, one of the caster's pets. TargetAlly
        // needs the same party (FUN_00540710 is -1 with no party, and that
        // fails), so a solo caster is not healed; another player is
        // (missile_tick: players aren't among the monsters here). The amount is calc1 whole
        // points (skill +0x138) in 256ths plus a draw below (calc2 - calc1)
        // x 256 (FUN_00646ca0, FUN_0045c3e0), capped at max life. At 0 or
        // less, FUN_005a8910 of missile stats 0x16 and 0x15; those stats are
        // not on the missile, so that roll is 0. Returns 1: it ends and does
        // not strike. The draw is on the missile's seed (+0x20, 0x5aa0a6).
        // Healed, whatever the amount, it gets the row's ProgOverlay (+0x36,
        // over 0) as a one-shot (FUN_00621e40): Holy Bolt's healing.
        if (missile_info.hit_func == 7) {
            const bool players_bolt = missile.friendly && !missile.by_merc;
            const int struck_id = monsters[monster_index].id;
            const bool owned_pet = players_bolt && struck_id >= 0 && skill->target_pet && std::ranges::any_of(actor->pets, [&](const Pet& pet) {
                return pet.monster.alive() && pet.monster.id == struck_id;
            });
            if (missile_info.hit_par1 != 0 && owned_pet) {
                const int low_points = calc(*skill, skill->calc[0], missile.level);
                const int high_points = calc(*skill, skill->calc[1], missile.level);
                const int span = (high_points << 8) - (low_points << 8);
                const int amount = (missile.seed ? (*missile.seed)(span) : 0) + (low_points << 8);
                const int overlay = game_data->overlay_row(missile_info.prog_overlay);
                const auto mend = [&](Monster& monster, int added) {
                    if (overlay > 0) d2d::rules::add_one_shot(monster.one_shots, overlay, now_ms);
                    if (added <= 0) return;
                    int life = monster.life_fine() + added;
                    const int cap = monster.max_life_fine();
                    if (life > cap) life = cap;
                    monster.set_life_fine(life);
                };
                mend(monsters[monster_index], amount);
                for (auto& pet : actor->pets)
                    if (pet.monster.id == struck_id && &pet.monster != &monsters[monster_index]) mend(pet.monster, amount);
                return true;
            }
            const auto& type_info = game_data->monsters.types[std::size_t(monsters[monster_index].type)];
            if ((missile_info.hit_par2 == 1 && !type_info.undead) || (missile_info.hit_par2 == 2 && !type_info.demon)) return false;
            // Only a ClientCol row's copy meets units on the client (FUN_004d30c0): Holy Bolt's does, the Fist's bolts' don't.
            missile.holy_puff = missile_info.client_col
                && d2d::rules::client_holy_touch(missile_info.clt_hit_pars[0], missile_info.clt_hit_pars[1], false, true, type_info.undead, type_info.demon).puffs;
        }
        // 18 (FUN_005ab0b0: Shout, Battle Orders, Battle Command) is for
        // allies; 21 (FUN_005ab500, Battle Cry) puts its auratargetstate on
        // the monster for auralen frames; 17 (FUN_005aafb0, Howl) sends one
        // below the caster's level + Param2 (FUN_004efc20: skill +0x14c) +
        // the skill level running for Param5 + Param6 x (level - 1) frames
        // (FUN_004efcb0: the state block's frames; bugs.md 41); neither hurts.
        // Howl's run (FUN_005ddd00): on a monster swaps_ai lets, alive,
        // Terror's state (0x38, skill 77 level 1) for those frames with no
        // AI toggle at its end (FUN_0056e900), special AI 11 (FUN_005b0e00)
        // and a think next frame; Terror's think toggles back once it's
        // gone.
        if (missile_info.hit_func == 18) return false;
        if (missile_info.hit_func == 21) {
            if (monsters[monster_index].curse.skill != skill->id || now_ms >= monsters[monster_index].curse.until)   // a curse state: put_state's curse slot
                put_state(*game_data, monsters[monster_index],
                          { skill->id, missile.level, now_ms + std::uint32_t(std::max(calc(*skill, skill->auralen, missile.level), 1)) * 40 }, now_ms);
            return false;
        }
        if (missile_info.hit_func == 17) {
            const int clvl = int(actor->character.stats.get(d2d::d2s::kLevel));
            if (auto& howled = monsters[monster_index]; howled.stats.level < clvl + skill->par[1] + missile.level)
                howl_run(howled, std::max(skill->par[4] + (std::max(missile.level, 1) - 1) * skill->par[5], 1), now_ms);
            missile.struck->push_back(int(monster_index));
            return false;
        }
        if (missile_info.hit_func == 26 || vine_wilts(missile, now_ms)) return false;                 // Grim Ward's start: it lands (burst)
        // 53 (FUN_005aca50, Rabies' contagion): with frames left to give it infects the monster and strikes (dmg 11 the
        // poison's length), else it ends there unstruck (contagion_left).
        if (missile_info.hit_func == 53) {
            const auto left = contagion_left(missile, int(now_ms / 40));
            if (!left) return true;
            rabies_infect(int(monster_index), *left, *skill, missile.level, now_ms);
        }
        // A NextHit row's hit puts state 0x56 (justhit) on the monster
        // (FUN_005adb00), and every NextHit missile, of any cast, passes a
        // monster in it by (FUN_005a8730 / FUN_005adf10); a LastCollide row also
        // the monster it struck last (FUN_0064a470). Justhit ends after the
        // missiles of frame f + NextDelay: FUN_005414d0 runs the missile
        // timers (group 2) before the monsters' (group 1), whose expiry is
        // FUN_005a7f80 -> FUN_00627460 -> 0x5adaf0. Struck at f, blocked
        // f+1..f+NextDelay, next hit at f+NextDelay+1, as game.exe's own
        // filter and hit decide it (tools/emu/next_hit.py, test_next_hit).
        if (missile_info.next_hit) {
            auto& struck_unit = monsters[monster_index];
            if (now_ms <= struck_unit.just_hit_until || (missile_info.last_collide && missile.last_hit == int(monster_index))) return false;
            struck_unit.just_hit_until = now_ms + std::uint32_t(std::max(missile_info.next_delay, 1)) * 40;
            missile.last_hit = int(monster_index);
            missile.last_hit_ms = now_ms;
        } else if (missile_info.last_unit_rule()) {
            // Not NextHit but LastCollide (Lightning, and the Pierce rows: arrows, javelins, Blessed Hammer):
            // FUN_005a8730 passes every unit but the one the missile struck last (FUN_0064a470), and
            // FUN_005adf10 makes it the last (FUN_0064a400, 0x5adfae). A piercing arrow can strike a unit again
            // once it has struck another.
            if (missile.last_hit == int(monster_index)) return false;
            missile.last_hit = int(monster_index);
            missile.last_hit_ms = now_ms;
        }
        // 47 (FUN_005ac550, Molten Boulder): on a large monster (MonStats2 flag 11) it goes off and ends with no
        // blow of its own (returns 1); any other it strikes and rolls on through, no burst (returns 2).
        if (missile_info.hit_func == 47) {
            const int type = monsters[monster_index].type;
            if (type >= 0 && game_data->monsters.types[std::size_t(type)].large) {
                burst(missile, now_ms, int(monster_index));
                return true;
            }
            strike(missile, monster_index, now_ms);
            if (!missile_info.next_hit && !missile_info.last_unit_rule()) missile.struck->push_back(int(monster_index));
            return false;
        }
        // 1 (FUN_005a9a70) and 13 (FUN_005aa8b0) go off here, the area taking in the unit.
        if (missile_info.hit_func == 1 || missile_info.hit_func == 13) { burst(missile, now_ms); return true; }
        // 37 (FUN_005ac020, Blade Sentinel's blade creeper) returns 2 on a unit: this strike, and on (its row has
        // no CollideKill); with none, 0 (not in kNoUnitHit). tools/emu/missmode.py.
        strike(missile, monster_index, now_ms);
        if (!missile_info.next_hit && !missile_info.last_unit_rule()) missile.struck->push_back(int(monster_index));
        // Hit function 12 (FUN_005aa730, Chain Lightning): with hops left, on
        // from here at another monster within sHitPar1 (else aurarange)
        // subtiles, a hop fewer. FUN_0056bd10 (flags 0x8a783) over the units
        // in the rooms round the caster's: hostile, targetable, out of town,
        // within the radius of the missile's subtile (squared), the bare line
        // from the caster clear of mask 4 (0x200); the next unit id above the
        // struck one's, else the lowest id up to it: the struck one itself
        // then hops nowhere. The hop (FUN_0059fa30, flags 0x21) starts at the
        // missile (ESI, 0x5aa7a3) and is aimed at the picked unit's x / y
        // (EDI, 0x5aa855: request +0x1c / +0x20); the skill's radius is at
        // least 1 (0x5aa7f0).
        if (missile_info.hit_func == 12 && missile.hops > 1) {   // 0x4cf800: the client's hit 16
            const int radius = missile_info.hit_par1 > 0 ? missile_info.hit_par1 : std::max(calc(*skill, skill->aurarange, missile.level), 1);
            auto sub = [](float cells) { return int(std::floor(cells * 5)); };
            const auto wall = [&](int at_x, int at_y) { return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0x04); };
            const auto rooms = near_rooms(*game_data, *level, actor->player.x, actor->player.y);
            const bool town = d2d::rules::level_ids::is_town(level->id);
            std::vector<int> found;
            for (std::size_t j = 0; j < monsters.size() && !town; ++j) {
                const auto& other = monsters[j];
                if (!other.targetable() || other.align == 2 || !std::ranges::contains(rooms, std::pair{ level, room_of(*level, other.unit.x, other.unit.y) })) continue;
                const int dx = sub(other.unit.x) - sub(missile.x), dy = sub(other.unit.y) - sub(missile.y);
                if (dx * dx + dy * dy > radius * radius
                    || d2d::rules::sight_blocked(sub(actor->player.x), sub(actor->player.y), 0, sub(other.unit.x), sub(other.unit.y), 0, wall)) continue;
                found.push_back(int(j));
            }
            const int pick = pick_after(found, int(monster_index)), best = pick == int(monster_index) ? -1 : pick;
            if (best >= 0) {
                const auto& next_target = monsters[std::size_t(best)];
                auto& hop = launch(missile_info, *skill, missile.level, missile.x, missile.y, next_target.unit.x - missile.x, next_target.unit.y - missile.y, missile_info.range, now_ms);
                hop.hops = missile.hops - 1;
                hop.aim_at = { next_target.unit.x, next_target.unit.y };
            }
        }
        if (missile_info.hit_func == 2 || missile_info.hit_func == 4 || missile_info.hit_func == 9 || missile_info.hit_func == 20) {
            missile.target = int(monster_index);
            burst(missile, now_ms, int(monster_index));
            return true;
        }
        // FUN_005adf10 -> FUN_005ada80: a charge left flies on, one fewer, while the owner has
        // skill_pierce or item_pierce; no draw. A merc's owner is the merc.
        if (missile_info.pierce && missile.pierce > 0 && pierce_armed(missile.by_merc)) {
            --missile.pierce;
            return false;
        }
        return missile_info.collide_kill;
    }

// A player's missile on a hostile player (FUN_005a8730 lets a player's missile take a unit of type 0
// that FUN_00554200 calls its owner's foe): the record and its blow as on a monster (missile_hit_blow,
// the struck player's Target and seed: FUN_0057c060's 17 %), into their frame. Its struck list holds
// the player as -2 - 2 x Hero::id, which no monster index is.
// A NextHit row puts justhit on the player as on a monster (FUN_005adb00, Hero::just_hit_until) and passes
// them by till it ends. An area row (hit functions 1, 2, 4, 9, 13, 20) strikes the player and goes off
// where it is, as at a monster (1 and 13 with no blow of their own: the area takes the player in); 47 (Molten Boulder) goes off only on a large monster, so it strikes the
// player and rolls on. The burst's walk takes hostile players too (area).
// The support rows on a player (unit type 0):
// - 7 (FUN_005a9fb0) strikes them when sHitPar2 (+0x50) is 0: a player is neither undead nor demon.
// - 10 (FUN_005aa650) passes them while its target lives.
// - 17 (FUN_005aafb0) acts on a monster (type 1) alone, and 18 (FUN_005ab0b0) on allies: both pass.
// - 21 (FUN_005ab500, Battle Cry) puts its auratargetstate on them for auralen frames (at least 1) with its
//   aurastats (unit filter 0xa783: a player passes), a plain state put, then passes.
// 14 / 22 / 26 / 29 / 36 / 48 pass over units.
// The merc's missile is its owner's (FUN_005a8730 asks the owner's foe, FUN_00554200), so a player its
// owner is hostile to is struck; the leech is the merc's own (missile_on_player).
// A shrine's potion is its operator's (shrine_missiles): it goes off on the player (shrine_potion_burst),
// and its gas cloud poisons each player it reaches once, as a monster.
auto Fight::player_missile_hits(Missile& missile, Hero& struck, std::uint32_t now_ms) -> bool {
        static constexpr int kPasses[] = { 14, 17, 18, 22, 26, 29, 36, 48 };
        const int key = -2 - 2 * struck.id;
        if (missile.row_cloud && missile.row) {
            if (std::ranges::contains(*missile.struck, key)) return false;
            missile.struck->push_back(key);
            land_on_player(struck, d2d::rules::missile_blow(*missile.row, player_struck(struck), {}, missile_seed(missile, spawning.game)));
            return false;
        }
        if (missile.row) {
            shrine_potion_burst(missile, now_ms);
            return true;
        }
        if (!missile.info || missile.info->srv_do == 5 || missile.info->srv_do == 30 || std::ranges::contains(kPasses, missile.info->hit_func) || vine_wilts(missile, now_ms)) return false;
        if (missile.info->hit_func == 7 && missile.info->hit_par2 != 0) return false;
        if (missile.info->hit_func == 10 && (missile.guide == Missile::Guide::kToPoint || missile.target >= 0
                                             || (missile.hunted >= 0 && missile.hunted != struck.id))) return false;
        if (std::ranges::contains(*missile.struck, key)) return false;
        if (missile.info->hit_func == 21) {
            const auto* skill = game_data->skills.get(missile.skill);
            if (!skill) return false;
            if (auto& curse = struck.curses[0]; curse.skill != skill->id || now_ms >= curse.until) {
                // The curse slot (state group 0x20, FUN_0056e970) is the shrine booster's too: it goes, a stamina
                // shrine's removal filling stamina (FUN_00583a40), as a monster's curse does (hurt_side).
                if (const int row = struck.boost.shrine; row > 0 && std::size_t(row) < game_data->shrines.size() && game_data->shrines[std::size_t(row)].code == 14)
                    struck.character.stats.values[d2d::d2s::kStamina] = struck.character.stats.values[d2d::d2s::kMaxStamina];
                struck.boost = {};
                curse = { skill->id, missile.level, now_ms + std::uint32_t(std::max(calc(*skill, skill->auralen, missile.level), 1)) * 40 };
            }
            return false;
        }
        if (missile.info->hit_func == 53) {                                  // Rabies' contagion, as on a monster
            const auto left = contagion_left(missile, int(now_ms / 40));
            if (!left) return true;
            if (const auto* skill = game_data->skills.get(missile.skill)) rabies_infect(key, *left, *skill, missile.level, now_ms);
        }
        if (missile.info->next_hit) {
            if (now_ms <= struck.just_hit_until || (missile.info->last_collide && missile.last_hit == key)) return false;
            struck.just_hit_until = now_ms + std::uint32_t(std::max(missile.info->next_delay, 1)) * 40;
        } else if (missile.info->last_unit_rule() && missile.last_hit == key) return false;
        if (missile.skill >= 0 && !game_data->skills.get(missile.skill)) return true;
        // 1 (FUN_005a9a70) and 13 (FUN_005aa8b0) go off here, the area taking in the player, as on a monster.
        if (missile.info->hit_func == 1 || missile.info->hit_func == 13) {
            missile.last_hit = key;
            missile.last_hit_ms = now_ms;
            burst(missile, now_ms);
            return true;
        }
        missile_on_player(missile, struck, now_ms, {}, nullptr, true);
        missile.last_hit = key;
        missile.last_hit_ms = now_ms;
        if (!missile.info->next_hit && !missile.info->last_unit_rule()) missile.struck->push_back(key);
        if (missile.info->hit_func == 47) return false;                     // not a large monster: on through, no burst
        static constexpr int kGoesOff[] = { 1, 2, 4, 9, 13, 20 };
        if (std::ranges::contains(kGoesOff, missile.info->hit_func)) {
            burst(missile, now_ms);
            return true;
        }
        if (missile.info->pierce && missile.pierce > 0 && pierce_armed(missile.by_merc)) {
            --missile.pierce;
            return false;
        }
        return missile.skill >= 0 ? missile.info->collide_kill : true;
    }

auto Fight::missile_on_player(Missile& missile, Hero& struck, std::uint32_t now_ms, const d2d::rules::HitLengths& lengths, d2d::rules::MissileRoll* roll, bool direct) -> void {
        const auto target = player_struck(struck);
        d2d::rules::Blow blow;
        if (missile.skill >= 0) {
            d2d::rules::MissileFunction function;
            int freeze = lengths.freeze;
            blow = missile_hit_blow(missile, target, struck.seed, freeze, roll, direct, function, lengths);
            if (blow.hit) blow.chill_ticks = std::max(blow.chill_ticks, d2d::rules::struck_cold_length(freeze, target, missile_pierce(missile)[2]));   // a player's freeze chills (FUN_0057b230)
        } else {
            auto& own_seed = missile_seed(missile, spawning.game);
            d2d::rules::Swing flight{ .srcdam = missile.info->src_damage };
            flight.missile = true;
            flight.crit = missile.crit;
            blow = d2d::rules::player_blow(d2d::rules::simple_fighter(missile.min, missile.max, missile.attack_rating), target, missile.level,
                                           owner_seed(missile), flight, &own_seed, &struck.seed);
        }
        // A pet's shot is the pet's blow (pet_hits_player): FUN_005a8730's owner is the pet, no leech for the player.
        // Its own shots carry Missile::pet; a summon's skill missile (a Shadow's, a breath) its striker.
        const int pet_id = missile.pet >= 0 ? missile.pet : missile.by_merc ? -1 : missile.striker;
        const auto shooter = std::ranges::find_if(actor->pets, [&](const Pet& pet) { return pet_id >= 0 && pet.monster.id == pet_id; });
        if (shooter != actor->pets.end()) {
            pet_hits_player(*shooter, struck, blow, now_ms, false);
            return;
        }
        if (!missile.by_merc) {
            land_on_player(struck, blow);
            return;
        }
        // The merc's: its leech heals it alone (FUN_0057a980 on the striker, as land's merc path), none for the player.
        d2d::rules::Blow merc_shot = blow;
        merc_shot.life = merc_shot.mana = 0;
        if (!land_on_player(struck, merc_shot)) return;
        if (blow.life > 0 && actor->merc && actor->merc->alive())
            actor->merc->set_life_fine(int(std::min<std::int64_t>(std::int64_t(merc_max_life()) << 8, std::int64_t(actor->merc->life_fine()) + blow.life)));
        merc_mana_back(blow.mana);
    }

// A missile's hit on a monster (FUN_0064b860's record, FUN_005a89a0's hit): its swing
// (SrcDamage, Half2HSrc, the row's physical), the blow and what follows it.
// A missile's blow on `target` (FUN_0064b860's record, FUN_005a89a0's roll): its swing (SrcDamage, Half2HSrc,
// the row's physical), the to-hit and crits on the owner's seed, the defender's rolls on `struck_seed`. `freeze`
// takes the row's cold freeze, `function` the row's damage function (FUN_005adf10's table 0x73c960) for a direct hit.
auto Fight::missile_hit_blow(Missile& missile, const d2d::rules::Target& target, d2d::rules::Rng& struck_seed, int& freeze,
                             d2d::rules::MissileRoll* roll, bool direct, d2d::rules::MissileFunction& function,
                             const d2d::rules::HitLengths& lengths, int struck_monster, std::uint32_t now_ms) -> d2d::rules::Blow {
        const auto* skill = game_data->skills.get(missile.skill);
        // A merc's skill missile (Fire Arrow): its weapon, attack rating and
        // level; its skill's calcs see no synergies (mercs have none).
        const Pet* shooter = missile_pet(missile);
        const int clvl = missile.by_merc ? actor->merc_st.level : shooter ? shooter->monster.stats.level : int(actor->character.stats.get(d2d::d2s::kLevel));
        // A pet's missile (a Shadow's Blade Fury, a Hydra's) its own unit's (missile_owner_fighter).
        auto owner_fighter = missile_owner_fighter(missile);
        if (!missile.by_merc && !missile_pet(missile) && !pet_made(missile)) owner_fighter.hook_order = hit_hook_order(false);   // the player's; the merc's comes with merc_fighter
        if (struck_monster >= 0 && missile.striker < 0 && !owner_fighter.hook_order.empty()) cast_in_hooks(owner_fighter, std::size_t(struck_monster), missile.by_merc, now_ms);
        const auto fighter = missile_owner_event_fighter(std::move(owner_fighter), missile.target_id);
        const d2d::rules::CalcEnv env = missile.by_merc ? merc_calc_env() : calc_env();
        const auto* hurts_by = damage_skill(missile);
        auto damage = missile.fixed >= 0 ? d2d::rules::MissileDamage{ .etype = missile.info->etype < 0 ? 0 : missile.info->etype, .elo = missile.fixed, .ehi = missile.fixed }
                : !hurts_by ? row_damage(*missile.info, missile.level, env, missile.skill)
                            : d2d::rules::missile_damage(game_data->skills, *hurts_by, env, missile.level);
        damage = d2d::rules::influenced(damage, missile.influence);
        if (missile.info->dmg_func == 5) {                  // FUN_005ad2f0: Blessed Hammer's bonus against the undead and the demons
            damage.undead_pct = missile.info->dmg_par1;
            damage.demon_pct = missile.info->dmg_par2;
        }
        // The row's damage function on the record (FUN_005adf10, table 0x73c960): 1 / 12 move physical
        // to its EType, 2 / 4 / 10 turn the cold length (FUN_005ad1b0, FUN_005ad290, FUN_005ad2b0),
        // 7 / 8 / 9 / 14 below.
        // 11 (FUN_005ad530, Rabies' contagion): the poison's length its frames left, or no poison (contagion_left).
        if (direct && missile.info->dmg_func == 11) {
            if (const auto left = contagion_left(missile, missile_frame)) damage.elen = *left;
            else damage.elo = damage.ehi = damage.elen = 0;
        }
        if (direct && missile.info->dmg_func > 0) {
            function = { missile.info->dmg_func, missile.info->dmg_par1, 0, missile.info->etype };
            if (missile.info->dmg_calc >= 0) function.pct = skill_text::miss_operand(*game_data, env, missile.skill, missile.info->id, missile.info->dmg_calc, missile.level);
            if (damage.etype == 2 && damage.srcdam <= 0) {
                const auto cold = d2d::rules::missile_cold_lengths(function.func, function.par1, damage.elen);
                freeze = std::max(freeze, cold.freeze);
                damage.elen = cold.chill;
            }
        }
        // Hit function 13's poison length (record +0x2c) runs the element's rate (+0x28) over its frames.
        if (lengths.poison > 0 && damage.etype == 3) damage.elen = lengths.poison;
        // The to-hit (FUN_005adf10 -> FUN_0057d9b0, ECX the owner) and the owner's events roll on the
        // owner's seed, the physical and the elements on the missile's (FUN_005a89a0, ESI the missile),
        // the block on the struck unit's (FUN_0057dd60).
        auto& owner = owner_seed(missile);
        auto& own_seed = missile_seed(missile, spawning.game);
        const auto built = [&](d2d::rules::MissileDamage hurts, const d2d::rules::Target& struck) {
            d2d::rules::Blow blow{ .hit = true };
            if (hurts.srcdam > 0) {
                d2d::rules::Swing swing;
                swing.srcdam = hurts.srcdam;
                swing.half_2h_src = missile.info->half_2h_src;   // FUN_0064b860 0x64bafa
                swing.ed_pct = missile.ed_pct;
                swing.ar_pct = missile.ar_pct;
                swing.missile = true;
                swing.crit = missile.crit;
                // One roll with the weapon's (FUN_0064b860, 0x64bdf7); a burst rolls that record once (FUN_005a8c70) and each
                // unit it takes in gets a copy: its first unit's draw (roll->phys) for the rest.
                d2d::rules::row_into_record(hurts, swing);
                if (roll && roll->phys < 0) {                            // drawn as the record is, before any unit's to-hit
                    const auto physical = d2d::rules::missile_physical(fighter, struck, swing);
                    roll->phys = int(physical.high > physical.low ? physical.low + own_seed(int(physical.high - physical.low)) : physical.low);
                }
                if (roll) swing.rolled = roll->phys;
                // The skill's element is in the record with the owner's (missile_record), rolled once with them;
                // a stun's length and Blessed Hammer's classes stay the skill's own (missile_blow).
                if (hurts.etype >= 0 && hurts.etype < 5 && hurts.undead_pct == 0 && hurts.demon_pct == 0) {
                    swing.element = hurts;
                    hurts.etype = -1;
                }
                swing.pierce = missile_pierce(missile);
                swing.shared = roll;
                swing.function = function;
                swing.sure_hit = !missile.info->to_hit;
                swing.hit_poison_len = lengths.poison;          // written over the filled record (FUN_005aa8b0)
                blow = d2d::rules::player_blow(fighter, struck, clvl, owner, swing, &own_seed, &struck_seed);
            } else if (missile.info->to_hit) {
                const auto [attack_rating, defense] = d2d::rules::player_to_hit(fighter, struck, 0);
                blow.hit = int(owner(100)) < d2d::rules::hit_chance(attack_rating, defense, clvl, struck.level);
                blow.prevent_heal = blow.hit && fighter.prevent_heal;
            }
            // The record's bypass flags (FUN_0064b860 sets them on its SrcDamage path, 0x64bcbb..) take its every
            // field in FUN_0057c1e0, the skill's elements as the weapon's.
            const d2d::rules::Target resisting = hurts.srcdam > 0 ? d2d::rules::bypassed(struck, fighter.bypass) : struck;
            const auto owners_pierce = missile_pierce(missile);
            if (blow.hit) blow = d2d::rules::missile_blow(hurts, resisting, owners_pierce, own_seed, blow, roll);
            d2d::rules::record_lengths(blow, lengths.chill, lengths.stun, resisting, owners_pierce[2]);
            blow.hit_class = missile.info->hit_class | skill->hit_class;
            return blow;
        };
        // A pet's missile may be the pet's critical hit (FUN_005ad730 at 0x5ad884), drawn on the pet's seed after all of
        // the record's; it has the draw though the unit blocked it. A burst's roll is kept as drawn for its next unit.
        const int crit = shooter ? shooter->monster.stats.crit : 0;
        if (crit <= 0) return built(damage, target);
        const auto owner_before = owner, own_before = own_seed, struck_before = struck_seed;
        const auto roll_before = roll ? *roll : d2d::rules::MissileRoll{};
        auto blow = built(damage, target);
        if (!(blow.hit || blow.blocked) || !d2d::rules::monster_crit(crit, owner) || !blow.hit) return blow;
        const auto owner_after = std::exchange(owner, owner_before), own_after = std::exchange(own_seed, own_before),
                   struck_after = std::exchange(struck_seed, struck_before);
        if (roll) *roll = roll_before;
        auto twice = target;
        twice.pair_pct *= 2;
        blow = built(damage, twice);
        blow.monster_crit = true;
        owner = owner_after; own_seed = own_after; struck_seed = struck_after;
        return blow;
    }

// FUN_005adf10 on monster i: the missile's record rolled (FUN_005a89a0), then taken off it (FUN_0057c6c0).
auto Fight::strike(Missile& missile, std::size_t monster_index, std::uint32_t now_ms, const d2d::rules::HitLengths& lengths, d2d::rules::MissileRoll* roll, bool direct) -> void {
        const auto* skill = game_data->skills.get(missile.skill);
        if (!skill || !monsters[monster_index].alive()) return;
        const auto target = missile.by_merc ? merc_target(monster_index) : target_of(monster_index);
        d2d::rules::MissileFunction function;
        int freeze = lengths.freeze;
        auto blow = missile_hit_blow(missile, target, monsters[monster_index].seed, freeze, roll, direct, function, lengths, int(monster_index), now_ms);
        // A CollideFriend row's (cairnstonessky) reaches a unit of the owner's side: its record is rolled, then
        // FUN_0057c6c0 (0x57c6d5) takes nothing off it.
        if (missile.info->collide_friend && d2d::rules::friends(2, monsters[monster_index].align)) return;
        auto& own_seed = missile_seed(missile, spawning.game);
        if (direct && blow.hit) {
            auto& struck = monsters[monster_index];
            const auto* struck_type = struck.type >= 0 ? &game_data->monsters.types[std::size_t(struck.type)] : nullptr;
            // FUN_005ad3e0 / FUN_005ad4a0: the stun replaces the record's.
            if (const auto stun = d2d::rules::missile_stun(function.func, function.par1, missile.level, skill->par[0], skill->par[1])) {
                blow.stun_ticks = *stun;
                blow.hit_class |= d2d::rules::kMissileStunHitClass;
            }
            // FUN_005ad450: ProgOverlay on the unit.
            if (function.func == int(d2d::rules::MissileDamageFunction::kOverlay))
                if (const int overlay = game_data->overlay_row(missile.info->prog_overlay); overlay > 0) d2d::rules::add_one_shot(struck.one_shots, overlay, now_ms);
            // FUN_005ad630.
            if (function.func == int(d2d::rules::MissileDamageFunction::kKnockback) && struck_type) {
                const int chance = d2d::rules::missile_knock_chance(missile.info->dmg_par1, missile.info->dmg_par2, false, struck_type->small, struck_type->large);
                blow.knockback = d2d::rules::missile_knock(chance, own_seed) || blow.knockback;
            }
        }
        const auto frozen = freeze_on(monster_index, target, blow, std::max(freeze, blow.freeze_ticks), missile_pierce(missile)[2]);
        land(monster_index, blow, true, now_ms, missile.striker >= 0 ? missile.striker : missile.by_merc ? merc_foe_id() : player_foe_id());
        if (missile.striker < 0) monster_return_fire(monster_index, missile, missile.by_merc, now_ms);
        stand(monster_index, frozen, now_ms);
    }

// A blow's freeze length (record +0x34) on monster i (FUN_0057b230,
// rules::monster_freeze): its chill goes on the blow; stand() then
// stands it for the freeze, after the blow lands.
auto Fight::freeze_on(std::size_t monster_index, const d2d::rules::Target& target, d2d::rules::Blow& blow, int freeze) -> d2d::rules::Freeze {
        return freeze_on(monster_index, target, blow, freeze, pierce()[2]);
    }

auto Fight::freeze_on(std::size_t monster_index, const d2d::rules::Target& target, d2d::rules::Blow& blow, int freeze, int cold_pierce) -> d2d::rules::Freeze {
        d2d::rules::Freeze frozen;
        // State 0x36 (uninterruptable) takes no freeze and no chill for it (FUN_0057b230's first test).
        if (const auto& struck = monsters[monster_index]; blow.hit && freeze > 0 && struck.type >= 0 && !struck.uninterruptable()) {
            const auto& struck_type = game_data->monsters.types[std::size_t(struck.type)];
            const bool special = struck_type.boss_column || (struck.boss != d2d::rules::Boss::none && struck.boss != d2d::rules::Boss::minion);
            frozen = d2d::rules::monster_freeze(freeze, target, cold_pierce, special, struck_type.diff[std::size_t(struck.difficulty)].cold_effect,
                                                game_data->freeze_divisor[std::size_t(struck.difficulty)]);
            blow.chill_ticks = std::max(blow.chill_ticks, frozen.chill_ticks);
        }
        return frozen;
    }

auto Fight::stand(std::size_t monster_index, const d2d::rules::Freeze& frozen, std::uint32_t now_ms) -> void {
        // A freeze stands it as a stun does, without the stun's guards. A
        // length over the divisor of 0 is state 1 for no frame: nothing shows.
        // MonsterFreezeDivisor 0 is game.exe's assert (0x254); 1.14d has none.
        // Its think event at the end + 1 (FUN_005417d0 2) is dropped by the
        // thaw (0x57b170), which files the end + aidel one (mon_think).
        // A running freeze keeps the later end: FUN_0057b230 reads its node's
        // end (FUN_00625330) and stores a later one only (FUN_00625310).
        if (frozen.freeze_ticks > 0) freeze(monsters[monster_index], now_ms + std::uint32_t(frozen.freeze_ticks) * 40);
    }

// FUN_005a9370: `sub` from the centre of the subtile at x, y every `even`'th of the 16 ways (at least 1) at its
// Param1 << 7, then with `odd` every `odd`'th of ways 1..15 at its Param2 << 7 (flags 0x17: 2 aims each its way off the start, 0x10 x 75 / 100), each
// `frames` long.
auto Fight::ring(const GameData::MissileInfo& sub, const d2d::rules::Skill& skill, int lvl, float x, float y, int odd, int even, int frames,
                 std::uint32_t now_ms) -> void {
        const auto centre = [](float cells) { return (std::floor(cells * 5) + 0.5f) / 5; };
        const auto ways = [&](int first, int step, int velocity) {
            for (int way = first; way < 16; way += step) {
                const float dx = float(kRingWayX[std::size_t(way)]), dy = float(kRingWayY[std::size_t(way)]), span = std::hypot(dx, dy);
                const float speed = missile_speed((velocity << 7) * 75 / 100);
                auto& made = launch(sub, skill, lvl, centre(x), centre(y), dx, dy, frames, now_ms);
                made.aim_at = std::pair{ centre(x) + dx / 5, centre(y) + dy / 5 };   // flag 2: the way off its start
                made.velocity_x = dx / span * speed; made.velocity_y = dy / span * speed;
            }
        };
        ways(0, std::max(even, 1), sub.param1);
        if (odd > 0) ways(1, odd, sub.param2);
    }

// The walk (FUN_0056bad0 -> FUN_0056b7e0, filter 0x8583) takes a player too, one the owner is hostile to
// (FUN_00554200; a pet's or the merc's owner stands for it), whole subtiles off the missile's within the
// radius; after the monsters here, as the pets' aura pulse.
auto Fight::area(Missile& missile, float x, float y, int radius, std::uint32_t now_ms, const d2d::rules::HitLengths& lengths, bool one_roll) -> void {
        if (radius <= 0) return;
        const auto* skill = missile.skill >= 0 ? game_data->skills.get(missile.skill) : nullptr;
        const std::uint32_t filter = missile.info && missile.info->srv_do == 27 && skill && skill->aura_filter != 0 ? skill->aura_filter : 0x8583u;
        const int at_x = int(std::floor(x * 5)), at_y = int(std::floor(y * 5));
        const UnitState& owner = missile.by_merc && actor->merc ? actor->merc->unit : actor->player;
        d2d::rules::MissileRoll roll;
        for (std::size_t j = 0; j < monsters.size(); ++j)
            if (monsters[j].targetable() && d2d::rules::area_reach(monsters[j].unit.x.subtile() - at_x, monsters[j].unit.y.subtile() - at_y, radius)
                && filter_takes(filter, monsters[j], owner.x, owner.y, monsters[j].align == 2))
                strike(missile, j, now_ms, lengths, one_roll ? &roll : nullptr, false);
        if (missile.row || !missile.info) return;
        for (Hero* other : heroes)
            if (may_strike(*other) && d2d::rules::area_reach(other->player.x.subtile() - at_x, other->player.y.subtile() - at_y, radius)
                && player_takes(filter, other->player.x, other->player.y, false, false, owner.x, owner.y))
                missile_on_player(missile, *other, now_ms, lengths, one_roll ? &roll : nullptr, false);
    }

// A missile's hit function where it is — with the unit it struck, or
// none where its Range ran out (FUN_005adf10 calls it either way), once:
// 1 (FUN_005a9a70) the skill's damage within sHitPar1 (else calc1)
// subtiles; 3 (bomb on ground) within aurarange; 13 (FUN_005aa8b0,
// Glacial Spike) within sHitPar1 (else aurarange), freezing sHitPar2
// (else auralen) frames when its EType is frze; 2 (FUN_005a9d80 -> FUN_005a9370) a ring of
// HitSubMissile1 (Plague Javelin's clouds, the gas potions'); 4 / 36 / 51
// (FUN_005b07a0, FUN_005abf70) HitSubMissile1 there (Exploding /
// Freezing Arrow's blast, the traps on the ground); 9 (FUN_005aa250,
// Immolation Arrow) the damage within sHitPar1 (else calc1) and its fire
// over that ground (FUN_005a9530); 14 (Meteor, FUN_005aabb0) and 47
// (FUN_005ac550, Molten Boulder) the damage within sHitPar1 (else
// aurarange) and HitSubMissile1 at 0x6e2550's 18 offsets; 20
// (FUN_005ab370, Lightning Fury) HitSubMissile1 from here at up to
// calc1 monsters within aurarange; 22 (FUN_005add20, Fist of the Heavens)
// single-target damage on its target unit, then up to sHitPar2 (else calc4)
// HitSubMissile1 from the missile within sHitPar1 (else aurarange) passing
// aurafilter (else 0xa683); 29 (FUN_005abb00, Frozen Orb) HitSubMissile1 in
// every sHitPar1th of 64 directions; 48 (FUN_005ac6d0) HitSubMissile1
// on toward where it was sent.
// Immolation's ground fire burns its own row a frame (FUN_0064b100,
// its synergy through the Missiles.txt calc evaluator FUN_0064b7c0) for
// SHitCalc1 frames (FUN_005aa250 -> FUN_005a9530).
// With no unit (FUN_005adf10(0, 1)) it goes off where the Range runs
// out and where its flight ends (FUN_00554ca0 gives 2: a wall, off its
// rooms), for the hit functions that act with none (kNoUnitHit).
// pSrvDmgFunc 3 (FUN_005ad220) is the burners' soft hit (burn).
// `struck`: the monster the missile struck (FUN_005adf10's unit), -1 none.
auto Fight::burst(Missile& missile, std::uint32_t now_ms, int struck) -> void {
        const auto* skill = game_data->skills.get(missile.skill);
        if (!skill || missile.frame >= 0) return;
        missile.frame = int(now_ms / 40);
        const auto& missile_info = *missile.info;
        const auto hit_sub = missile_info.hit_sub.empty() ? game_data->missiles.end() : game_data->missiles.find(missile_info.hit_sub);
        const bool sub = hit_sub != game_data->missiles.end();
        // `frames` > 0: the sub-missile's Range set outright (create flag 0x8000, FUN_0059fa30).
        auto sub_at = [&](float x, float y, float dx, float dy, int frames = 0) -> Missile& {
            return launch(hit_sub->second, *skill, missile.level, x, y, dx, dy, frames > 0 ? frames : hit_sub->second.range + hit_sub->second.lev_range * missile.level, now_ms);
        };
        auto radius = [&](int par, const d2d::rules::Calc& radius_calc) { return par > 0 ? par : std::max(calc(*skill, radius_calc, missile.level), 1); };
        switch (missile_info.hit_func) {
            case 1: area(missile, missile.x, missile.y, radius(missile_info.hit_par1, skill->calc[0]), now_ms, {}, true); break;
            case 3: area(missile, missile.x, missile.y, radius(missile_info.hit_par1, skill->aurarange), now_ms); break;
            case 13: {
                // Its length (sHitPar2, else auralen with no floor, 0x5aa96d..0x5aa995) goes on only over 0, in the
                // record field the missile's EType picks (FUN_005a8f20): Glacial Spike's frze freezes, the River of
                // Flame's fire Hell Meteor takes none.
                const int length = missile_info.hit_par2 > 0 ? missile_info.hit_par2 : calc(*skill, skill->auralen, missile.level);
                const d2d::rules::HitLengths lengths = length > 0 ? d2d::rules::hit_lengths(missile_info.elem_code, length) : d2d::rules::HitLengths{};
                area(missile, missile.x, missile.y, radius(missile_info.hit_par1, skill->aurarange), now_ms, lengths, true);
                break;
            }
            // 51 (FUN_005ac870, volcano debris 2 at its end): HitSubMissile1..3 that are set, each from the missile
            // (tools/emu/missmode.py); its row (481) sets the first alone.
            case 4: case 36: case 51: if (sub) sub_at(missile.x, missile.y, 0, 0); break;
            case 26:   // 0x4d0380: the client's hit 29
                // Grim Ward's start (FUN_005ab8d0): one sub-missile on the spot, flags 0x8001, its
                // Range sHitPar1, else calc1 at least 5 (tools/emu/hit_grim_ward.py).
                if (sub) {
                    auto& totem = sub_at(missile.x, missile.y, 0, 0, missile_info.hit_par1 > 0 ? missile_info.hit_par1 : std::max(calc(*skill, skill->calc[0], missile.level), 5));
                    // The client's totem is made with its level as its skill too (0x4d0478, bugs.md 170), so the piece it
                    // ends in (hit 29 again) lasts calc1 of the Skills.txt row of that number, at least 5.
                    const auto* misread = game_data->skills.get(missile.level);
                    if (const auto& ends = *totem.info; ends.clt_hit == 29 && misread)
                        totem.clt_hit_range = ends.clt_hit_pars[0] > 0 ? ends.clt_hit_pars[0] : std::max(calc(*misread, misread->calc[0], missile.level), 5);
                }
                break;
            case 2: {
                // FUN_005a9d80 -> FUN_005a9370, from the unit struck (else the missile): HitSubMissile1 every
                // sHitPar2'th of the 16 ways (at least 1) at its Param1 << 7, then with sHitPar1 every
                // sHitPar1'th of ways 1..15 at its Param2 << 7 (flags 0x17: x 75 / 100). sHitPar3 (flag 8)
                // runs each one's Range on by (SubStop - SubStart) x it when it loops: Plague Javelin's 23
                // (the client's own ring, hit 2's FUN_004cefe0, reads the same values from its own columns)
                // clouds, 87 frames each.
                if (!sub) break;
                const auto& ring_sub = hit_sub->second;
                const bool on_unit = struck >= 0 && std::size_t(struck) < monsters.size();
                const int loops = ring_sub.loop_frames(missile_info.hit_par3);
                ring(ring_sub, *skill, missile.level, on_unit ? monsters[std::size_t(struck)].unit.x : missile.x, on_unit ? monsters[std::size_t(struck)].unit.y : missile.y,
                     missile_info.hit_par1, missile_info.hit_par2, ring_sub.range + ring_sub.lev_range * missile.level + loops, now_ms);
                break;
            }
            case 9: {
                // Immolation Arrow (FUN_005aa250 -> FUN_005a9530): its fire lasts SHitCalc1 frames.
                const int burst_radius = radius(missile_info.hit_par1, skill->calc[0]);
                const int frames = missile_info.hit_calc.empty() ? 0 : calc(*skill, missile_info.hit_calc, missile.level);
                area(missile, missile.x, missile.y, burst_radius, now_ms);
                missile.clt_burn = std::pair{ burst_radius, frames };         // the client lays its own fires (hit 12)
                if (sub)
                    for (int offset_x = -burst_radius; offset_x <= burst_radius; ++offset_x)
                        for (int offset_y = -burst_radius; offset_y <= burst_radius; ++offset_y)
                            if (offset_x * offset_x + offset_y * offset_y <= burst_radius * burst_radius) sub_at(missile.x + float(offset_x) / 5, missile.y + float(offset_y) / 5, 0, 0, frames).unseen = missile_info.clt_hit == 12;
                break;
            }
            case 56: {
                // Armageddon's / Diablogeddon's (FUN_005acc50, table 0x73c840): the burst,
                // then one sub-missile on its spot (FUN_0056ede0), its row's length.
                area(missile, missile.x, missile.y, radius(missile_info.hit_par1, skill->aurarange), now_ms);
                if (sub) {
                    auto& fire = sub_at(missile.x, missile.y, 0, 0);
                    fire.fixed = hit_sub->second.emin > 0 ? hit_sub->second.emin : -1;
                    fire.unseen = true;                  // what shows is the fallen rock's own (falling_rock)
                }
                break;
            }
            case 14: case 47: {
                const int burst = radius(missile_info.hit_par1, skill->aurarange);
                area(missile, missile.x, missile.y, burst, now_ms);
                // FUN_005aaa90 lays the fire every sHitPar2th spot. Meteor's (FUN_005aabb0) lasts
                // FUN_004cc7c0's Param3 + (lvl - 1) x Param4 frames; Molten Boulder's
                // (FUN_005ac550) is handed the burst's radius as its length (flag 0x8001).
                const int frames = missile_info.hit_func == 14 ? skill->par[2] + (missile.level - 1) * skill->par[3] : burst;
                if (sub)
                    for (std::size_t j = 0; j < std::size(d2d::rules::kMeteorFires); j += std::size_t(std::max(missile_info.hit_par2, 1))) {
                        const auto& [off_x, off_y] = d2d::rules::kMeteorFires[j];
                        auto& fire = sub_at(missile.x + float(off_x) / 5, missile.y + float(off_y) / 5, 0, 0, frames);
                        if (missile_info.hit_func != 14) fire.fixed = hit_sub->second.emin > 0 ? hit_sub->second.emin : -1;
                    }
                break;
            }
            case 20: {
                if (!sub) break;
                // The client's own hit 25 (FUN_004cfe30 -> FUN_004cfd70) sends the same: one set here for both.
                // FUN_00552fd0: the missile's owner (its +0xc8 bit 0x400, then FUN_00552f60 on its +0x94
                // type and +0x98 id); with none FUN_005ab370 returns 1 and nothing is sent.
                const Hero* owner = hero_of(missile.caster);
                if (!owner) break;
                const UnitState& from = missile.by_merc && owner->merc ? owner->merc->unit : owner->player;
                const int burst_radius = radius(missile_info.hit_par1, skill->aurarange);
                int count = radius(missile_info.hit_par2, skill->calc[0]);
                // FUN_005ab370 -> FUN_0056b7e0 -> FUN_005ab2a0: the walk is handed the owner, so it skips only
                // the owner and the unit struck gets one too, and FUN_0056b3e0's line (0x200, in the default
                // 0xa783) runs from the owner, the reach from the missile; its filter is the aurafilter, else
                // 0xa783 (tools/emu/hit_fury.py). Handed 1 as here, the walk passes a monster with MonStats
                // noaura (flag 0x1b: 0x56b979).
                // Its rooms are the owner's room and that room's near list (FUN_00620bb0 of the owner at
                // 0x56b815, FUN_00619790), in the list's order, each room's units newest first (room +0x74,
                // next +0xe8): a monster in reach of a bolt thrown far, but in no room near the thrower's,
                // gets none. FUN_0056b770's per-room reach test lets every room by (bugs.md).
                std::vector<int> rooms;
                std::vector<d2d::rules::RoomUnit> units;
                if (level) {
                    for (const auto& [room_level, near_room] : near_rooms(*game_data, *level, from.x, from.y))
                        if (room_level == level) rooms.push_back(near_room);
                    restamp();                                       // the lists as they stand now (FUN_0064c2c0 re-files a unit as it changes rooms)
                    units.reserve(monsters.size());
                    for (const auto& monster : monsters) units.push_back({ room_of(*level, monster.unit.x, monster.unit.y), monster.targetable(), monster.unit.room_stamp });
                }
                const int origin_x = int(std::floor(missile.x * 5)), origin_y = int(std::floor(missile.y * 5));
                const std::uint32_t filter = skill->aura_filter != 0 ? skill->aura_filter : 0xa783;
                for (const int index : d2d::rules::room_order(units, rooms)) {
                    if (count <= 0) break;
                    const auto& monster = monsters[std::size_t(index)];
                    if (d2d::rules::area_reach(monster.unit.x.subtile() - origin_x, monster.unit.y.subtile() - origin_y, burst_radius)
                        && filter_takes(filter, monster, from.x, from.y, monster.align == 2)
                        && !game_data->monsters.types[std::size_t(monster.type)].no_aura) {
                        sub_at(missile.x, missile.y, monster.unit.x - missile.x, monster.unit.y - missile.y);
                        --count;
                    }
                }
                break;
            }
            case 22: {
                // FUN_005add20 (Fist of the Heavens; the client's own hit 26, FUN_004d0060 -> FUN_004cffa0, sends its
                // own, their limit never set: bugs.md 171): needs HitSubMissile1 (0x5add6b), an owner
                // (FUN_00552fd0, 0x5add79), and a resolved target unit (FUN_00552f60, 0x5adde4).
                // Applies single-target damage ONLY to that target (FUN_005a89a0 -> FUN_005adcd0,
                // 0x5ade6c..0x5ade8d), then walks owner's near rooms around the missile's subtile
                // (0x5addf9..0x5ade0a) via FUN_0056b7e0(check_no_aura=0) -> FUN_005ab630 with
                // aurafilter (else 0xa683), radius sHitPar1 (else max(aurarange, 1)), and cap
                // sHitPar2 (else max(calc4, 1)), spawning HitSubMissile1 from the missile.
                if (!sub) break;
                const Hero* owner = hero_of(missile.caster);
                if (!owner) break;
                if (missile.target < 0) {
                    auto* player = hero_of(missile.target_id);
                    if (!player) break;
                    if (may_strike(*player)) missile_on_player(missile, *player, now_ms, {}, nullptr, true);
                } else {
                    if (std::size_t(missile.target) >= monsters.size()) break;
                    if (const auto& target = monsters[std::size_t(missile.target)]; target.targetable() && target.align != 2)
                        strike(missile, std::size_t(missile.target), now_ms);
                }
                const UnitState& from = missile.by_merc && owner->merc ? owner->merc->unit : owner->player;
                const int burst_radius = radius(missile_info.hit_par1, skill->aurarange);
                int count = radius(missile_info.hit_par2, skill->calc[3]);
                std::vector<int> rooms;
                std::vector<d2d::rules::RoomUnit> units;
                if (level) {
                    for (const auto& [room_level, near_room] : near_rooms(*game_data, *level, from.x, from.y))
                        if (room_level == level) rooms.push_back(near_room);
                    restamp();
                    units.reserve(monsters.size() + heroes.size());
                    for (const auto& monster : monsters) units.push_back({ room_of(*level, monster.unit.x, monster.unit.y), monster.alive(), monster.unit.room_stamp });
                    for (const auto* hero : heroes) units.push_back({ room_of(*level, hero->player.x, hero->player.y), may_strike(*hero), hero->player.room_stamp });
                }
                const int origin_x = int(std::floor(missile.x * 5)), origin_y = int(std::floor(missile.y * 5));
                const std::uint32_t filter = skill->aura_filter != 0 ? skill->aura_filter : 0xa683;
                for (const int index : d2d::rules::room_order(units, rooms)) {
                    if (count <= 0) break;
                    // FUN_0056b3e0 tests Undead only for monsters. Players
                    // share the same room walk and bolt limit.
                    if (std::size_t(index) >= monsters.size()) {
                        const auto& player = heroes[std::size_t(index) - monsters.size()]->player;
                        if (d2d::rules::area_reach(player.x.subtile() - origin_x, player.y.subtile() - origin_y, burst_radius)
                            && player_takes(filter, player.x, player.y, false, false, from.x, from.y)) {
                            sub_at(missile.x, missile.y, player.x - missile.x, player.y - missile.y);
                            --count;
                        }
                        continue;
                    }
                    const auto& monster = monsters[std::size_t(index)];
                    if (d2d::rules::area_reach(monster.unit.x.subtile() - origin_x, monster.unit.y.subtile() - origin_y, burst_radius)
                        && filter_takes(filter, monster, from.x, from.y, monster.align == 2)) {
                        sub_at(missile.x, missile.y, monster.unit.x - missile.x, monster.unit.y - missile.y);
                        --count;
                    }
                }
                break;
            }
            case 29:
                if (sub)
                    for (int k = 0; k < 64; k += std::max(missile_info.hit_par1, 1)) {
                        const auto [aim_x, aim_y] = d2d::rules::kNovaRing[std::size_t(k)];
                        // FUN_005abb00 (the client's own hit 30, FUN_004d04d0): flag 2, its way the offset.
                        auto& bolt = sub_at(missile.x, missile.y, float(aim_x), float(aim_y));
                        bolt.aim_at = offset_target(missile.x, missile.y, aim_x, aim_y);
                        bolt.way_x = aim_x; bolt.way_y = aim_y;
                    }
                break;
            case 48:
                if (sub) {
                    auto& boulder = sub_at(missile.x, missile.y, missile.target_x - missile.x, missile.target_y - missile.y);
                    // The client's hit 53 (FUN_004d0eb0): up over cHitPar3 frames, then cHitPar1 bounces at cHitPar2 % each.
                    const auto& [bounces, keep, frames] = missile_info.clt_hit_pars;
                    if (missile_info.clt_hit == 53) boulder.motion.toss = { 0, std::max(frames, 1), 0, false, bounces, keep };
                }
                break;
            default: break;
        }
    }

// Cast by the player (FUN_005cf010 on a player unit), it needs its
// FUN_00644b10 cost in mana (Prayer: (16 + 3 x (lvl - 1)) << 4, 256ths)
// or heals nothing, and takes the cost off it (FUN_0056c110) when it
// healed someone; the merc's costs nothing. A player's pulse with a
// cost sets state 0x55 (nomanaregen, FUN_00639db0) when it healed, else
// clears it (Hero::no_mana_regen).
auto Fight::prayer_pulse(const d2d::rules::Skill& skill, int lvl, const d2d::rules::CalcEnv& env, float from_x, float from_y, bool player_cast) -> void {
        using namespace d2d::d2s;
        auto& values = actor->character.stats.values;
        // FUN_005cf010: a player's aura costs FUN_00644b10 (mana_formula, no
        // minmana floor); with less mana its stats stay 0.
        const int cost = player_cast ? d2d::rules::mana_formula(skill, lvl) : 0;
        // Short of it, nothing heals, so the pulse clears state 0x55 (0x5cf262).
        if (values[kMana] < cost) { actor->no_mana_regen = false; return; }
        // The caster itself takes the aurastats (FUN_0056b740, 0x5cf143) with no radius, town or filter test; every
        // other unit by FUN_0056b7e0 (0x5cf224, check_no_aura = 1): a radius over 0, its whole subtile in the
        // circle (area_reach), the aurafilter (Prayer's 0x12003: a living player or a monster of the caster's
        // side, none in a town) and no MonStats noAura. So the player's pets heal with the player and the merc.
        const int radius = d2d::rules::eval_calc(game_data->skills, skill.aurarange, env, skill.id, lvl);
        const int origin_x = int(std::floor(from_x * 5)), origin_y = int(std::floor(from_y * 5));
        const auto walks = [&](const Monster& unit) {
            return radius > 0 && d2d::rules::area_reach(unit.unit.x.subtile() - origin_x, unit.unit.y.subtile() - origin_y, radius)
                   && filter_takes(skill.aura_filter, unit, from_x, from_y, true) && !game_data->monsters.types[std::size_t(unit.type)].no_aura;
        };
        const bool player_walks = player_cast || (radius > 0 && d2d::rules::area_reach(actor->player.x.subtile() - origin_x, actor->player.y.subtile() - origin_y, radius)
                                                  && player_takes(skill.aura_filter, actor->player.x, actor->player.y, dead(), true, from_x, from_y));
        const bool merc_walks = actor->merc && actor->merc->alive() && (!player_cast || walks(*actor->merc));
        int changed = 0;   // FUN_005cedc0's count (+0x40): a unit whose life it moved
        for (std::size_t i = 0; i < skill.aurastat.size(); ++i) {
            if (skill.aurastat[i] != kLife) continue;
            const std::int64_t heal = d2d::rules::eval_calc(game_data->skills, skill.aura_calc[i], env, skill.id, lvl);   // 256ths
            if (player_walks) {
                const auto life = std::min(values[kMaxLife], values[kLife] + heal);
                if (life != values[kLife]) { values[kLife] = life; ++changed; }
            }
            if (merc_walks) {
                const int hit_points = std::min(merc_max_life(), actor->merc->hit_points + int(heal >> 8));
                if (hit_points != actor->merc->hit_points) { actor->merc->hit_points = hit_points; ++changed; }
            }
            for (auto& pet : actor->pets) {
                if (pet.where != level || !walks(pet.monster)) continue;
                const int life = int(std::min<std::int64_t>(pet.monster.max_life_fine(), pet.monster.life_fine() + heal));
                if (life == pet.monster.life_fine()) continue;
                pet.monster.set_life_fine(life);
                ++changed;
            }
        }
        // Something healed: FUN_0056c110(caster, cost) takes the cost off its
        // mana (there's enough: checked above), off its life in state 0x72 (FUN_005d2b60).
        // With the cost, state 0x55 (nomanaregen) goes on with it
        // (FUN_00639db0(caster, 0x55, 1), 0x5cf244), else off (0x5cf265).
        if (cost > 0 && changed > 0) {
            if (blood_mana()) (void)blood_pay(cost);
            else values[kMana] -= cost;
        }
        if (cost > 0) actor->no_mana_regen = changed > 0;
    }

// The aura's pulse, every perdelay ticks while it's on: a friendly
// one's hitpoints heal the player (Prayer: edns, 256ths); an enemy one
// (srvdofunc 66, FUN_005cf3a0; 81, FUN_005d0920) strikes each monster
// within aurarangecalc subtiles that its aurafilter takes (FUN_0056b7e0
// -> FUN_0056b3e0, aura_takes: Sanctuary undead only, Holy Freeze no
// prime evil) with the skill's element (FUN_0056e0c0, the mastery in;
// Holy Fire, Holy Shock, Holy Freeze's cold) — its aurastats ride the
// target state (+0x82) and target_of (and monster_states, Holy Freeze's
// slow) applies them while the monster is in range and its aurafilter
// takes it (enemy_auras). A pulse's next is aura_due
// (rules::aura_next_frame). A cost (Sanctuary's) is paid only for a
// target state put.

// Redemption's callback (FUN_005d0d70) is aura_pulse's own; the rest of
// do 66 share FUN_005cf2a0.
auto Fight::aura_pulse(std::uint32_t now_ms) -> void {
        // The merc's own (an Act 2 merc's Prayer), on its own clock.
        if (const auto* merc_skill = actor->merc && actor->merc->alive() && actor->merc_aura > 0 ? game_data->skills.get(actor->merc_aura) : nullptr;
            merc_skill && merc_skill->aura && now_ms >= actor->merc_aura_next) {
            for (std::size_t k = 0; k < actor->merc_ids.size(); ++k)
                if (actor->merc_ids[k] == actor->merc_aura && actor->merc_levels[k] > 0) {
                    actor->merc_aura_next = aura_due(*merc_skill, actor->merc_levels[k], now_ms);
                    const auto merc_env = merc_calc_env();
                    if (merc_skill->srvdofunc == ServerDoFunction::kFriendlyAura) prayer_pulse(*merc_skill, actor->merc_levels[k], merc_env, actor->merc->unit.x, actor->merc->unit.y);
                    else enemy_pulse(*merc_skill, actor->merc_levels[k], merc_env, actor->merc->unit.x, actor->merc->unit.y, {}, merc_foe_id(), now_ms);   // its Holy Freeze
                }
        }
        if (const auto* skill = game_data->skills.get(actor->aura); skill && skill->aura && now_ms >= actor->aura_next && !dead())
            if (const int lvl = skill_level ? skill_level(actor->aura) : 1; lvl >= 1) {
                actor->aura_next = aura_due(*skill, lvl, now_ms);
                player_aura_pulse(*skill, lvl, now_ms);
            }
        gear_aura_frame(now_ms);
    }

// The player's aura's do function at `lvl`: its own (aura_pulse) or its gear's (gear_aura_pulse).
auto Fight::player_aura_pulse(const d2d::rules::Skill& skill_row, int lvl, std::uint32_t now_ms) -> void {
        const auto* skill = &skill_row;
        const auto env = calc_env();
        if (skill->srvdofunc == ServerDoFunction::kFriendlyAura) {
            prayer_pulse(*skill, lvl, env, actor->player.x, actor->player.y, true);
            return;
        }
        if (skill->srvdofunc == ServerDoFunction::kRedemption) {
            redemption_pulse(*skill, lvl, false, now_ms);
            return;
        }
        const std::array<int, 4> pierce{ int(actor->psum[d2d::d2s::kPassiveFirePierce]), int(actor->psum[d2d::d2s::kPassiveLightningPierce]), int(actor->psum[d2d::d2s::kPassiveColdPierce]), int(actor->psum[d2d::d2s::kPassivePoisonPierce]) };
        // FUN_005cf3a0's cost (FUN_00644b10: Sanctuary's one point): skipped in town
        // (0x5cf4fa..0x5cf508); out of town the target state's aurastats are made only
        // with the mana in hand, and the cost is paid (FUN_0056c110) with nomanaregen
        // (0x55) on only when the pulse put that state on a unit (FUN_005cedc0's count,
        // +0x40); else 0x55 goes off. Sanctuary has no target state (+0x82 -1), so it
        // never pays.
        if (const int cost = cost_of(*skill, lvl); cost > 0 && skill->srvdofunc == ServerDoFunction::kEnemyAura && !in_town(level)) {
            auto& values = actor->character.stats.values;
            const bool afford = (blood_mana() ? values[d2d::d2s::kLife] : values[d2d::d2s::kMana]) >= cost;
            const bool target_stats = !skill->auratarget.empty() && std::ranges::any_of(std::views::iota(std::size_t(0), skill->aurastat.size()), [&](std::size_t slot) {
                return skill->aurastat[slot] >= 0 && calc(*skill, skill->aura_calc[slot], lvl) != 0;
            });
            const int reach = calc(*skill, skill->aurarange, lvl);
            const int origin_x = actor->player.x.subtile(), origin_y = actor->player.y.subtile();
            const bool took = afford && target_stats && reach > 0 && std::ranges::any_of(monsters, [&](const Monster& monster) {
                return d2d::rules::area_reach(monster.unit.x.subtile() - origin_x, monster.unit.y.subtile() - origin_y, reach)
                    && aura_takes(*skill, monster, actor->player.x, actor->player.y, monster.align == 2);
            });
            if (took) {
                if (blood_mana()) (void)blood_pay(cost);
                else values[d2d::d2s::kMana] -= cost;
            }
            actor->no_mana_regen = took;
        }
        enemy_pulse(*skill, lvl, env, actor->player.x, actor->player.y, pierce, player_foe_id(), now_ms);
    }

// Do 19 (FUN_005b0940: radamentdeath): with 24 to 2 frames of its range left each corpse Redemption (0x7c) would take at
// level 1 round it is redeemed on that skill's chance, rand(100) on the missile's seed (FUN_005ad8f0), with 1 left surely
// (FUN_005ad910); the life and mana would go to the missile (FUN_005d0c40).
auto Fight::radament_redeems(std::uint32_t now_ms) -> void {
        const auto* redemption = skill_named("Redemption");
        if (!redemption || in_town(level)) return;
        const auto calc_at = [&](const d2d::rules::Calc& expr) { return d2d::rules::eval_calc(game_data->skills, expr, {}, redemption->id, 1); };
        for (auto& missile : missiles) {
            if (!missile.info || missile.info->srv_do != 19 || now_ms >= missile.dies) continue;
            const int left = int((missile.dies - now_ms) / 40), radius = calc_at(redemption->aurarange), chance = calc_at(redemption->calc[0]);
            if (left < 1 || left > 24 || radius <= 0) continue;
            const int at_x = int(std::floor(missile.x * 5)), at_y = int(std::floor(missile.y * 5));
            for (auto& monster : monsters) {
                if (monster.type < 0 || std::size_t(monster.type) >= game_data->monsters.types.size()) continue;
                const auto* type_info = &game_data->monsters.types[std::size_t(monster.type)];
                if (type_info->no_aura || monster.alive() || monster.mode != "DD" || !type_info->corpse_sel || monster.corpse_used || monster.shatter) continue;
                if (!d2d::rules::area_reach(monster.unit.x.subtile() - at_x, monster.unit.y.subtile() - at_y, radius)
                    || !aura_takes(*redemption, monster, missile.x, missile.y, monster.align == 2)) continue;
                if (left != 1 && missile.seed && int((*missile.seed)(100)) >= chance) continue;
                monster.corpse_used = true;
                redeemed_look(monster, now_ms);
            }
        }
    }

// Redemption (do 82, FUN_005d0e90 -> FUN_0056b7e0 -> FUN_005d0d70), the player's own or a gear aura's (the merc's
// from the merc, FUN_0056f7f0 with it the caster): skipped in town (0x5d0fd9); FUN_0056b7e0 walks units within
// integer-subtile aurarange (none when radius <= 0) passing aurafilter (0x1102, 0 -> 0x583) and !no_aura
// (check_no_aura = 1 at 0x5d1004); FUN_005d0d70 gates on FUN_006456d0 (usable, unshattered corpse with MonStats2
// corpseSel) before rolling calc1 % on the caster's seed (FUN_0045c390) and setting its life to calc2 more and its
// mana (stat 8) to calc3 more, each at most its maximum (d2d_unit_max_life, d2d_unit_max_mana).
auto Fight::redemption_pulse(const d2d::rules::Skill& skill, int lvl, bool merc, std::uint32_t now_ms) -> void {
        using namespace d2d::d2s;
        if (in_town(level) || (merc && !actor->merc)) return;
        const d2d::rules::CalcEnv env = merc ? merc_calc_env() : calc_env();
        const auto calc_at = [&](const d2d::rules::Calc& expr) { return d2d::rules::eval_calc(game_data->skills, expr, env, skill.id, lvl); };
        const int radius = calc_at(skill.aurarange);
        if (radius <= 0) return;
        const UnitState& caster = merc ? actor->merc->unit : actor->player;
        auto& seed = merc ? actor->merc->seed : actor->seed;
        const int origin_x = caster.x.subtile(), origin_y = caster.y.subtile();
        for (auto& monster : monsters) {
            if (monster.type < 0 || std::size_t(monster.type) >= game_data->monsters.types.size()) continue;
            const auto& type_info = game_data->monsters.types[std::size_t(monster.type)];
            if (type_info.no_aura || monster.alive() || monster.mode != "DD" || !type_info.corpse_sel || monster.corpse_used || monster.shatter) continue;
            if (!d2d::rules::area_reach(monster.unit.x.subtile() - origin_x, monster.unit.y.subtile() - origin_y, radius)
                || !aura_takes(skill, monster, caster.x, caster.y, monster.align == 2)) continue;
            if (int(seed(100)) >= calc_at(skill.calc[0])) continue;
            monster.corpse_used = true;
            redeemed_look(monster, now_ms);
            const std::int64_t life = std::int64_t(calc_at(skill.calc[1])) << 8, mana = std::int64_t(calc_at(skill.calc[2])) << 8;
            if (merc) {
                const std::int64_t max_life = std::int64_t(merc_max_life()) << 8;
                actor->merc->set_life_fine(int(std::min(max_life, std::int64_t(actor->merc->life_fine()) + life)));
                actor->merc_mana = std::min(merc_max_mana(), actor->merc_mana + mana);
            } else {
                auto& values = actor->character.stats.values;
                values[kLife] = std::min(values[kMaxLife], values[kLife] + life);
                values[kMana] = std::min(values[kMaxMana], values[kMana] + mana);
            }
        }
    }

auto Fight::enemy_pulse(const d2d::rules::Skill& skill, int lvl, const d2d::rules::CalcEnv& env, float x, float y, const std::array<int, 4>& pierce, int striker, std::uint32_t now_ms) -> void {
        if ((skill.srvdofunc != ServerDoFunction::kEnemyAura && skill.srvdofunc != ServerDoFunction::kHolyFreeze) || skill.etype < 0 || skill.etype > 4) return;
        // FUN_005cf3a0 (0x5cf4fa..0x5cf508) and FUN_005d0920 (0x5d0a80..0x5d0a8e):
        // in town, return before FUN_0056e0c0 rolls caster->seed or FUN_0056b7e0 walks.
        if (in_town(level)) return;
        // A kill by the merc's pulse is the merc's: FUN_0057c6c0 raises event 9 on the striker, the merc, so its
        // gear's kill events (kill_events: heal after kill on its life) and its exp share go by merc_blow.
        struct Keep { bool& flag; bool was; ~Keep() { flag = was; } } keep{ merc_blow, merc_blow };
        merc_blow = striker == merc_foe_id();
        const auto damage = d2d::rules::MissileDamage{ .etype = skill.etype,
                                                   .elo = d2d::rules::elem_damage(game_data->skills, skill, env, lvl, false, 0, true),
                                                   .ehi = d2d::rules::elem_damage(game_data->skills, skill, env, lvl, true, 0, true),
                                                   .elen = d2d::rules::elem_length(game_data->skills, skill, env, lvl) };
        // Holy Freeze's callback (FUN_005d07c0) gates on MonStats.coldeffect[difficulty] < 0
        // (0x5d0811..0x5d081d) before applying damage or rolling shatter (state 107) on the
        // monster's seed (rand % 100 < 20, deadCol or not). Its element is FUN_0056e0c0's on
        // the aura's owner's seed (FUN_005d0920: the caster's), once a pulse before the walk,
        // in range or not: every unit struck takes that roll.
        auto& seed = striker == merc_foe_id() && actor->merc ? actor->merc->seed : actor->seed;
        d2d::rules::MissileRoll roll;
        roll.element = d2d::rules::aura_element_roll(damage.elo, damage.ehi, seed);
        const int radius = d2d::rules::eval_calc(game_data->skills, skill.aurarange, env, skill.id, lvl);
        if (radius <= 0) return;
        // FUN_0056b7e0 compares squared integer-subtile distance (FUN_006492a0).
        const int origin_x = int(std::floor(x * 5)), origin_y = int(std::floor(y * 5));
        for (std::size_t i = 0; i < monsters.size(); ++i) {
            const auto& monster = monsters[i];
            if (monster.type < 0 || std::size_t(monster.type) >= game_data->monsters.types.size()) continue;
            if (skill.srvdofunc == ServerDoFunction::kHolyFreeze) {
                const auto& type_info = game_data->monsters.types[std::size_t(monster.type)];
                if (type_info.diff[std::size_t(std::clamp(monster.difficulty, 0, 2))].cold_effect >= 0) continue;
            }
            if (d2d::rules::area_reach(monster.unit.x.subtile() - origin_x, monster.unit.y.subtile() - origin_y, radius)
                && aura_takes(skill, monster, x, y, monster.align == 2)) {
                if (monster.align != 2)   // FUN_0057c6c0 0x57c6d5 hostility gate
                    land(i, d2d::rules::missile_blow(damage, target_of(i, true, now_ms), pierce, seed, { .hit = true }, &roll), true, now_ms, striker);
                if (skill.srvdofunc == ServerDoFunction::kHolyFreeze) monsters[i].shatter = monsters[i].seed.next() % 100 < 20;
            }
        }
    }

// A monster here is no side of the player's, so a friendly aura's never
// does (0x12003 needs an ally: FUN_00554de0). (from_x, from_y): the
// walk's own unit, where the line (0x200) starts.
auto Fight::aura_takes(const d2d::rules::Skill& skill, const Monster& monster, float from_x, float from_y, bool ally) const -> bool {
        return filter_takes(skill.aura_filter, monster, from_x, from_y, ally);
    }

// 0x20000 (in melee, FUN_00622c40) and 0x80000 (not in state 0x56)
// aren't filled in: none of 1.14d's 357 Skills.txt rows has either in
// its aurafilter, nor do the two filters written out here (0xa783,
// 0x8783).
// `ally`: the monster is the caster's side (FUN_00554de0 stands a monster for its owner: a pet of the party).
auto Fight::filter_takes(std::uint32_t filter, const Monster& monster, float from_x, float from_y, bool ally) const -> bool {
        if (monster.type < 0 || std::size_t(monster.type) >= game_data->monsters.types.size()) return false;
        const auto& type_info = game_data->monsters.types[std::size_t(monster.type)];
        const bool npc = std::size_t(monster.type) < game_data->mon_is_npc.size() && game_data->mon_is_npc[std::size_t(monster.type)];
        return d2d::rules::aura_walk_takes(filter, { .dead = !monster.alive() && monster.mode == "DD", .dying = !monster.alive() && monster.mode != "DD",
                                                     .undead = type_info.undead, .boss = type_info.boss_column, .prime_evil = type_info.prime_evil,
                                                     .ally = ally, .npc = npc, .unit_flag_4 = monster.targetable(), .unit_flag_8 = monster.targetable(),
                                                     .in_town = in_town(level), .clear_line = filter_line(filter, from_x, from_y, monster.unit.x, monster.unit.y) });
    }

auto Fight::player_takes(std::uint32_t filter, float x, float y, bool dead, bool ally, float from_x, float from_y) const -> bool {
        return d2d::rules::aura_walk_takes(filter, { .player = true, .dead = dead, .ally = ally, .in_town = in_town(level), .clear_line = filter_line(filter, from_x, from_y, x, y) });
    }

// The line (0x200) only when asked: FUN_0064e260 from the walk's unit to it, mask 4, as in_reach's.
auto Fight::filter_line(std::uint32_t filter, float from_x, float from_y, float to_x, float to_y) const -> bool {
        if ((filter & d2d::rules::aura_filter::kClearLine) == 0 || !level) return true;
        auto sub = [](float cells) { return int(std::floor(cells * 5)); };
        const auto wall = [this](int at_x, int at_y) { return level->blocked((float(at_x) + 0.5f) / 5, (float(at_y) + 0.5f) / 5, 0x04); };
        return !d2d::rules::sight_blocked(sub(from_x), sub(from_y), 0, sub(to_x), sub(to_y), 0, wall);
    }

// The player's aura or one of its gear's (the merc's gear's from the merc).
auto Fight::in_aura(const Monster& monster) -> bool {
        const auto over = [&](const d2d::rules::Skill& skill, int lvl, const d2d::rules::CalcEnv& env, const auto& holder) {
            const int radius = d2d::rules::eval_calc(game_data->skills, skill.aurarange, env, skill.id, lvl);
            return radius > 0 && d2d::rules::area_reach(monster.unit.x.subtile() - holder.x.subtile(), monster.unit.y.subtile() - holder.y.subtile(), radius)
                && aura_takes(skill, monster, holder.x, holder.y, monster.align == 2);
        };
        const auto env = calc_env();
        if (const auto* skill = game_data->skills.get(actor->aura); skill && skill->aura && over(*skill, skill_level ? skill_level(actor->aura) : 1, env, actor->player)) return true;
        return std::ranges::any_of(actor->gear_auras, [&](const Hero::GearAura& worn) {
            const auto* skill = worn.on() ? game_data->skills.get(worn.skill) : nullptr;
            if (!skill) return false;
            if (!worn.merc) return over(*skill, worn.level, env, actor->player);
            return actor->merc && over(*skill, worn.level, merc_calc_env(), actor->merc->unit);
        });
    }

// Monster i as the player's blows see it: an enemy aura's aurastats
// while it's in range (Conviction: resistances and defense down;
// resistances 36 physical, 37 magic, 39 fire, 41 lightning, 43 cold,
// 45 poison, 171 defense %).

// A cut to a resistance of 100 or more counts a fifth
// (FUN_005c3540, apply_target_stats); Holy Freeze's slow is the
// monster's (monster_states).
auto Fight::target_of(std::size_t monster_index, bool enemy_auras_over, std::uint32_t now_ms) -> d2d::rules::Target {
        auto target = monsters[monster_index].target(*game_data);
        target.takes_blow = monsters[monster_index].takes_blow();
        const auto base = target.res;
        // Its curse and cry (Amplify Damage, Lower Resist, Decrepify, Battle
        // Cry, Inner Sight, Cloak of Shadows) and self state (Chilling
        // Armor's skill_armor_percent): their aurastats as the aura's.
        std::vector<const Monster::SkillState*> effects{ &monsters[monster_index].curse };
        for (const auto& held : monsters[monster_index].states) effects.push_back(&held);
        effects.push_back(&monsters[monster_index].self_state);   // after the cries, as before: its % on their flat armor
        // `now_ms` given: a state ended by then (now >= until, as monster_states ends it) counts no more, though
        // monster_states takes it off later in the frame.
        for (const auto* effect : effects)
            if (const auto* skill = effect->skill >= 0 && (now_ms == 0 || now_ms < effect->until) ? game_data->skills.get(effect->skill) : nullptr)
                apply_target_stats(*skill, effect->level, target, base);
        // The enemy auras over it (the player's, the merc's): not over one on the player's side (Conviction's
        // aurafilter 0xa583 has the enemies-only 0x8000).
        if (enemy_auras_over)
            for (const auto& aura : enemy_auras(monsters[monster_index])) apply_target_stats(*aura.skill, aura.level, target, base, &aura.env);
        return target;
    }

// The same under the merc's blow: a MonStats boss (+0xc & 0x40) takes the game's
// HireableBossDamagePercent (FUN_0057c060).
auto Fight::merc_target(std::size_t monster_index) -> d2d::rules::Target {
        auto target = target_of(monster_index);
        target.life_steal_divisor = target.mana_steal_divisor = 1;   // a hireling's leech, every record of its: no divisor (FUN_0057c420)
        if (const int type = monsters[monster_index].type; type >= 0 && game_data->monsters.types[std::size_t(type)].boss_column)
            target.pair_pct = game_data->hireling_boss_pct[std::size_t(std::clamp(game_difficulty, 0, 2))];
        return target;
    }

auto Fight::apply_target_stats(const d2d::rules::Skill& skill_row, int lvl, d2d::rules::Target& target, const std::array<int, 6>& base, const d2d::rules::CalcEnv* aura_env) -> void {
        const auto* skill = &skill_row;
        const auto env = aura_env ? *aura_env : calc_env();
        // FUN_005c3540: a lowering of a resistance whose base is 100 or more
        // (before any curse) counts a fifth, truncated toward 0.
        const auto lowered = [&base](std::size_t type, int value) { return value < 0 && base[type] >= 100 ? value / 5 : value; };
        for (std::size_t k = 0; k < skill->aurastat.size(); ++k) {
            const int value = d2d::rules::eval_calc(game_data->skills, skill->aura_calc[k], env, skill->id, lvl);
            switch (skill->aurastat[k]) {
                case 36: target.res[0] += lowered(0, value); break;  case 37: target.res[1] += lowered(1, value); break;
                case 39: target.res[2] += lowered(2, value); break;  case 41: target.res[3] += lowered(3, value); break;
                case 43: target.res[4] += lowered(4, value); break;  case 45: target.res[5] += lowered(5, value); break;
                case 171: target.armor_class += target.armor_class * value / 100; break;
                case 31: target.armor_class = std::max(target.armor_class + value, 0); break;   // Inner Sight's armorclass
                default: break;
            }
        }
    }

}  // namespace d2d::game
