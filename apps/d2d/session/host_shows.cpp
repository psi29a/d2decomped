// SPDX-License-Identifier: GPL-3.0-or-later
#include "session/host_shows.hpp"

#include <ai.hpp>
#include <ai/units.hpp>
#include <breath.hpp>
#include <character.hpp>
#include <d2s_items.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <level_ids.hpp>
#include <missile_flight.hpp>
#include <monsters.hpp>
#include <rules.hpp>
#include <skills.hpp>
#include <spawning.hpp>
#include <wear.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <limits>
#include <memory>
#include <optional>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::client {

namespace {

using d2d::game::Fight;
using d2d::game::Missile;
using d2d::game::Monster;
using d2d::rules::ServerDoFunction;

constexpr std::uint32_t kFrameMs = 40;
constexpr int kStandInIds = 0x10000000;       // apart from the player's own ids, which key the sounds
constexpr int kSoundIds = 0x20000000;         // likewise the World's own missiles' (Missile::sound)
constexpr std::int64_t kPlenty = 10'000'000;  // the host has asked for the cost: no cast is refused here

// The missiles and the clouds of a skill's do, which the game's cast makes whole; the others' do is their sounds and sights.
bool sends(const Fight& fight, const d2d::rules::Skill& skill) {
    static constexpr std::array kThrowsAndClouds{ ServerDoFunction::kThrow, ServerDoFunction::kLeftHandThrow, ServerDoFunction::kDoubleThrow, ServerDoFunction::kPoisonExplosion };
    return fight.missile_skill(skill) || std::ranges::contains(kThrowsAndClouds, skill.srvdofunc);
}

std::vector<d2d::game::Foe> foes_of(std::span<const HostShows::Spot> players) {
    std::vector<d2d::game::Foe> foes;
    foes.reserve(players.size());
    for (const auto& player : players) {
        auto& foe = foes.emplace_back();
        foe.id = player.id;
        foe.x = player.x;
        foe.y = player.y;
    }
    return foes;
}

}  // namespace

struct HostShows::StandIn {
    std::uint32_t unit = 0;
    d2d::game::World::Player* hero = nullptr;
    int skill = -1, level = 1;
    std::optional<std::uint32_t> do_at;       // a do the game's cast doesn't run (sends), when it comes
};

HostShows::HostShows(const d2d::game::GameData& game_data) : game_data_(game_data), world_(std::make_unique<d2d::game::World>(&game_data, -1, -1)) {
    auto& fight = world_->fight;
    fight.heroes.clear();
    fight.missile_sounds = kSoundIds;
    fight.remote_monsters = true;
    fight.hero_level = [this](const Fight::Hero& hero, int id) {
        const auto found = std::ranges::find_if(casters_, [&](const auto& caster) { return caster->hero == &hero; });
        return found != casters_.end() && (*found)->skill == id ? (*found)->level : 0;
    };
    fight.skill_level = [this](int id) { return world_->fight.hero_level(*world_->fight.actor, id); };
    fight.skill_base = fight.skill_level;
}

HostShows::~HostShows() = default;

const std::vector<Missile>& HostShows::missiles() const { return world_->fight.missiles; }

std::vector<d2d::game::Cues::Cue> HostShows::take_cues() { return std::exchange(world_->cues.due, {}); }

HostShows::StandIn* HostShows::find(std::uint32_t player) {
    const auto found = std::ranges::find_if(casters_, [&](const auto& caster) { return caster->unit == player; });
    return found == casters_.end() ? nullptr : found->get();
}

