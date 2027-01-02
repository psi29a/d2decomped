// SPDX-License-Identifier: GPL-3.0-or-later
// d2d.statehash/1: the walk of the World that writes the canonical word stream (state_hash.hpp). A field added to
// the World that is not written here is NOT in the hash: nothing guards it (tests/game/test_state_hash.cpp checks
// the fields below one by one; the list of what is not covered is in state_hash.hpp).
#include "ai/units.hpp"
#include "state_hash.hpp"
#include "world_trade.hpp"

#include <ai.hpp>
#include <character.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level.hpp>
#include <loot.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <vendor.hpp>
#include <world.hpp>

#include <algorithm>
#include <bit>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <format>
#include <string_view>
#include <tuple>
#include <type_traits>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::game {

namespace {

using game::Monster;
using game::Missile;
using game::UnitState;

constexpr std::uint64_t kBasis = 0xcbf29ce484222325ull;
constexpr std::uint64_t kPrime = 0x100000001b3ull;

constexpr std::uint64_t tag_word(const char (&name)[9]) {
    std::uint64_t word = 0;
    for (int i = 0; i < 8; ++i) word |= std::uint64_t(std::uint8_t(name[i])) << (8 * i);
    return word;
}

class Stream {
public:
    explicit Stream(std::uint32_t start_ms) : start_(start_ms) {}

    void begin(std::string_view name, std::uint64_t tag) {
        end();
        name_ = name;
        section_ = kBasis;
        open_ = true;
        word(tag);
    }
    void end() {
        if (open_) sections.push_back({ name_, section_ });
        open_ = false;
    }
    void word(std::uint64_t value) {
        for (int shift = 0; shift < 64; shift += 8) {
            const std::uint8_t byte = std::uint8_t((value >> shift) & 0xff);
            total_ = (total_ ^ byte) * kPrime;
            section_ = (section_ ^ byte) * kPrime;
            bytes.push_back(char(byte));
        }
    }
    void u(std::uint64_t value) { word(value); }
    void i(std::int64_t value) { word(std::uint64_t(value)); }
    void b(bool value) { word(value ? 1 : 0); }
    void f(float value) { word(std::bit_cast<std::uint32_t>(value)); }       // bit pattern, never rounded
    void d(double value) { word(std::bit_cast<std::uint64_t>(value)); }
    // A time in ms relative to the run's start; 0 stays "never set" (it is not a time).
    // ~0u is the other sentinel ("never", e.g. Hero::storm_next): written as it is, not shifted by the start.
    void t(std::uint32_t value) { word(value == 0 ? 0xffffffff00000000ull : value == ~0u ? ~0ull : std::uint64_t(std::uint32_t(value - start_))); }
    // A time where ~0 means "never" (a time stamp of its own).
    // A frame number of the client clock (the clock's ms / 40, so it counts from the clock's origin): relative to the start's frame.
    void frame(int value) { i(value < 0 ? value : value - int(start_ / 40)); }
    // A clock frame that is 0 while unset: unset is its own word (not a frame, so not the start's own frame), anything else is relative to the start.
    void frame_or_unset(int value) { value == 0 ? word(0xffffffff00000000ull) : frame(value); }
    void tn(std::uint32_t value) { word(value == ~0u ? ~0ull : std::uint64_t(std::uint32_t(value - start_))); }
    void s(std::string_view text) {
        word(text.size());
        for (std::size_t at = 0; at < text.size(); at += 8) {
            std::uint64_t packed = 0;
            for (std::size_t k = 0; k < 8 && at + k < text.size(); ++k) packed |= std::uint64_t(std::uint8_t(text[at + k])) << (8 * k);
            word(packed);
        }
    }
    void fine(const game::Fine& value) { word(value.raw); }
    void rng(const d2d::rules::Rng& value) { word(value.low); word(value.high); }
    void level(const game::Level* value) { i(value ? value->id : -1); }
    void count(std::size_t size) { word(size); }