HostShows::StandIn& HostShows::stand_in(const Player& player) {
    auto* caster = find(player.id);
    if (!caster) {
        caster = casters_.emplace_back(std::make_unique<StandIn>()).get();
        caster->unit = player.id;
        caster->hero = &world_->add_player();
        caster->hero->id += kStandInIds;
    }
    auto& hero = *caster->hero;
    hero.character.character_class = player.cls;
    hero.character.header.cls = std::uint8_t(player.cls);
    hero.character.items = player.worn;
    for (auto& item : hero.character.items)
        if (const auto base = game_data_.rules.item_base.find(item.code); base != game_data_.rules.item_base.end() && base->second.stackable) item.quantity = 100;
    static_cast<void>(d2d::rules::wield_settle(game_data_.rules, hero.character.items));   // it has nothing to tell the client here
    auto& stats = hero.character.stats.values;
    stats[d2d::d2s::kLevel] = player.level;
    for (const int pool : { d2d::d2s::kLife, d2d::d2s::kMaxLife, d2d::d2s::kMana, d2d::d2s::kMaxMana }) stats[std::size_t(pool)] = kPlenty;
    hero.player.x = player.x;
    hero.player.y = player.y;
    return *caster;
}

void HostShows::enter(const d2d::game::Level& level) {
    if (world_->level == &level) return;
    world_->level = &level;
    auto& fight = world_->fight;
    fight.mon_level = &level;
    acting_.clear();
    fight.monsters.clear();
    fight.missiles.clear();
    fight.pending.clear();
    const auto waiting = std::exchange(waiting_, {});
    for (const auto& caster : casters_) interrupt(caster->unit);
    waiting_ = waiting;
}

// A hit, a walk or a new cast ends a stand-in's: its mode, its channel and Blade Fury's count (FUN_004f2450 starts it at 0).
void HostShows::interrupt(std::uint32_t player) {
    std::erase_if(waiting_, [&](const auto& waiting) { return waiting.first.id == player; });
    auto* caster = find(player);
    if (!caster) return;
    auto& hero = *caster->hero;
    hero.pmode = hero.channel = -1;
    hero.burning = 0;
    hero.blade_count = 0;
    hero.strafe_left = 0;
    hero.seq = {};
    caster->do_at.reset();
}

void HostShows::begin(const Player& player, const Cast& started) {
    const auto* skill = game_data_.skills.get(started.skill);
    if (!skill || d2d::rules::level_ids::is_town(world_->level->id)) return;
    auto& caster = stand_in(player);
    auto& fight = world_->fight;
    auto& hero = *caster.hero;
    const bool renews = hero.channel == started.skill && started.at_ms < hero.burning;
    if (!renews) interrupt(caster.unit);
    caster.skill = started.skill;
    caster.level = std::max(started.level, 1);
    fight.act_as(hero);
    hero.skill_delay = 0;
    hero.attack_player = -1;
    hero.attack_mon = fight.monster_index(started.target);
    fight.update_fighters(started.at_ms);
    if (sends(fight, *skill) && fight.cast_missile(started.skill, started.to_x, started.to_y, started.at_ms)) return;
    hero.swing_skill = started.skill;
    hero.cast_x = started.to_x;
    hero.cast_y = started.to_y;
    fight.turn_toward(started.to_x, started.to_y);
    const bool swings = skill->anim != "SC";
    fight.set_pmode(swings ? d2d::game::kModeA1 : d2d::game::kModeSC, started.at_ms);
    caster.do_at = started.at_ms + (swings ? fight.action_at() : hero.action_ms);
}

// Another side's monster starts `started`: a copy of it, set as its cast's start leaves it (srvst).
void HostShows::cast(const Monster& caster, const MonsterCast& started) {
    using d2d::rules::ServerStartFunction;
    std::erase_if(starting_, [&](const Monster& other) { return other.id == caster.id; });
    auto& actor = starting_.emplace_back(caster);
    actor.skill = started.skill;
    actor.hit_points = std::max(actor.hit_points, 1);
    d2d::game::set_mode(game_data_, actor, started.mode, started.at_ms);
    actor.struck = actor.seq_once = false;
    actor.seq_done = actor.skill_frame = 0;
    actor.breath = -1;
    actor.next_act = std::numeric_limits<std::uint32_t>::max();
    actor.scheduled_older_think_ms.reset();
    actor.scheduled_action_ms.reset();
    if (started.sequence) actor.mode_until = std::numeric_limits<std::uint32_t>::max();   // till its rows have run (act_monsters)
    else actor.scheduled_action_ms = started.at_ms;
    actor.chase = started.target;
    actor.at_point = started.target < 0;
    actor.skill_x = int(std::floor(started.to_x * 5));
    actor.skill_y = int(std::floor(started.to_y * 5));
    if (const auto* skill = game_data_.skills.get(started.skill); skill && (skill->srvstfunc == ServerStartFunction::kImpInferno || skill->srvstfunc == ServerStartFunction::kBreath)) {
        const auto& frames = skill->srvstfunc == ServerStartFunction::kBreath ? skill->calc[1] : skill->calc[0];   // ThinkCtx::use
        actor.breath_until = std::uint32_t(d2d::rules::breath_end(int(started.at_ms / kFrameMs), d2d::rules::eval_calc(game_data_.skills, frames, {}, skill->id, 1))) * kFrameMs;
        actor.breath_state = true;                           // state 0xc, the start's: Imp Inferno's do (FUN_005d1350) reads it
    }
}