    const game::GameData* data = nullptr;   // set by hash_state: put_monster_more reads a monster's AI name
    std::vector<SectionDigest> sections;
    std::string bytes;
    [[nodiscard]] std::uint64_t total() const { return total_; }

private:
    std::uint32_t start_;
    std::uint64_t total_ = kBasis, section_ = kBasis;
    std::string name_;
    bool open_ = false;
};

template <class Map>
auto by_level_id(const Map& map) {
    using Value = typename Map::mapped_type;
    std::vector<std::pair<int, const Value*>> sorted;
    for (const auto& [level, value] : map) sorted.emplace_back(level ? level->id : -1, &value);
    std::ranges::sort(sorted, {}, &std::pair<int, const Value*>::first);
    return sorted;
}

void put_item(Stream& out, const d2d::d2s::Item& item) {
    out.s(item.code);
    for (const int value : { item.location, item.slot, item.column, item.row, item.panel, item.quality, item.ilvl, item.defense, item.quantity,
                              item.sockets, item.durability, item.max_durability, item.set_id, item.unique_id, item.qsub, item.picture,
                              item.prefix, item.suffix, item.rare1, item.rare2, item.runeword_id, item.id, item.set_on, item.replenish_in,
                              item.ethereal_mods, item.version, item.class_affix, item.quest_difficulty })
        out.i(value);
    for (const int value : item.affixes) out.i(value);
    out.u((item.identified ? 1u : 0) | (item.socketed ? 2u : 0) | (item.ethereal ? 4u : 0) | (item.personalized ? 8u : 0) |
          (item.runeword ? 16u : 0) | (item.simple ? 32u : 0) | (item.wielded ? 64u : 0) | (item.seed_kept ? 128u : 0));
    out.u(item.uid);
    out.u(item.seed_low);
    out.u(item.seed_high);
    out.s(item.owner);
    for (const auto* props : { &item.props, &item.set_props }) {
        out.count(props->size());
        for (const auto& prop : *props) { out.i(prop.stat); out.i(prop.param); out.i(prop.value); }
    }
    out.count(item.socketed_items.size());
    for (const auto& socketed : item.socketed_items) put_item(out, socketed);
}

void put_items(Stream& out, const std::vector<d2d::d2s::Item>& items) {
    out.count(items.size());
    for (const auto& item : items) put_item(out, item);
}

void put_players_list(Stream& out, const d2d::rules::quest::Players& list) { out.i(list.count); for (int at = 0; at < list.count; ++at) out.i(list.ids[std::size_t(at)]); }

// A player's trade (world_trade.hpp), its backup's items and hands too.
void put_trade(Stream& out, const PlayerTrade& trade) {
    out.i(int(trade.state)); out.i(trade.with); out.i(trade.gold); out.u(trade.revision); out.i(trade.walk);
    for (const auto& when : { trade.locked_until, trade.ended_at, trade.notice_at }) { out.b(when.has_value()); if (when) out.t(*when); }
    out.b(trade.backup.has_value());
    if (!trade.backup) return;
    put_items(out, trade.backup->items);
    out.b(trade.backup->held.has_value()); if (trade.backup->held) put_item(out, *trade.backup->held);
    out.u(trade.backup->weapon_set); out.u(trade.backup->left_skill); out.u(trade.backup->right_skill); out.u(trade.backup->left_swap); out.u(trade.backup->right_swap);
}

void put_store(Stream& out, const d2d::rules::Store& store) {
    out.i(store.npc); out.i(store.vendor); out.i(store.tab); out.i(store.hc_idx); out.s(store.npc_id); out.i(store.mode);
    for (const auto& page : store.tabs) put_items(out, page);
    for (const bool pressed : store.pressed) out.b(pressed);
    out.count(store.perm.size()); for (const auto& code : store.perm) out.s(code);
    out.b(store.gamble); out.i(store.reduced);
}

void put_unit(Stream& out, const UnitState& unit) {
    out.fine(unit.x);
    out.fine(unit.y);
    out.i(unit.dir);
    out.u(unit.facing.now); out.u(unit.facing.goal); out.i(unit.facing.step);
    out.b(unit.turns_on); out.b(unit.walking); out.b(unit.greets); out.u(unit.next); out.t(unit.wait_until); out.b(unit.filed);
    out.t(unit.mode_ms); out.i(unit.rate_pct); out.t(unit.stuck_since);
    out.f(unit.goal_x); out.f(unit.goal_y);
    out.i(unit.room_seen); out.level(unit.room_level); out.u(unit.room_stamp); out.u(unit.made_stamp);
    out.i(unit.budget); out.i(unit.path_points); out.u(unit.path_word); out.b(unit.to_unit); out.u(unit.path_type); out.u(unit.path_steps);
    out.b(unit.hidden); out.b(unit.alert); out.s(unit.mode); out.u(unit.says); out.i(unit.shot_at);
    out.count(unit.path.size());
    for (const auto& [x, y] : unit.path) { out.f(x); out.f(y); }
    const auto& brain = unit.brain;   // a town NPC's AI commands (P3b)
    out.b(brain.homed); out.i(brain.home_x); out.i(brain.home_y);
    out.i(brain.linger_x); out.i(brain.linger_y); out.i(brain.linger_count); out.i(brain.linger_stand);
    out.i(brain.special_mode); out.i(brain.special_x); out.i(brain.special_y); out.i(brain.special_tries);
    out.i(brain.held); out.i(brain.greeted); out.frame_or_unset(brain.guard_frame); out.b(brain.listed);
}

void put_state(Stream& out, const Monster::SkillState& state) {
    out.i(state.skill); out.i(state.level); out.t(state.until); out.b(state.swaps);
}


// Slice 7 of P3b: a monster's AI state words, move and path state, skill motion (leap, whirl, breath, sequence), the
// quest-unit fields. Times are relative to the start; death_seq relative to the process-wide death counter.
void put_monster_more(Stream& out, const Monster& monster) {
    // ai_state is overloaded; only a nest's holds a clock frame (its first think, ThinkCtx::nest), command_until is a Cry Help frame.
    // GargoyleTrap is left raw: after a shot its ai_state holds a scratch duration, in the field of its nest frame.
    const auto type = std::size_t(monster.type);
    const bool nest = out.data && type < out.data->monsters.types.size()
        && (out.data->monsters.types[type].ai_name == "FoulCrowNest" || out.data->monsters.types[type].ai_name == "Sarcophagus");
    if (nest) out.frame_or_unset(monster.ai_state); else out.i(monster.ai_state);
    out.frame_or_unset(monster.command_until);
    for (const int value : { monster.ai_state2, monster.ai_state3, monster.ai_command, monster.skill_unit, monster.command_foe, monster.command_corpse, monster.impregnate_skill, monster.seq_done, monster.mosquito_bites, monster.mosquito_target, monster.seq_frame, monster.charging, monster.diab_run, monster.bound, monster.leap_target, monster.leap_hold_row, monster.seq_shift_ms, monster.whirl_row, monster.whirl_last, monster.move_pct, monster.breath, monster.armor_pool, monster.baal_wave, monster.point_x, monster.point_y, monster.special, monster.variant, monster.skill_x, monster.skill_y, monster.own_level, monster.own_max_life, monster.own_max_life_frac, monster.walk_pct, monster.reanimate_row, monster.reanimate_for, monster.aura, monster.aura_lvl, monster.aura_dmg, monster.aura_th, monster.aura_rate, monster.mana_lo, monster.mana_hi, monster.spc_to_hit, monster.area, monster.step, monster.budget, monster.end_x, monster.end_y, monster.next_path_type, monster.next_path_steps, monster.mode_start_rate, monster.pet_serial, monster.cage, monster.name_seed })
        out.i(value);
    for (const bool value : { monster.quest_think, monster.struck_event, monster.impregnated, monster.seq_once, monster.fire_hit_landed, monster.leaping, monster.nesting, monster.whirl, monster.breath_state, monster.has_point, monster.armored, monster.greeted, monster.asleep, monster.baal_leaves, monster.baal_in, monster.other, monster.half_freeze, monster.in_aura, monster.sighted, monster.force_sight, monster.preset, monster.fx_done, monster.classic })
        out.b(value);
    for (const float value : { monster.leap_from_x, monster.leap_from_y, monster.leap_to_x, monster.leap_to_y, monster.leap_pace })
        out.f(value);
    for (const std::uint32_t value : { monster.regen_from, monster.corpse_hide_at, monster.diab_run_ms, monster.leap_until, monster.leap_takeoff, monster.whirl_ms, monster.breath_until, monster.breath_next, monster.aura_next, monster.just_hit_until })
        out.t(value);
    out.b(monster.death_seq != 0); out.u(monster.death_seq == 0 ? 0 : deaths_started_count() - monster.death_seq);
    for (const bool value : { monster.wussie.portal, monster.wussie.cage_left, monster.wussie.player, monster.wussie.door_broken, monster.wussie.cried, monster.wussie.open_portal, monster.wussie.left })
        out.b(value);
    out.i(monster.wussie.portal_x); out.i(monster.wussie.portal_y); out.i(monster.wussie.player_id);
    for (const bool value : monster.element_on) out.b(value);
    for (const auto* list : { &monster.rand_kind })
        for (const int value : *list) out.i(value);
    for (const auto* list : { &monster.boss_res, &monster.gear_res, &monster.res_cut })
        for (const int value : *list) out.i(value);
    for (const auto value : monster.look) out.u(value);
    out.b(monster.scheduled_older_think_ms.has_value()); out.t(monster.scheduled_older_think_ms.value_or(0));
    out.b(monster.wanderer_spot.has_value()); if (monster.wanderer_spot) { out.i(monster.wanderer_spot->first); out.i(monster.wanderer_spot->second); }
    out.b(monster.chamber_portal.has_value()); if (monster.chamber_portal) { out.i(monster.chamber_portal->first); out.i(monster.chamber_portal->second); }
    out.s(monster.seq_mode); out.s(monster.left_mode);
    out.count(monster.scarab_due.size());
    for (const auto due : monster.scarab_due) out.t(due);
    out.count(monster.steps.size());
    for (const auto& [x, y] : monster.steps) { out.i(x); out.i(y); }
    out.count(monster.path.size());
    for (const auto& [x, y] : monster.path) { out.i(x); out.i(y); }
    out.count(monster.host_states.size());
    for (const auto state : monster.host_states) out.s(state);
    put_unit(out, monster.landing_mark);
}

// A monster's state, its place in a pack's list (FUN_0058f100) included.
void put_monster(Stream& out, const Monster& monster) {
    out.i(monster.id); out.i(monster.type);
    out.rng(monster.seed);
    put_unit(out, monster.unit);
    out.s(monster.mode); out.s(monster.last_mode); out.s(monster.fx_mode); out.s(monster.swing_mode);
    out.i(monster.hit_points); out.i(monster.life_frac); out.i(monster.max_life_frac); out.i(monster.life_fine());
    out.i(monster.align); out.i(monster.row_align); out.i(monster.difficulty); out.i(monster.players); out.i(monster.level_id);
    out.i(monster.chase); out.i(monster.searched); out.i(monster.leader); out.b(monster.leader_lost);
    out.i(monster.party_owner); out.i(monster.party_rank); out.b(monster.hands_on); out.b(monster.list_seq == monster.death_seq); out.i(monster.owner_born); out.i(monster.set_kind); out.i(monster.set_id); out.t(monster.set_until);
    out.b(monster.aware); out.b(monster.struck); out.b(monster.lifeless); out.b(monster.fleeing); out.b(monster.rising);
    out.b(monster.afraid); out.b(monster.wandering); out.b(monster.at_point); out.b(monster.listed);
    out.b(monster.gone); out.b(monster.buried); out.b(monster.aloft); out.b(monster.riding); out.b(monster.killable);
    out.b(monster.corpse_used); out.b(monster.no_exp); out.b(monster.no_drop); out.b(monster.shatter);
    out.t(monster.mode_until); out.t(monster.next_act); out.t(monster.thought_ms); out.t(monster.bolts_at); out.t(monster.fx_at);
    out.t(monster.bolts_due); out.t(monster.killself_at); out.t(monster.rise_at); out.t(monster.laid_until);
    out.b(monster.scheduled_action_ms.has_value()); out.t(monster.scheduled_action_ms.value_or(0));
    out.b(monster.scheduled_anim_position.has_value()); out.u(monster.scheduled_anim_position.value_or(0));
    out.t(monster.scheduled_anim_ms);
    out.d(monster.poison_rate); out.d(monster.bleed_rate); out.d(monster.dot_acc);
    out.t(monster.poison_until); out.t(monster.bleed_until); out.t(monster.chill_until); out.t(monster.stunned_until);
    out.t(monster.frozen_until); out.t(monster.stun_until); out.t(monster.no_heal_until); out.t(monster.slow_until);
    out.i(monster.poison_owner); out.i(monster.bleed_owner); out.i(monster.slow_speed); out.i(monster.slow_rate);
    out.i(monster.dmg_pct); out.i(monster.speed_pct); out.i(monster.reflect_pct); out.i(monster.anim_pct); out.i(monster.attack_pct);
    out.i(monster.hit_class); out.i(monster.struck_by); out.i(monster.skill); out.i(monster.skill_frame);
    out.f(monster.home_x); out.f(monster.home_y);
    out.i(int(monster.boss)); out.i(monster.super); out.i(monster.boss_speed);
    out.count(monster.mods.size());
    for (const int mod : monster.mods) out.i(mod);
    put_state(out, monster.curse); put_state(out, monster.self_state); put_state(out, monster.frenzy);
    out.count(monster.states.size());
    for (const auto& state : monster.states) put_state(out, state);
    out.b(monster.away.has_value()); out.u(monster.away ? monster.away->frame : 0); out.u(monster.away ? monster.away->room : 0);
    put_monster_more(out, monster);
}

void put_missile(Stream& out, const Missile& missile) {
    out.i(missile.info ? missile.info->id : -1);
    out.i(missile.sub ? missile.sub->id : -1);
    out.f(missile.x); out.f(missile.y); out.f(missile.velocity_x); out.f(missile.velocity_y);
    out.i(missile.dir); out.t(missile.born); out.t(missile.dies);
    out.i(missile.owner); out.i(missile.owner_align);
    out.i(missile.min); out.i(missile.max); out.i(missile.attack_rating); out.i(missile.level);
    out.b(missile.friendly); out.i(missile.caster); out.i(missile.skill_share); out.b(missile.by_merc);
    out.i(missile.striker); out.i(missile.pet); out.b(missile.visual_only); out.b(missile.unseen); out.b(missile.healed);
    out.b(missile.seed.has_value()); if (missile.seed) out.rng(*missile.seed);
    out.i(missile.crit ? (*missile.crit ? 2 : 1) : 0);
    out.u(missile.data); out.i(missile.skill); out.i(missile.burst); out.b(missile.row_cloud);
    out.count(missile.struck ? missile.struck->size() : 0);
    if (missile.struck) for (const int hit : *missile.struck) out.i(hit);
    for (const int value : { missile.target, missile.hops, missile.ed_pct, missile.ar_pct, missile.fixed, missile.influence,
                              missile.target_id, missile.anim_rate, missile.motion_z, missile.trail_loops, missile.rider, missile.infected,
                              missile.turn, missile.subtile_x, missile.subtile_y, missile.way_x, missile.way_y, missile.pierce, missile.last_hit,
                              missile.bolt })
        out.i(value);
    out.frame(missile.frame);   // -1 until a burst, then now_ms / 40
    out.f(missile.target_x); out.f(missile.target_y);
    out.i(missile.clt_count[0]); out.i(missile.clt_count[1]);
    out.b(missile.flight_over); out.tn(missile.last_hit_ms);
    out.b(missile.launched); out.b(missile.follow); out.b(missile.wall_maker);
    out.b(missile.aim_at.has_value()); if (missile.aim_at) { out.f(missile.aim_at->first); out.f(missile.aim_at->second); }
    out.b(missile.retarget.has_value()); if (missile.retarget) { out.f(missile.retarget->first); out.f(missile.retarget->second); }
    out.count(missile.route.size());
    for (const auto& [x, y] : missile.route) { out.i(x); out.i(y); }
    // P3b: its own flight state (16.16), the rooms it is in, its area, the shared owner seed.
    const auto& flight = missile.flight;
    out.u(flight.x); out.u(flight.y); out.i(flight.aim_x); out.i(flight.aim_y);
    out.i(flight.velocity); out.i(flight.max_velocity); out.i(flight.accel); out.i(flight.accel_frames);
    out.count(flight.points.size()); for (const auto& [x, y] : flight.points) { out.i(x); out.i(y); }
    out.u(flight.point);
    out.count(flight.crossed.size()); for (const auto& [x, y] : flight.crossed) { out.i(x); out.i(y); }
    out.count(missile.rooms.size()); for (const auto& room : missile.rooms) for (const int value : room) out.i(value);
    out.b(missile.area_radius.has_value()); out.i(missile.area_radius.value_or(0));
    out.b(bool(missile.owner_unit_seed)); if (missile.owner_unit_seed) out.rng(*missile.owner_unit_seed);
}

void put_ground(Stream& out, const game::Loot::GroundItem& ground) {
    out.i(ground.id); out.i(ground.gold); out.f(ground.x); out.f(ground.y);
    out.t(ground.now_ms);
    out.u(ground.expires);   // a frame counter, not milliseconds
    out.b(ground.timed); out.b(ground.asleep); out.i(ground.room);
    out.i(ground.dropped_by); out.i(ground.owner);
    put_item(out, ground.item);
}

void put_curse(Stream& out, const game::Fight::Hero::Curse& curse) {
    out.i(curse.skill); out.i(curse.level); out.t(curse.until); out.i(curse.pick);
}


void put_charge(Stream& out, const game::Fight::Hero::Charge& charge) { out.i(charge.skill); out.i(charge.level); out.i(charge.count); out.t(charge.until); }
void put_self_state(Stream& out, const game::Fight::Hero::SelfState& self) { out.i(self.skill); out.i(self.level); out.t(self.until); out.u(self.instance); out.i(self.most); }
void put_potion(Stream& out, const game::Fight::Hero::PotionState& potion) {
    out.count(potion.stats.size()); for (const auto& [stat, value] : potion.stats) { out.i(stat); out.i(value); }
    out.t(potion.until); out.s(potion.state);
}
void put_charged(Stream& out, const game::ChargedSkill& charged) { out.i(charged.item); out.i(charged.skill); out.i(charged.level); out.i(charged.left); out.i(charged.max); }

// P3b: the hero's potions and buffs, its casting and sequence state, the mercenary's think state, the pending summons.
void put_hero_more(Stream& out, const game::Fight::Hero& hero) {
    out.count(hero.regen.size());
    for (const auto& regen : hero.regen) { out.d(regen.life); out.d(regen.mana); out.t(regen.until); out.b(regen.poison); }
    out.count(hero.potion_states.size()); for (const auto& potion : hero.potion_states) put_potion(out, potion);
    out.i(hero.stamina_pot.bonus); out.t(hero.stamina_pot.until);
    out.i(hero.boost.shrine); out.t(hero.boost.until); out.u(hero.boost.instance);
    out.count(hero.boost.stats.size()); for (const auto& [stat, value] : hero.boost.stats) { out.i(stat); out.i(value); }
    out.count(hero.self_states.size()); for (const auto& state : hero.self_states) put_self_state(out, state);
    out.count(hero.host_states.size()); for (const auto& [name, state] : hero.host_states) { out.s(name); put_self_state(out, state); }
    out.count(hero.charges.size()); for (const auto& charge : hero.charges) put_charge(out, charge);
    out.i(hero.wisp_blessing.find); out.t(hero.wisp_blessing.until);
    out.t(hero.merc_heal_until); out.t(hero.merc_poison_until);
    out.count(hero.merc_potion_states.size()); for (const auto& potion : hero.merc_potion_states) put_potion(out, potion);
    out.i(hero.owed.skill); out.i(hero.owed.lvl); out.i(hero.last_paid); out.u(hero.action_ms);   // a duration in ms, not a time
    put_charged(out, hero.item_charge); put_charged(out, hero.attack_charge); out.b(hero.direct_swing); out.b(hero.frenzy_landed); out.b(hero.frenzy_aimed);
    out.count(hero.seq.size()); out.u(hero.seq_frame_ms); out.t(hero.seq_since); out.i(hero.seq_speed); out.i(hero.seq_struck); out.i(hero.seq_sounded); out.i(hero.seq_loop);
    out.f(hero.smove.target_x); out.f(hero.smove.target_y); out.f(hero.smove.speed); out.b(hero.smove.active); out.b(hero.smove.fly); out.b(hero.smove.at_point);
    out.count(hero.smove.route.size()); for (const auto& [x, y] : hero.smove.route) { out.f(x); out.f(y); }
    out.f(hero.move_x); out.f(hero.move_y); out.t(hero.whirl_next); out.t(hero.charge_next_do); out.b(hero.whirl_begun); out.b(hero.whirl_left);
    out.b(hero.channel_armed); out.frame(hero.last_frame); out.b(hero.portal_due); out.i(hero.portal_skill);
    out.count(hero.hit_records.nodes.size());   // the records themselves (rules::Blow) are not walked: their number and keys only
    for (const auto& node : hero.hit_records.nodes) { out.i(node.owner.type); out.i(node.owner.id); out.i(node.target.type); out.i(node.target.id); }
    out.i(hero.absorb_max); out.i(hero.absorb_frac);
    out.i(hero.blaze_subtile.first); out.i(hero.blaze_subtile.second);
    out.t(hero.storm_next); out.i(hero.storm_last); out.t(hero.blade_next); out.t(hero.armageddon_next); out.t(hero.hurricane_next); out.u(hero.armageddon_word);
    out.i(hero.bo_life); out.i(hero.bo_mana); out.i(hero.stamina_share);
    out.i(hero.merc_target); out.b(hero.merc_chase);
    for (const auto* buff : { &hero.merc_buff, &hero.merc_cry }) { out.i(buff->skill); out.i(buff->level); out.t(buff->until); }
    out.i(hero.merc_seq_done);
    for (const int value : hero.merc_ids) out.i(value);
    for (const int value : hero.merc_levels) out.i(value);
    out.i(hero.merc_growth); out.i(hero.merc_aura); out.i(hero.merc_skill); out.i(hero.merc_skill_level); out.u(hero.merc_pierce_idx);
    out.i(hero.owner_mode);
    for (const auto& [x, y] : hero.footsteps) { out.i(x); out.i(y); }
    out.i(hero.footstep_cursor); out.i(hero.warp_spot.first); out.i(hero.warp_spot.second);
    out.count(hero.pet_summons.size());
    for (const auto& summon : hero.pet_summons) { out.i(summon.skill); out.i(summon.level); out.f(summon.x); out.f(summon.y); out.f(summon.from_x); out.f(summon.from_y); out.i(summon.caster_level); }
    out.i(hero.list_serial); out.i(hero.merc_listed);
    out.u(hero.effect_serial);
    out.count(hero.player_blows.size()); out.count(hero.pet_hits.size()); out.count(hero.self_struck.size());   // within-frame queues: their sizes
    for (const int value : hero.self_struck) out.i(value);
    out.count(hero.gear_aura_events.size());
    for (const auto& event : hero.gear_aura_events) { out.i(event.skill); out.i(event.item); out.b(event.merc); out.t(event.next); }
    out.count(hero.gear_aura_sources.size());
    for (const auto& source : hero.gear_aura_sources) { out.i(source.skill); out.i(source.item); out.b(source.merc); out.i(source.value); }
    out.count(hero.gear_states.size());
    for (const auto& state : hero.gear_states) { out.i(state.row); out.b(state.merc); }
    out.count(hero.gear_state_sources.size());
    for (const auto& source : hero.gear_state_sources) { out.i(source.row); out.i(source.item); out.b(source.merc); out.i(source.value); }
}

void put_pet_more(Stream& out, const game::Fight::Hero::Pet& pet) {
    for (const int value : { pet.shot_skill, pet.shot_level, pet.shots, pet.ranged, pet.ranged_level, pet.aura, pet.aura_level, pet.thorns, pet.fire_lo, pet.fire_hi,
                              pet.speed_pct, pet.slow, pet.to_hit_unscaled, pet.damage_pct, pet.to_hit_pct, pet.skill_low, pet.skill_high, pet.skill_to_hit,
                              pet.variant, pet.cast, pet.seq_done, pet.seq_rate, pet.left_skill, pet.bo_life })
        out.i(value);
    for (const int value : pet.res) out.i(value);
    for (const int value : pet.a1_unscaled) out.i(value);
    for (const int value : pet.ctrl) out.i(value);
    for (const auto& [x, y] : pet.line) { out.i(x); out.i(y); }
    for (const bool value : { pet.skill_damage, pet.lined, pet.killself, pet.unlisted, pet.untargetable, pet.idle, pet.mirror }) out.b(value);
    out.f(pet.cast_x); out.f(pet.cast_y); out.t(pet.blade_next);
    out.count(pet.skill_list.size());
    for (const auto& listed : pet.skill_list) { out.i(listed.id); out.i(listed.level); out.i(listed.kind); out.i(listed.mode); }
    out.count(pet.charges.size()); for (const auto& charge : pet.charges) put_charge(out, charge);
    out.count(pet.buffs.size()); for (const auto& buff : pet.buffs) put_self_state(out, buff);
    put_curse(out, pet.curse);
    std::vector<std::pair<int, int>> stats(pet.buff_stats.begin(), pet.buff_stats.end());
    std::ranges::sort(stats);   // an unordered_map: written by key
    out.count(stats.size()); for (const auto& [stat, value] : stats) { out.i(stat); out.i(value); }
}

void put_player(Stream& out, const game::World::Player& player) {
    out.i(player.id); out.rng(player.seed); out.i(player.party);
    out.f(player.target_x); out.f(player.target_y);
    put_unit(out, player.player);
    // life, mana, stamina (stats 6..11, 8.8 fixed), level, experience, gold: every character stat in id order
    for (const auto value : player.character.stats.values) out.i(value);
    for (const auto value : player.character.stats.skills) out.u(value);
    out.i(player.character.character_class); out.s(player.character.name); out.b(player.character.expansion);
    put_items(out, player.character.items);
    put_items(out, player.character.corpse);
    put_items(out, player.character.merc_items);
    out.b(player.held.has_value()); if (player.held) put_item(out, *player.held);
    out.i(player.kept_weapon);
    out.i(player.character.header.active_difficulty());
    out.u(player.character.header.merc_type); out.u(player.character.header.merc_name); out.u(player.character.header.merc_exp);
    out.u(player.character.header.merc_seed); out.b(player.character.header.merc_dead);
    {   // the hand skills and weapon set, the waypoints, intros and owed return lines
        const auto& header = player.character.header;
        out.u(header.status); out.u(header.progression); out.u(header.weapon_set);
        out.u(header.left_skill); out.u(header.right_skill); out.u(header.left_swap); out.u(header.right_swap);
        for (const auto& per_difficulty : header.waypoints) for (const auto byte : per_difficulty) out.u(byte);
        for (const auto word : header.intros) out.u(word);
        for (const auto word : header.congrats) out.u(word);
    }
    for (const auto& bits : player.character.header.quests) for (const auto byte : bits) out.u(byte);   // quest words, three difficulties
    // mode and timers
    out.i(player.pmode); out.t(player.pmode_until); out.t(player.skill_delay); out.t(player.chilled); out.t(player.burning);
    out.t(player.stunned); out.t(player.slow_until); out.i(player.slow_speed); out.i(player.slow_rate); out.t(player.just_hit_until);
    out.t(player.inferno_list); out.t(player.aura_next); out.t(player.merc_aura_next);
    out.i(player.attack_mon); out.i(player.attack_player); out.i(player.attack_skill); out.i(player.swing_skill); out.i(player.kicks_left);
    out.b(player.pstruck); out.f(player.prate); out.i(player.strafe_left); out.i(player.strafe_at); out.i(player.channel);
    out.i(player.aura); out.b(player.no_mana_regen); out.i(player.cast_player); out.i(player.cast_item);
    out.f(player.cast_x); out.f(player.cast_y); out.i(player.absorb_pool); out.i(player.absorb_skill);
    out.u(player.pierce_idx); out.i(player.struck_class); out.i(player.self_hurt); out.i(player.merc_hurt);
    out.i(player.struck_by.kind); out.i(player.struck_by.id); out.i(player.killer.kind); out.i(player.killer.id);
    out.b(player.knock.has_value()); if (player.knock) for (const float value : *player.knock) out.f(value);
    out.b(player.leap.has_value());
    if (player.leap) {
        out.f(player.leap->from_x); out.f(player.leap->from_y); out.f(player.leap->to_x); out.f(player.leap->to_y);
        out.t(player.leap->start); out.t(player.leap->lands); out.i(player.leap->skill); out.i(player.leap->level);
    }
    for (const auto& curse : player.curses) put_curse(out, curse);
    for (const auto& mark : player.marks) put_curse(out, mark);
    put_curse(out, player.rabies);
    out.i(player.boss_aura.skill); out.i(player.boss_aura.level); out.i(player.boss_aura.monster_level); out.t(player.boss_aura.until);
    out.d(player.regen_acc_life); out.d(player.regen_acc_mana); out.d(player.merc_heal_rate);
    out.d(player.merc_poison_rate); out.d(player.merc_poison_acc);
    out.count(player.gear_auras.size());
    for (const auto& aura : player.gear_auras) { out.i(aura.skill); out.i(aura.level); out.b(aura.merc); out.b(aura.cast); out.t(aura.next); }
    // World::Player's own
    out.b(player.running); out.i(player.take_warp); out.b(player.walk_pending); out.level(player.on_level); out.i(player.interact_npc);
    out.i(player.pick_item); out.b(player.pick_to_cursor); out.i(player.take_portal); out.i(player.take_corpse);
    out.b(player.ghost); out.b(player.out); out.i(player.exp_lost); out.i(player.gold_lost); out.i(player.last_pmode);
    out.i(player.hand_status[0]); out.i(player.hand_status[1]);
    // P3c: the client-facing and voice members, the join flags, what the NPC window and the party screen left.
    out.b(player.own_screen); out.b(player.sent_log_joined); out.b(player.later_join); out.i(player.movie);
    out.i(player.voice_level); out.t(player.voice_level_at); out.i(player.voice_checked); out.t(player.voice_until); out.t(player.swung_at);
    for (std::size_t word = 0; word < 16; ++word) { std::uint64_t bits = 0; for (std::size_t bit = 0; bit < 64; ++bit) bits |= std::uint64_t(player.voice_found.test(word * 64 + bit)) << bit; out.u(bits); }
    for (const int npc : player.talking) out.i(npc);
    out.b(player.hostile_at.has_value()); if (player.hostile_at) out.t(*player.hostile_at);
    out.b(player.tower_line_held.has_value()); if (player.tower_line_held) out.t(*player.tower_line_held);
    out.count(player.greeted.size()); for (const int greeted_npc : player.greeted) out.i(greeted_npc);
    out.count(player.returning.size()); for (const int greeted_npc : player.returning) out.i(greeted_npc);
    out.i(int(player.portal_pair)); out.b(player.had_gidbinn); out.i(player.raising); out.u(player.right_before); out.u(player.kept_left); out.u(player.kept_right);
    put_trade(out, player.trade);
    out.count(player.corpses.size());
    for (const auto& corpse : player.corpses) { out.level(corpse.level); out.f(corpse.x); out.f(corpse.y); out.i(corpse.dir); out.i(corpse.exp); put_items(out, corpse.items); }
    put_hero_more(out, player);
    // the mercenary and the pets, monsters on the player's side
    out.b(player.merc.has_value()); if (player.merc) put_monster(out, *player.merc);
    out.count(player.pets.size());
    for (const auto& pet : player.pets) {
        put_monster(out, pet.monster);
        out.i(pet.skill); out.i(pet.level); out.i(pet.target); out.i(pet.listed); out.t(pet.until); out.t(pet.aura_next);
        out.b(pet.homing); out.b(pet.chase); out.b(pet.to_owner); out.i(pet.target_hero); out.level(pet.where);
        put_pet_more(out, pet);
    }
}

}  // namespace