// A hit, a walk or a new cast ends a monster's mode, and the cast with it (FUN_005a7c20 -> FUN_00553990).
void HostShows::drop_cut_casts(std::span<const Monster> monsters) {
    std::erase_if(acting_, [&](const Monster& actor) {
        if (std::ranges::contains(starting_, actor.id, &Monster::id)) return true;
        const auto host = std::ranges::find(monsters, actor.id, &Monster::id);
        return host == monsters.end() || host->hit_points <= 0 || host->unit.walking || std::ranges::contains(std::array{ "GH", "KB", "DT", "DD" }, std::string_view(host->mode));
    });
    std::ranges::move(std::exchange(starting_, {}), std::back_inserter(acting_));
}

void HostShows::act_monsters(std::span<const Spot> players, std::uint32_t now_ms) {
    if (acting_.empty()) return;
    auto& fight = world_->fight;
    auto foes = foes_of(players);
    const d2d::game::Crowd nobody;
    std::vector<Monster> born;        // the host sends its own
    std::erase_if(acting_, [&](Monster& actor) {
        if (foes.empty()) return true;
        const auto made_from = fight.missiles.size();
        d2d::game::monster_update(game_data_, *world_->level, actor, foes, fight.spawning.game, now_ms, float(kFrameMs) / 1000, nobody, fight.missiles, std::span(&actor, 1), &born);
        fight.seed_missiles(made_from);
        const bool resting = actor.mode == "NU" || actor.mode == "WL" || actor.mode == "RN";
        const auto* rows = d2d::game::skill_seq(game_data_, game_data_.monsters.types[std::size_t(actor.type)], actor.skill);
        const bool done = rows ? std::size_t(actor.seq_done) >= rows->size() : actor.struck;
        return actor.breath < 0 && (resting || done);
    });
}

// A stand-in's client frame: its mode and channel shots (Blade Fury's as the client throws them, FUN_004f25a0), or its do when due.
void HostShows::act(StandIn& caster, std::uint32_t now_ms) {
    auto& fight = world_->fight;
    auto& hero = *caster.hero;
    fight.act_as(hero);
    if (!caster.do_at) {
        if (hero.pmode >= 0) fight.player_modes(false, now_ms, float(kFrameMs) / 1000);
        fight.player_shots(now_ms);
        fight.blade_sights(now_ms);
        return;
    }
    if (now_ms < *caster.do_at) return;
    caster.do_at.reset();
    fight.do_sounds(now_ms);
    if (const auto* skill = game_data_.skills.get(caster.skill); skill && hero.attack_mon >= 0
        && (skill->srvdofunc == ServerDoFunction::kChargedStrike || skill->srvdofunc == ServerDoFunction::kLightningStrike))
        fight.strike_bolts(*skill, std::size_t(hero.attack_mon), now_ms);
    hero.pmode = -1;
}

bool HostShows::idle() const {
    const auto& fight = world_->fight;
    return acting_.empty() && fight.missiles.empty() && fight.pending.empty() && std::ranges::none_of(casters_, [](const auto& caster) { return caster->hero->pmode >= 0; });
}

// With nothing in the air no missile names them: a player who left keeps no stand-in.
void HostShows::retire_casters() {
    if (casters_.empty()) return;
    world_->act_as(world_->lead());
    world_->fight.heroes.clear();
    world_->players.resize(1);
    casters_.clear();
}