std::uint64_t StateHash::section(std::string_view name) const {
    for (const auto& entry : sections) if (entry.name == name) return entry.fnv;
    return 0;
}

// The world's hash at `tick`, spawns' parties (FUN_005b2830) included.
StateHash hash_state(const game::World& world, const game::GameData& data, std::uint32_t start_ms, int tick) {
    Stream out(start_ms);
    out.data = &data;

    // 1. header: format version, ticks run, world time minus start time, the level the lead is on.
    out.begin("header", tag_word("d2dhash1"));
    out.i(1); out.i(tick); out.u(std::uint32_t(world.now - start_ms)); out.level(world.level);

    // 2. every generator the game has: World::rng (Fight::rng is a reference to it: hashed once), the four of
    // Fight::spawning (game, objects, sunitproxy, quests) and each level's room seeds, sorted by level id.
    out.begin("rng", tag_word("rng     "));
    out.rng(world.rng);
    out.rng(world.fight.spawning.game);
    out.rng(world.fight.spawning.objects);
    out.rng(world.fight.spawning.proxy);
    out.rng(world.fight.spawning.quests);
    const auto spawn_levels = by_level_id(world.fight.spawning.levels);
    out.count(spawn_levels.size());
    for (const auto& [id, state] : spawn_levels) {
        out.i(id);
        out.count(state->room_seeds.size());
        for (const auto& seed : state->room_seeds) out.rng(seed);
        out.count(state->early_seeds.size());
        for (const auto& seed : state->early_seeds) { out.b(seed.has_value()); if (seed) out.rng(*seed); }
    }

    // 3. players, in World::players order.
    out.begin("players", tag_word("players "));
    out.count(world.players.size());
    for (const auto& player : world.players) put_player(out, *player);

    // 4. monsters of the current level, in Fight::monsters order (the order is state).
    out.begin("monsters", tag_word("monsters"));
    out.level(world.fight.mon_level);
    out.count(world.fight.monsters.size());
    for (const auto& monster : world.fight.monsters) {
        put_monster(out, monster);
    }

    // 5. missiles in flight.
    out.begin("missiles", tag_word("missiles"));
    out.count(world.fight.missiles.size());
    for (const auto& missile : world.fight.missiles) put_missile(out, missile);

    // 6. ground items, in Loot::ground order.
    out.begin("ground", tag_word("ground  "));
    out.level(world.loot.ground_level);
    out.i(world.loot.next_id);
    out.count(world.loot.found_uniques.size());
    for (const bool found : world.loot.found_uniques) out.b(found);
    out.count(world.loot.ground.size());
    for (const auto& ground : world.loot.ground) put_ground(out, ground);

    // 7. NPC and object states: the level's NPCs as they patrol, the doors used (sorted), the town portals.
    out.begin("objects", tag_word("objects "));
    out.count(world.npc_states.size());
    for (const auto& unit : world.npc_states) put_unit(out, unit);
    {
        std::vector<std::tuple<int, int, const game::World::Door*>> doors;
        for (const auto& [key, door] : world.doors) doors.emplace_back(key.first ? key.first->id : -1, key.second, &door);
        std::ranges::sort(doors, [](const auto& lhs, const auto& rhs) { return std::tie(std::get<0>(lhs), std::get<1>(lhs)) < std::tie(std::get<0>(rhs), std::get<1>(rhs)); });
        out.count(doors.size());
        for (const auto& [level, id, door] : doors) {
            out.i(level); out.i(id); out.i(door->mode); out.t(door->when);
        }
    }
    out.count(world.portal.size());
    for (const auto& portal : world.portal) { out.level(portal.level); out.f(portal.x); out.f(portal.y); out.t(portal.born); }
    for (const auto& portal : world.cage_portal) { out.level(portal.level); out.f(portal.x); out.f(portal.y); out.t(portal.born); }
    // timers and the game's own records: the quest clock (a frame counter, not ms), the quest bits, the day, the parties.
    out.u(world.quest_clock.frame);
    out.t(world.day_at);
    for (const auto byte : world.game_bits) out.u(byte);
    out.count(world.parties.size());
    for (const auto& party : world.parties) { out.i(party.id); out.count(party.members.size()); for (const int member : party.members) out.i(member); }
    out.u(world.party_counter); out.i(world.next_player_id); out.i(world.trades_done);
    const auto keyed = [&](const auto& map, auto&& each) {   // map keyed by (level pointer, int): sorted by (level id, int)
        std::vector<std::tuple<int, int, const typename std::decay_t<decltype(map)>::mapped_type*>> sorted;
        for (const auto& [key, value] : map) sorted.emplace_back(key.first ? key.first->id : -1, key.second, &value);
        std::ranges::sort(sorted, [](const auto& lhs, const auto& rhs) { return std::tie(std::get<0>(lhs), std::get<1>(lhs)) < std::tie(std::get<0>(rhs), std::get<1>(rhs)); });
        out.count(sorted.size());
        for (const auto& [level, id, value] : sorted) { out.i(level); out.i(id); each(*value); }
    };
    keyed(world.operated, [&](std::uint32_t when) { out.t(when); });
    keyed(world.wirt_gold, [&](const game::World::WirtGold& gold) { out.t(gold.next_ms); out.i(gold.left); out.i(gold.item_level); });
    keyed(world.fissures, [&](const game::World::Fissure& fissure) { out.t(fissure.next_ms); out.t(fissure.on_ms); out.b(fissure.stopped); out.u(fissure.filed); });
    out.count(world.object_events.size());
    for (const auto& event : world.object_events) { out.level(event.level); out.i(event.npc); out.t(event.due); out.u(event.count); }
    out.count(world.fires.size());
    for (const auto& fire : world.fires) { out.level(fire.level); out.f(fire.x); out.f(fire.y); out.t(fire.born); out.t(fire.gone); }
    out.count(world.traps.size());
    for (const auto& trap : world.traps) {
        out.level(trap.level); out.i(trap.trap); out.f(trap.x); out.f(trap.y); out.i(trap.alvl); out.t(trap.due); out.b(trap.think);
        out.b(bool(trap.unit_seed)); if (trap.unit_seed) out.rng(*trap.unit_seed);
    }
    out.count(world.treasure.size());
    for (const auto& pile : world.treasure) { out.level(pile.level); out.i(pile.npc); out.i(pile.left); out.rng(pile.seed); }

    // 8. per-level kept sets, sorted by level id, never by container order.
    out.begin("kept", tag_word("kept    "));
    const auto kept_monsters = by_level_id(world.fight.kept);
    out.count(kept_monsters.size());
    for (const auto& [id, monsters] : kept_monsters) {
        out.i(id); out.count(monsters->size());
        for (const auto& monster : *monsters) put_monster(out, monster);
    }
    const auto kept_missiles = by_level_id(world.fight.kept_missiles);
    out.count(kept_missiles.size());
    for (const auto& [id, missiles] : kept_missiles) {
        out.i(id); out.count(missiles->size());
        for (const auto& missile : *missiles) put_missile(out, missile);
    }
    const auto kept_ground = by_level_id(world.loot.kept);
    out.count(kept_ground.size());
    for (const auto& [id, items] : kept_ground) {
        out.i(id); out.count(items->size());
        for (const auto& ground : *items) put_ground(out, ground);
    }
    const auto kept_npcs = by_level_id(world.other_npcs);
    out.count(kept_npcs.size());
    for (const auto& [id, units] : kept_npcs) {
        out.i(id); out.count(units->size());
        for (const auto& unit : *units) put_unit(out, unit);
    }

    // 8b. the spawning state: which rooms are populated (per level, sorted by level id), what they made, the unit
    // id counters, the game-wide lists. The four generators are in section rng.
    out.begin("spawn", tag_word("spawn   "));
    {
        const auto& spawning = world.fight.spawning;
        out.i(spawning.difficulty); out.i(spawning.next_monster_id); out.u(spawning.next_object_id); out.u(deaths_started_count() - spawning.deaths_rung);   // deaths started and not yet rung; both counters are process-wide
        const auto bits = [&](const std::vector<bool>& flags) { out.count(flags.size()); for (const bool bit : flags) out.b(bit); };
        const auto level_states = by_level_id(spawning.levels);
        out.count(level_states.size());
        for (const auto& [id, state] : level_states) {
            out.i(id);
            out.count(state->spawns.size());
            for (const auto& spawn : state->spawns) {
                out.i(spawn.type); out.i(spawn.x); out.i(spawn.y); out.i(spawn.leader); out.i(spawn.party); out.i(spawn.super); out.i(int(spawn.boss));
                out.count(spawn.mods.size()); for (const int mod : spawn.mods) out.i(mod);
                out.i(spawn.name_seed); out.u(spawn.seed);
                out.count(spawn.path.size()); for (const auto& [x, y] : spawn.path) { out.i(x); out.i(y); }
                out.b(spawn.dead); out.i(spawn.cage); out.b(spawn.preset);
                out.count(spawn.gear.size());
                for (const auto& gear : spawn.gear) { out.s(gear.code); out.i(gear.loc); out.i(gear.quality); out.i(gear.ilvl); out.u(gear.unit_seed); out.u(gear.item_seed); }
            }
            out.count(state->spawn_slots.size()); for (const int slot : state->spawn_slots) out.i(slot);
            bits(state->rooms_up); bits(state->live);
            out.count(state->idle_sweeps.size()); for (const auto sweep : state->idle_sweeps) out.u(sweep);
            out.count(state->order.size()); for (const auto room : state->order) out.u(room);
            out.count(state->client_order.size()); for (const auto room : state->client_order) out.u(room);
            out.count(state->group_rooms.size());
            for (const auto& room : state->group_rooms) {
                out.u(room.pre); out.u(room.post); out.u(room.rgn);
                out.count(room.made.size()); for (const auto& made : room.made) { out.i(made[0]); out.i(made[1]); out.i(made[2]); }
            }
            bits(state->seeds_laid);
            out.count(state->gold.size()); for (const auto& pile : state->gold) { out.i(pile[0]); out.i(pile[1]); out.i(pile[2]); }
            out.count(state->dying.size());
            for (const auto& ring : state->dying) { for (const int ring_id : ring.ids) out.i(ring_id); out.u(ring.next); }
            std::vector<std::pair<int, const std::vector<game::Spawning::Repick>*>> repicked;
            for (const auto& [from, picks] : state->repicked) repicked.emplace_back(from ? from->id : -1, &picks);
            std::ranges::sort(repicked, {}, &decltype(repicked)::value_type::first);
            out.count(repicked.size());
            for (const auto& [from, picks] : repicked) {
                out.i(from); out.count(picks->size());
                for (const auto& pick : *picks) { out.i(pick.x); out.i(pick.y); out.i(pick.layer); out.i(pick.orient); out.u(pick.word); out.i(pick.old_index); out.i(pick.index); out.u(pick.step); }
            }
        }
        out.count(spawning.populated.size());
        for (const auto& made : spawning.populated) {
            out.level(made.level); out.count(made.npcs.size()); for (const auto npc : made.npcs) out.u(npc);
            out.u(made.spawns_from); out.u(made.spawns_to);
        }
        out.count(spawning.room_order.size());
        for (const auto& [level, room] : spawning.room_order) { out.level(level); out.u(room); }
        for (int word = 0; word < 128; ++word) out.b(spawning.superuniques.test(std::size_t(word)));
        out.count(spawning.rescue_cages.size()); for (const auto& cage : spawning.rescue_cages) { out.i(cage[0]); out.i(cage[1]); out.i(cage[2]); }
        out.i(spawning.tomb_symbols);
        for (const auto byte : spawning.game_quests) out.u(byte);
        out.b(spawning.tombs_open); out.i(spawning.tombs_state); out.b(spawning.quest_records); out.u(spawning.room_sweep_frame); out.b(spawning.orb_smashed); out.b(spawning.wanderer_seen);
        out.level(spawning.room_level); out.i(spawning.room);
        for (const auto& ring : spawning.client_rings) {
            out.count(ring.list.size()); for (const auto& [level, room] : ring.list) { out.level(level); out.u(room); }
            out.b(ring.cursor.has_value()); if (ring.cursor) { out.level(ring.cursor->first); out.u(ring.cursor->second); }
            out.u(ring.countdown); out.u(ring.made);
        }
    }

    // 8c. the game's quest records (Act 1: den, andy, burial, tower, tools, cain), the World's timers and flags, the
    // vendors' stock, gambles, hire lists, NPC talkers. The other 22 quest records are NOT covered (named in the
    // not-covered list of state_hash.hpp): their bodies are not walked yet.
    out.begin("game", tag_word("game    "));
    {
        out.u(world.quest_clock.count);
        const auto& den = world.den; const auto& andy = world.andy; const auto& burial = world.burial; const auto& tower = world.tower;
        const auto& tools = world.tools; const auto& cain = world.cain;
        out.i(den.state); out.i(den.log); out.b(den.active); out.b(den.news); out.b(den.told); out.b(den.closing); put_players_list(out, den.participants);
        out.i(andy.state); out.i(andy.log); out.i(andy.start_in); out.b(andy.active); out.i(andy.after_kill); out.i(andy.after_kill_steps);
        put_players_list(out, andy.cain); put_players_list(out, andy.akara); put_players_list(out, andy.kashya); put_players_list(out, andy.rewarded);
        out.b(andy.leave_hook); out.b(andy.cain_pending); out.b(andy.news);
        out.b(burial.open); out.i(burial.state); out.i(burial.log); out.i(burial.log_in); out.b(burial.news); out.b(burial.pending); put_players_list(out, burial.rewarded);
        out.i(tower.state); out.i(tower.log); out.i(tower.log_in); put_players_list(out, tower.told); put_players_list(out, tower.due);
        out.b(tower.dead); out.b(tower.treasure); out.count(tower.chests.size()); for (const int chest : tower.chests) out.i(chest);
        out.b(tower.first_talk); out.b(tower.tome_early); out.b(tower.news);
        out.i(tools.state); out.i(tools.log); out.b(tools.active); out.b(tools.dropped); out.b(tools.given); out.b(tools.returned);
        out.b(tools.game_returned); out.b(tools.carried_in); out.i(tools.carriers); out.b(tools.news);
        out.i(cain.state); out.i(cain.log); out.b(cain.active); for (const int value : cain.order) out.i(value);
        out.i(cain.touched); out.i(cain.throttle);
        for (const bool flag : { cain.ordered, cain.rejoined, cain.stones_open, cain.deciphered, cain.stones_done, cain.resolved, cain.camp_cain, cain.camp_due,
                                 cain.akara_log, cain.closed_join, cain.decipher_log, cain.portal_made, cain.tree_used, cain.rescued_flag, cain.spot_noted,
                                 cain.tristram_talked, cain.news })
            out.b(flag);
        out.i(cain.spot_x); out.i(cain.spot_y);
        put_players_list(out, cain.missed); put_players_list(out, cain.thanked); put_players_list(out, cain.rewarded);
        // timers and flags of the World that the quest records and the acts above feed
        out.b(world.afterglow_made); out.i(world.afterglow_in); out.b(world.afterglow_due); out.t(world.bridge_check); out.b(world.cow_portal_opened);
        out.t(world.tyrael_at); out.f(world.baal_fell.first); out.f(world.baal_fell.second); out.i(world.ubers_dead);
        out.t(world.statues_at); out.i(world.statues_back_in); out.b(world.statues_back_due); out.b(world.rite_died); out.i(world.betrayal_log_in);
        out.t(world.anya_think_ms); out.u(world.cages_seen); out.t(world.fana_at); out.b(world.thaw_due); out.level(world.fana.first); out.i(world.fana.second);
        out.b(world.nihlathak_made); out.i(world.izual_ghost_in); out.b(world.izual_ghost_due); out.level(world.izual_level);
        out.t(world.diablo_dead_at); out.b(world.fortress_warp_done); out.b(world.last_portal_made); out.b(world.game_closed);
        out.t(world.gems_at); out.i(world.gem_rounds); out.i(world.gem_shares); out.b(world.forge_inited);
        out.count(world.seal_bosses.size()); for (const auto& boss : world.seal_bosses) { out.i(boss.superunique); out.i(boss.x); out.i(boss.y); out.t(boss.at); }
        out.i(world.gidbinn_in); out.b(world.gidbinn_due); out.i(world.gidbinn_altar); out.level(world.gidbinn_level);
        out.level(world.ormus_walk.level); out.i(world.ormus_walk.x); out.i(world.ormus_walk.y); out.level(world.ormus_at);
        out.i(world.flavie_line); out.i(world.guard_line); out.i(world.den_left); out.i(world.den_log_in);
        for (const bool flag : world.closed_at_join) out.b(flag);
        out.b(world.hosted_quests);
        out.level(world.durance_stairs_due.level); out.t(world.durance_stairs_due.at_ms);
        out.u(world.npc_linger_walks); out.u(world.timers_filed);
        // P3c: the Act 1 stones and Cain's walk and portal, the stand's event, the movie and save flags.
        const auto put_portal = [&](const game::World::Portal& portal) { out.level(portal.level); out.f(portal.x); out.f(portal.y); out.t(portal.born); };
        out.b(world.stones_pending); put_portal(world.tristram_due); out.i(world.stones_portal_in);
        { const auto& walk = world.cain_walk; for (const int value : { walk.npc, walk.stage, walk.tries, walk.x, walk.y, walk.spot_x, walk.spot_y }) out.i(value); out.t(walk.next); out.b(walk.lifeless); }
        put_portal(world.cain_portal); out.t(world.cain_portal_closes); out.b(world.camp_cain_placed);
        out.level(world.stand_on.level); out.i(world.stand_on.npc); out.t(world.stand_on.due); out.u(world.stand_on.count);
        put_players_list(out, world.opening2.told);
        out.b(world.save_due); out.b(world.end_movie); out.b(world.split_levels); out.b(world.first_turn);
        out.count(world.day_frames.size()); for (const auto when : world.day_frames) out.t(when);
        out.count(world.not_there.size()); for (const int id : world.not_there) out.i(id);
        // vendors and hire (both maps are ordered by their integer keys)
        out.count(world.stocks.size());
        for (const auto& [key, store] : world.stocks) { out.i(key.first); out.i(key.second); put_store(out, store); }
        out.count(world.kept_gambles.size());
        for (const auto& [key, store] : world.kept_gambles) { out.i(std::get<0>(key)); out.i(std::get<1>(key)); out.i(std::get<2>(key)); put_store(out, store); }
        out.count(world.npc_talkers.size());
        for (const auto& [key, talkers] : world.npc_talkers) {
            out.i(key.first); out.i(key.second); out.count(talkers.talkers.size());
            for (const auto& talker : talkers.talkers) { out.i(talker.id); out.i(talker.state); }
        }
        for (const auto& list : world.hire_lists) {
            out.count(list.size());
            for (const auto& entry : list) { out.i(entry.name); out.u(entry.seed); out.b(entry.offered); out.b(entry.hired); }
        }
        // the Fight's game-wide members
        const auto& fight = world.fight;
        out.count(fight.made_bosses.size()); for (const auto& boss : fight.made_bosses) { out.i(boss.id); out.i(boss.type); out.i(boss.level); }
        out.u(fight.room_stamps); out.i(fight.players_setting); out.i(fight.game_difficulty); out.b(fight.game_expansion);
        out.count(fight.revived_ids.size()); for (const auto& [first, second] : fight.revived_ids) { out.i(first); out.i(second); }
        out.b(fight.golem_item.has_value()); if (fight.golem_item) put_item(out, *fight.golem_item);
    }

    // 9. the installed level ids (std::map by id: already sorted; a pending build is not installed).
    out.begin("levels", tag_word("levels  "));
    std::size_t installed = 0;
    for (const auto& [id, level] : data.levels) if (level) ++installed;
    out.count(installed);
    for (const auto& [id, level] : data.levels) if (level) out.i(id);
    // what the game rolled on the levels' own units (they live in GameData, not in the World): every NPC and
    // object's unit seed, unit id, shrine, trap and lock; the arrow traps' kind; the neighbour order.
    for (const auto& [id, level] : data.levels) {
        if (!level) continue;
        out.i(id); out.i(level->trap_kind);
        out.count(level->npc_base);
        out.count(level->npcs.size());
        for (const auto& npc : level->npcs) { out.rng(npc.seed); out.u(npc.unit_id); out.i(npc.shrine); out.i(npc.trap); out.b(npc.locked); }
        out.count(level->nearby.size());
        for (const auto& next_to : level->nearby) { out.level(next_to.level); out.i(next_to.dx); out.i(next_to.dy); }
    }
    out.end();

    StateHash result;
    result.fnv = out.total();
    result.bytes = out.bytes.size();
    result.sections = std::move(out.sections);
    return result;
}