// Each keeps its place in the list while anything flies: the missiles name them by it (Missile::struck).
void HostShows::sync(std::span<const Monster> monsters) {
    auto& shown = world_->fight.monsters;
    for (auto& gone : shown) gone.gone = !std::ranges::contains(monsters, gone.id, &Monster::id);
    for (const auto& host : monsters) {
        auto found = std::ranges::find(shown, host.id, &Monster::id);
        if (found == shown.end()) found = shown.insert(shown.end(), host);
        found->unit.x = host.unit.x;
        found->unit.y = host.unit.y;
        found->mode = host.mode;
        found->align = host.align;
        found->hit_points = host.hit_points > 0 ? int(kPlenty) : 0;
    }
}

void HostShows::step(const d2d::game::Level& level, const d2d::game::Spawning& rooms, std::span<const Monster> monsters, std::span<const Spot> players, std::uint32_t now_ms) {
    if (world_->level != &level) enter(level);
    if (idle()) {
        retire_casters();
        world_->fight.monsters.clear();
        stepped_ = now_ms;
        if (waiting_.empty() && starting_.empty()) return;
    }
    sync(monsters);
    drop_cut_casts(monsters);
    for (const auto& [player, started] : std::exchange(waiting_, {})) begin(player, started);
    while (std::int32_t(now_ms - stepped_) >= std::int32_t(kFrameMs)) {
        stepped_ += kFrameMs;
        for (const auto& caster : casters_) act(*caster, stepped_);
        act_monsters(players, stepped_);
        fly(rooms, players, stepped_);
    }
}

// Fight::world's missiles: what one does to a unit is the host's to say.
void HostShows::fly(const d2d::game::Spawning& rooms, std::span<const Spot> players, std::uint32_t now_ms) {
    auto& fight = world_->fight;
    const auto& level = *world_->level;
    auto& cues = world_->cues.due;
    const auto cast_cues = std::ptrdiff_t(cues.size());
    fight.missile_tick(now_ms);
    const auto flying = fight.flight_sounds(now_ms);
    const auto as_caster = [&](const Missile& missile) { if (auto* hero = fight.hero_of(missile.caster)) fight.act_as(*hero); };
    const auto strikes = [&](Missile& missile) {
        if (missile.skill < 0) return false;
        as_caster(missile);
        const bool moving = missile.velocity_x != 0 || missile.velocity_y != 0;
        for (std::size_t index = 0; index < fight.monsters.size(); ++index) {
            const auto& monster = fight.monsters[index];
            if (!monster.targetable() || d2d::rules::friends(2, monster.align) || std::ranges::contains(*missile.struck, int(index))) continue;
            const int size = game_data_.monsters.types[std::size_t(monster.type)].size;
            const bool reached = moving ? d2d::game::missile_struck(level, missile, monster.unit.x, monster.unit.y, size)
                                        : d2d::game::standing_struck(missile, monster.unit.x, monster.unit.y, size);
            if (reached && fight.skill_missile_hits(missile, index, now_ms)) return true;
        }
        return false;
    };
    const auto runs_out = [&](Missile& missile) {
        if (missile.skill < 0 || !missile.info || !std::ranges::contains(Fight::kNoUnitHit, missile.info->hit_func)) return;
        as_caster(missile);
        fight.burst(missile, now_ms);
    };
    auto struck = foes_of(players);
    d2d::game::missiles_update(level, fight.missiles, struck, fight.spawning.game, now_ms,
        [&](float x, float y) { return d2d::game::missile_rooms(game_data_, level, x, y, &rooms); }, strikes, [](int /*owner*/) { return true; }, runs_out);
    // The sounds a blow makes on its monster are the host's hit's, which come with it.
    cues.erase(std::remove_if(cues.begin() + cast_cues, cues.end(), [](const auto& cue) { return cue.unit >> 32 == d2d::game::unit_key(d2d::game::kSoundOnMonster, 0) >> 32; }), cues.end());
    fight.landing_sounds(flying, now_ms);
    fight.join_pending(now_ms);
}

}  // namespace d2d::client