namespace {

// One event as text: its kind (the alternative's name) and every field. A Level is its id; a time is not in any event.
// A string field on one line: line breaks, backslashes and the quote that delimits it are escaped.
std::string escaped(std::string_view text) {
    std::string out;
    for (const char letter : text) {
        if (letter == '\\' || letter == '\'') { out += '\\'; out += letter; }
        else if (letter == '\n') out += "\\n";
        else if (letter == '\r') out += "\\r";
        else out += letter;
    }
    return out;
}

struct EventText {
    std::string operator()(const ev::LevelChanged& evt) const { return std::format("LevelChanged from {} keep_map {} warp {} warp_skill {}", evt.from ? evt.from->id : -1, evt.keep_map, evt.warp, evt.warp_skill); }
    std::string operator()(const ev::Reassigned&) const { return "Reassigned"; }
    std::string operator()(const ev::Lightning&) const { return "Lightning"; }
    std::string operator()(const ev::QuestQuake& evt) const { return std::format("QuestQuake kind {}", int(evt.kind)); }
    std::string operator()(const ev::OpenUI& evt) const {
        std::string text = std::format("OpenUI kind {} npc {} quest", int(evt.kind), evt.npc);
        for (const auto& message : evt.quest) text += std::format(" {}/{}", message.string, message.greet);
        return text;
    }
    std::string operator()(const ev::Speech& evt) const { return std::format("Speech npc {} string {}", evt.npc, evt.string); }
    std::string operator()(const ev::QuestNews& evt) const { return std::format("QuestNews quest {} state {}", evt.quest, evt.state); }
    std::string operator()(const ev::QuestLogs& evt) const {
        std::string text = "QuestLogs";
        for (const auto state : evt.states) text += std::format(" {}", state);
        return text;
    }
    std::string operator()(const ev::MusicCue& evt) const { return std::format("MusicCue sound {} jingle_ms {} back_ms {} from_block {}", evt.sound, evt.jingle_ms, evt.back_ms, evt.from_block); }
    std::string operator()(const ev::TradeResult& evt) const { return std::format("TradeResult result {} npc {}", int(evt.result), evt.npc); }
    std::string operator()(const ev::AmbientDip& evt) const { return std::format("AmbientDip fade_in {} hold {} back {} level {}", evt.fade_in, evt.hold, evt.back, evt.level); }
    std::string operator()(const ev::ServiceResult& evt) const { return std::format("ServiceResult npc {} kind {}", evt.npc, evt.kind); }
    std::string operator()(const ev::Message& evt) const { return std::format("Message kind {} name '{}' text '{}' sub {} speaker {}", int(evt.kind), escaped(evt.name), escaped(evt.text), evt.sub, evt.speaker); }
    std::string operator()(const ev::StoneOrder& evt) const { return std::format("StoneOrder {} {} {} {} {}", evt.order[0], evt.order[1], evt.order[2], evt.order[3], evt.order[4]); }
    std::string operator()(const ev::UniqueEvent& evt) const { return std::format("UniqueEvent event {}", evt.event); }
    std::string operator()(const ev::UseCursor& evt) const { return std::format("UseCursor item {}", evt.item); }
    std::string operator()(const ev::Quake& evt) const { return std::format("Quake power {} rise {} hold {} fall {}", evt.quake.power, evt.quake.rise, evt.quake.hold, evt.quake.fall); }
};

}  // namespace

std::vector<std::string> take_event_lines(World& world, int tick) {
    std::vector<std::string> lines;
    for (const auto& player : world.players)
        for (const auto& event : std::exchange(player->events, {}))
            lines.push_back(std::format("{} player {} {}", tick, player->id, std::visit(EventText{}, event)));
    return lines;
}

}  // namespace d2d::game
