// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for replication.hpp: a View as what changed, and back. Out of
// the header (in ~120 files) with their visits over every event and section.
#include "replication.hpp"

#include "gamedata.hpp"
#include "inventory.hpp"
#include "level.hpp"
#include "loot.hpp"
#include "protocol.hpp"
#include "world.hpp"
#include "world_trade.hpp"

#include <d2s.hpp>
#include <d2s_items.hpp>
#include <d2s_write.hpp>
#include <game_clock.hpp>
#include <hire.hpp>
#include <light.hpp>
#include <log.hpp>
#include <motion.hpp>
#include <overlays.hpp>
#include <rules.hpp>
#include <shake.hpp>
#include <vendor.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <variant>
#include <vector>

namespace d2d::game {

namespace {
constexpr std::uint8_t kViewMessage = 0x70;
}

bool view_is_keyframe(std::span<const std::uint8_t> bytes) {
    return bytes.size() >= 2 && bytes[0] == kViewMessage && bytes[1] != 0;
}

// A View's bytes for a client, against what `enc` sent last (each other
// player carries its ghost and hostile bytes).
std::vector<std::uint8_t> encode_view(const GameData& game_data, const View& view, ViewEncoder& enc) {
    wire::Out out;
    out.u8(kViewMessage);                                      // our own id: game.exe has no packet for a whole view
    const int lvl = view.level ? view.level->id : -1;
    const bool key = enc.level != lvl;
    if (key) { enc.reset(); enc.level = lvl; }
    out.u8(key).i32(lvl);
    // 0: the player, what it wears and does, its merc, target, aura, boost.
    {
        wire::Out chunk;
        wire::unit(chunk, view.player);
        chunk.f32(view.path_target_x).f32(view.path_target_y);
        chunk.u8(view.running).u8(view.dead).u8(view.poisoned).u8(view.chilled).u8(view.stamina_blue).u8(view.stamina_shrine).i32(view.life_preview).i32(view.mana_preview).i32(view.curse).u8(view.stunned).i32(view.pmode).f32(view.prate).i32(view.walk_percent).i32(view.stance_rate).i32(view.armor_pool).i32(view.armor_max).u8(view.hostile_to_us).u32(view.seq_frame_ms).u8(std::uint8_t(view.seq_loop)).u8(view.uninterruptable).i32(view.stacks.count).i32(view.stacks.max);
        wire::one_shots(chunk, view.one_shots);   // its one-shot overlays (its casts': FUN_004c6140)
        chunk.u32(view.pmode_until).u8(view.knocked).i32(view.fhr);   // its get-hit's drawn frame (session/draw.cpp, FUN_00463390)
        chunk.u16(int(view.seq.size()));
        for (const auto& frame : view.seq) chunk.u8(frame.mode).u8(frame.frame).u8(frame.event);
        for (const auto look_byte : view.gfx) chunk.u8(look_byte);
        chunk.u16(view.gfx.ethereal).u8(view.gfx.holy_shield);
        std::string merc_type;
        if (view.merc) for (const auto& [merc_key, merc] : game_data.mercs) if (&merc.npc == view.merc->npc) merc_type = std::to_string(merc_key);
        chunk.u8(view.merc && !merc_type.empty());
        if (view.merc && !merc_type.empty()) {
            chunk.str(merc_type).str(view.merc->mode); wire::unit(chunk, view.merc->unit); chunk.i32(view.merc->fhr).i32(view.merc->id).i32(view.merc->type); wire::one_shots(chunk, view.merc->one_shots);
            chunk.u16(int(view.merc->states.size()));
            for (const auto state : view.merc->states) chunk.str(state);
        }
        chunk.u8(view.merc_sheet.has_value());             // the Hireling screen's numbers
        if (const auto& sheet = view.merc_sheet) {
            chunk.i32(sheet->level).i32(sheet->str).i32(sheet->dex).i32(sheet->min).i32(sheet->max).i32(sheet->defense).i32(sheet->life).i32(sheet->max_life).i32(sheet->cls);
            chunk.u32(std::uint32_t(sheet->exp)).u32(std::uint32_t(sheet->exp >> 32)).u32(std::uint32_t(sheet->next)).u32(std::uint32_t(sheet->next >> 32));
            for (const int resist : sheet->res) chunk.i32(resist);
            for (const int colour : sheet->colour) chunk.i32(colour);
        }
        chunk.i32(view.attack).i32(view.attack_skill).i32(view.aura).i32(view.day.phase).i32(view.day.time).u8(view.day.eclipse).i32(view.day.dimmed).i32(view.day.environment).u8(view.den_cleared).u8(view.diablo_red).i32(view.light_bonus);
        for (const auto quest : view.quest_log) chunk.u8(quest);
        for (const auto serial : view.quest_notices) chunk.put(serial);
        chunk.put(view.lan_panels.stash).put(view.lan_panels.orifice).i32(view.lan_panels.orifice_npc).i32(view.lan_panels.orifice_kind);
        for (const auto quest : view.game_quests) chunk.u16(quest);
        chunk.i32(view.den_left).i32(view.arreat_left);
        const auto& panel = view.panel;
        for (const std::int64_t number : { panel.next, panel.defense }) chunk.u32(std::uint32_t(number)).u32(std::uint32_t(std::uint64_t(number) >> 32));
        for (const auto* numbers : { &panel.res, &panel.res_cap }) for (const auto number : *numbers) chunk.i32(int(number));
        for (const auto number : panel.bonus) chunk.i32(int(number));
        // The maxima's percents and the items' flat life and mana; the flat stamina (max_flat[2]) only the host's
        // update_fighters reads, so it doesn't go over the wire.
        for (const auto number : panel.max_percent) chunk.i32(int(number));
        for (std::size_t k = 0; k < 2; ++k) chunk.i32(int(panel.max_flat[k]));
        for (const auto& line : panel.attack)
            chunk.i32(line.skill).u8(line.damage).i32(line.min).i32(line.max).u8(line.damage_colour).i32(line.attack_rating).u8(line.ar_colour);
        chunk.u8(panel.blue).u8(panel.red);
        chunk.u16(int(view.stat_sum.size()));
        for (const auto& [stat, val] : view.stat_sum) chunk.u16(stat).i32(val);
        chunk.u16(int(view.boost.size()));
        for (const auto& [stat, val] : view.boost) chunk.i32(stat).i32(val);
        chunk.u8(view.boost_code);
        chunk.u16(int(view.tome_counts.size()));
        for (const auto& [skill, count] : view.tome_counts) chunk.i32(skill).i32(count);
        chunk.i32(view.gold_lost);
        chunk.u8(view.hand_status[0]).u8(view.hand_status[1]);
        chunk.u16(int(view.buffs.size()));
        for (const int buff : view.buffs) chunk.i32(buff);
        chunk.u16(int(view.effects.size()));
        for (const auto& effect : view.effects)
            chunk.u8(effect.kind).i32(effect.code).u32(std::uint32_t(effect.instance)).u32(std::uint32_t(effect.instance >> 32)).u32(effect.remaining_ms).u8(effect.dismissible);
        chunk.u16(int(view.aura_states.size()));
        for (const auto state : view.aura_states) chunk.str(state);
        wire::section(out, enc.section[0], std::move(chunk.bytes));
    }
    // 1: pets and the other players, 2: missiles.
    {
        wire::Out chunk;
        for (const auto* pets : { &view.pets, &view.party_pets }) {
            chunk.u16(int(pets->size()));
            for (const auto& pet : *pets) {
                wire::npc(chunk, pet.npc); wire::unit(chunk, pet.unit); chunk.str(pet.mode).str(pet.pettype).u8(pet.life); wire::one_shots(chunk, pet.one_shots);
                chunk.i32(pet.fhr).i32(pet.id).u32(pet.owner).i32(pet.type).i32(pet.fade).u16(int(pet.states.size()));
                for (const auto state : pet.states) chunk.str(state);
            }
        }
        chunk.u16(int(view.others.size()));
        for (const auto& other : view.others) {
            wire::unit(chunk, other.unit);
            chunk.u8(other.cls).str(other.name).u32(other.id).i32(other.mode).u8(other.running);
            for (const auto look_byte : other.gfx) chunk.u8(look_byte);
            chunk.u16(other.gfx.ethereal).u8(other.gfx.holy_shield);
            chunk.u16(int(other.states.size()));
            for (const auto state : other.states) chunk.str(state);
            chunk.u8(other.ghost).u8(other.hostile).i32(other.walk_percent); wire::one_shots(chunk, other.one_shots);
            chunk.i32(other.stacks.count).i32(other.stacks.max);
        }
        chunk.u8(view.ghost).u8(view.all_dead).u16(int(view.bodies.size()));
        for (const auto& body : view.bodies) {
            chunk.f32(body.x).f32(body.y).u8(body.dir).i32(body.id).u8(body.cls).f32(body.raised).u8(body.raisers);
            for (const auto look_byte : body.gfx) chunk.u8(look_byte);
            chunk.u16(body.gfx.ethereal).u8(body.gfx.holy_shield);
        }
        chunk.i32(view.party).u16(int(view.roster.size()));
        for (const auto& row : view.roster)
            chunk.u32(row.id).str(row.name).u8(row.cls).i32(row.level).i32(row.party).i32(row.area).u8(row.button).i32(row.life).u32(row.flags).u32(row.their_flags);
        wire::section(out, enc.section[1], std::move(chunk.bytes));
    }
    {
        wire::Out chunk;
        chunk.u32(view.clock_ms);
        chunk.u16(int(view.missiles.size()));
        for (const auto& missile : view.missiles) {
            chunk.str(missile.info->name).f32(missile.x).f32(missile.y).u8(missile.dir).u32(missile.born).i32(missile.sound).i32(missile.anim_rate).i32(missile.motion_z).u32(missile.dies);
            for (const auto value : missile.motion.position) chunk.i32(value);
            for (const auto value : missile.motion.velocity) chunk.i32(value);
            const auto& toss = missile.motion.toss;
            chunk.i32(toss.height).i32(toss.frames).i32(toss.pull).u8(toss.ends).i32(toss.bounces).i32(toss.keep).u8(missile.motion.ahead > 0);
            chunk.i32(missile.motion.pull).u8(missile.motion.until_over).i32(missile.motion.from);
            for (const auto value : missile.motion.limit) chunk.i32(value);
            chunk.i32(missile.light);
        }
        wire::section(out, enc.section[2], std::move(chunk.bytes));
    }
    // 3: the ground, 4: fires.
    {
        wire::Out chunk;
        chunk.u16(int(view.ground.size()));
        // The row only of an identified item, as FUN_0062cbe0's cases 5 and 7 read one: its picture and tint (Scene::flippy_file, item_map).
        const auto named_row = [](const d2d::d2s::Item& item) { return !item.identified ? -1 : item.quality == 7 ? item.unique_id : item.quality == 5 ? item.set_id : -1; };
        for (const auto& ground_item : view.ground)
            chunk.i32(ground_item.id).u8(ground_item.item.quality).i32(named_row(ground_item.item)).str(ground_item.item.code).i32(ground_item.gold).f32(ground_item.x).f32(ground_item.y).u32(ground_item.now_ms).str(ground_item.label).u8(ground_item.rgb[0]).u8(ground_item.rgb[1]).u8(ground_item.rgb[2]);
        wire::section(out, enc.section[3], std::move(chunk.bytes));
    }
    {
        wire::Out chunk;
        chunk.u16(int(view.fires.size()));
        for (const auto& fire : view.fires) chunk.f32(fire.x).f32(fire.y).u8(fire.npc == &game_data.afterglow ? 2 : fire.npc == &game_data.trap_fires[1]).u32(fire.born);
        chunk.u16(int(view.portals.size()));
        for (const auto& portal : view.portals) chunk.f32(portal.x).f32(portal.y).i32(portal.destination).u32(portal.born).u8(portal.which);
        chunk.u16(int(view.corpses.size()));
        for (const auto& corpse : view.corpses) {
            chunk.f32(corpse.x).f32(corpse.y).u8(corpse.dir).u8(corpse.which);
            for (const auto look_byte : corpse.gfx) chunk.u8(look_byte);
            chunk.u16(corpse.gfx.ethereal).u8(corpse.gfx.holy_shield);
        }
        wire::section(out, enc.section[4], std::move(chunk.bytes));
    }
    // The owner's character: 5 its header (in its save form), 7 its stats
    // and skills (they change with every tick of regeneration), 6 its items,
    // the item in hand and the store's stock; then the hire list.
    {
        wire::Out chunk;
        std::vector<std::byte> save;
        if (game_data.item_tables && view.has_character)
            try { save = d2d::d2s::write_save({}, view.header, {}, {}, *game_data.item_tables); }
            catch (const std::exception& error) { d2d::log::warn("the character didn't encode: {}", error.what()); }
        chunk.u32(std::uint32_t(save.size()));
        for (const auto byte : save) chunk.u8(int(byte));
        wire::section(out, enc.section[5], std::move(chunk.bytes));
    }
    {
        wire::Out chunk;
        for (const auto x : view.stats.values) chunk.u32(std::uint32_t(x));   // the save's widths: 32 bits at most
        for (const auto skill_level : view.stats.skills) chunk.u8(skill_level);
        wire::section(out, enc.section[7], std::move(chunk.bytes));
    }
    {
        wire::Out chunk;
        chunk.u8(game_data.item_tables && view.has_character);
        if (game_data.item_tables && view.has_character) {
            wire::items(chunk, view.items, *game_data.item_tables);
            wire::items(chunk, view.merc_items, *game_data.item_tables);
            chunk.u8(view.held.has_value());
            if (view.held) wire::items(chunk, { *view.held }, *game_data.item_tables);
            chunk.u8(view.store.has_value());
            if (view.store) {
                const auto& store = *view.store;
                chunk.i32(store.npc).i32(store.vendor).i32(store.hc_idx).str(store.npc_id).u8(store.gamble).i32(store.reduced);
                chunk.u16(int(store.perm.size()));
                for (const auto& perm_code : store.perm) chunk.str(perm_code);
                for (const auto& tab : store.tabs) wire::items(chunk, tab, *game_data.item_tables);
            }
        }
        wire::section(out, enc.section[6], std::move(chunk.bytes));
    }
    {
        const auto& trade = view.trade;
        wire::Out chunk;
        chunk.u8(int(trade.state));
        if (trade.state != PlayerTrade::State::none) {
            chunk.u8(int(trade.they_accepted) | int(trade.locked) << 1).i32(trade.with).i32(trade.our_gold).i32(trade.their_gold).u32(trade.revision).str(trade.name);
            chunk.u8(game_data.item_tables.has_value());
            if (game_data.item_tables) wire::items(chunk, trade.theirs, *game_data.item_tables);
        }
        wire::section(out, enc.section[9], std::move(chunk.bytes));
    }
    {
        wire::Out chunk;
        chunk.u16(int(view.hire_offers.size()));
        for (const auto& offer : view.hire_offers)
            chunk.i32(offer.id).i32(offer.level).i32(offer.life).i32(offer.str).i32(offer.dex).i32(offer.cost).i32(offer.def).i32(offer.dmg_min).i32(offer.dmg_max)
             .u32(offer.exp).u32(offer.seed).i32(offer.name);
        out.u8(1).u32(std::uint32_t(chunk.bytes.size()));                  // small: always
        out.bytes.insert(out.bytes.end(), chunk.bytes.begin(), chunk.bytes.end());
    }
    // Monsters: the looks and states that changed, and those gone.
    {
        std::vector<std::pair<int, std::vector<std::uint8_t>>> looks, states;
        std::unordered_set<int> here;
        for (const auto& monster : view.monsters) {
            here.insert(monster.id);
            wire::Out look_chunk, state_chunk;
            wire::monster_look(look_chunk, monster);
            wire::monster_state(state_chunk, monster);
            if (auto& was = enc.look[monster.id]; was != look_chunk.bytes) { looks.emplace_back(monster.id, look_chunk.bytes); was = std::move(look_chunk.bytes); }
            if (auto& was = enc.state[monster.id]; was != state_chunk.bytes) { states.emplace_back(monster.id, state_chunk.bytes); was = std::move(state_chunk.bytes); }
        }
        std::vector<int> gone;
        for (auto entry = enc.look.begin(); entry != enc.look.end();)
            if (!here.contains(entry->first)) { gone.push_back(entry->first); enc.state.erase(entry->first); entry = enc.look.erase(entry); }
            else ++entry;
        for (const auto* list : { &looks, &states }) {
            out.u16(int(list->size()));
            for (const auto& [id, encoded] : *list) { out.i32(id); out.bytes.insert(out.bytes.end(), encoded.begin(), encoded.end()); }
        }
        out.u16(int(gone.size()));
        for (const int id : gone) out.i32(id);
    }
    // NPCs as they patrol: those that changed.
    {
        enc.npc.resize(view.npc_states.size());
        std::vector<std::size_t> changed;
        std::vector<std::vector<std::uint8_t>> now(view.npc_states.size());
        for (std::size_t i = 0; i < view.npc_states.size(); ++i) {
            wire::Out unchanged;
            wire::unit(unchanged, view.npc_states[i]);
            if (unchanged.bytes != enc.npc[i]) { changed.push_back(i); enc.npc[i] = unchanged.bytes; }
            now[i] = std::move(unchanged.bytes);
        }
        out.u16(int(view.npc_states.size())).u16(int(changed.size()));
        for (const auto index : changed) { out.u16(int(index)); out.bytes.insert(out.bytes.end(), now[index].begin(), now[index].end()); }
    }
    // Who they are (View::npc_keys), when the lists changed (a room came up).
    {
        wire::Out chunk;
        chunk.u16(int(view.npc_keys.size()));
        for (const auto& listed : view.npc_keys) chunk.i32(listed.level).i32(listed.hc_idx).i32(listed.object_id).f32(listed.x).f32(listed.y).u8(listed.palace).i32(listed.quest);
        wire::section(out, enc.section[8], std::move(chunk.bytes));
    }
    // What happened: events and sounds (never repeated).
    out.u16(int(view.events.size()));
    for (const auto& event : view.events) {
        if (const auto* level_changed = std::get_if<ev::LevelChanged>(&event)) out.u8(0).i32(level_changed->from ? level_changed->from->id : -1).u8(int(level_changed->keep_map) | int(level_changed->warp) << 1 | int(level_changed->warp_skill) << 2);
        else if (const auto* speech = std::get_if<ev::Speech>(&event)) out.u8(2).i32(speech->npc).i32(speech->string);
        else if (const auto* news = std::get_if<ev::QuestNews>(&event)) out.u8(3).i32(news->quest).i32(news->state);
        else if (const auto* music = std::get_if<ev::MusicCue>(&event)) out.u8(4).i32(music->sound).i32(music->jingle_ms).i32(music->back_ms).u8(music->from_block ? 1 : 0);
        else if (std::holds_alternative<ev::Reassigned>(event)) out.u8(5);
        else if (std::holds_alternative<ev::Lightning>(event)) out.u8(6);
        else if (const auto* quake = std::get_if<ev::QuestQuake>(&event)) out.u8(7).u8(int(quake->kind));
        else if (const auto* refused = std::get_if<ev::TradeResult>(&event)) out.u8(8).u8(int(refused->result)).i32(refused->npc);
        else if (const auto* dip = std::get_if<ev::AmbientDip>(&event)) out.u8(9).i32(dip->fade_in).i32(dip->hold).i32(dip->back).i32(dip->level);
        else if (const auto* service = std::get_if<ev::ServiceResult>(&event)) out.u8(10).i32(service->npc).u8(service->kind);
        else if (const auto* said = std::get_if<ev::Message>(&event)) out.u8(11).u8(int(said->kind)).str(said->name).str(said->text).u8(said->sub);
        else if (const auto* stones = std::get_if<ev::StoneOrder>(&event)) { out.u8(12); for (const int stone : stones->order) out.u8(stone); }
        else if (const auto* unique = std::get_if<ev::UniqueEvent>(&event)) out.u8(13).u8(unique->event);
        else if (const auto* cursor = std::get_if<ev::UseCursor>(&event)) out.u8(14).i32(cursor->item);
        else if (const auto* shaken = std::get_if<ev::Quake>(&event)) out.u8(15).i32(shaken->quake.power).u32(shaken->quake.rise).u32(shaken->quake.hold).u32(shaken->quake.fall);
        else if (const auto* logs = std::get_if<ev::QuestLogs>(&event)) { out.u8(16); for (const int state : logs->states) out.u8(state); }
        else {
            const auto& open_ui = std::get<ev::OpenUI>(event);
            out.u8(1).u8(int(open_ui.kind)).i32(open_ui.npc).u16(int(open_ui.quest.size()));
            for (const auto& message : open_ui.quest) out.i32(message.string).u8(message.greet);
        }
    }
    out.u16(int(view.sounds.size()));
    for (const auto& cue : view.sounds) out.u32(cue.when_ms).i32(cue.sound).f32(cue.x).f32(cue.y).i32(cue.owner).put(cue.unit).u8(cue.hush);   // unit, hush: a class line the client drops while its speech plays, or a repeat
    return out.bytes;
}

// The host's World clock in a View message: it heads the missiles' section, the third, so the two before it are
// stepped over. Nothing when that section is unchanged or the message is cut short.
static std::optional<std::uint32_t> sent_clock(std::span<const std::uint8_t> bytes) {
    wire::In input{ bytes };
    static_cast<void>(input.get<std::uint8_t>());   // keyframe
    static_cast<void>(input.get<std::int32_t>());   // level
    for (int skipped = 0; skipped < 2; ++skipped) {
        if (!input.get<std::uint8_t>()) continue;
        const std::size_t length = input.get<std::uint32_t>();
        if (!input.ok || length > bytes.size() - input.offset) return std::nullopt;
        input.offset += length;
    }
    if (!input.get<std::uint8_t>()) return std::nullopt;
    static_cast<void>(input.get<std::uint32_t>());   // its length
    const auto clock = input.get<std::uint32_t>();
    if (!input.ok) return std::nullopt;
    return clock;
}

// encode_view's inverse onto `view`: false on malformed bytes. With `host_clock`, the times the View carries are
// read onto the reader's clock, at `our_ms` (missiles are left to the caller).
static bool read_view(const GameData& game_data, std::span<const std::uint8_t> bytes, View& view,
                      d2d::rules::HostClock* host_clock, std::uint32_t our_ms) {
    if (bytes.empty() || bytes[0] != kViewMessage) return false;
    wire::In input{ bytes };
    if (host_clock) {
        const auto clock = sent_clock(bytes);
        if (clock) static_cast<void>(host_clock->follow(*clock, our_ms));   // an unchanged one says nothing new
        input.host_ms = clock.value_or(view.clock_ms);
        input.clock = *host_clock;
        input.our_ms = our_ms;
    }
    auto byte = [&] { return int(input.get<std::uint8_t>()); };
    auto u16 = [&] { return int(input.get<std::uint16_t>()); };
    auto i32 = [&] { return int(input.get<std::int32_t>()); };
    auto f32 = [&] { return input.get<float>(); };
    auto u32 = [&] { return input.get<std::uint32_t>(); };
    const bool keyframe = byte() != 0;
    const int level_id = i32();
    if (!input.ok) return false;
    if (keyframe) { view.monsters.clear(); view.npc_states.clear(); }
    view.level = level_of(game_data, level_id);
    std::optional<std::vector<View::Shot>> missiles;   // on the host's clock: shown only once the whole View applies, when the caller moves them onto its own
    std::uint32_t missiles_clock_ms = 0;
    // A section's body, or nothing when it's unchanged.
    auto body = [&](auto&& read) {
        if (!byte()) return;
        const std::size_t length = u32(), end = input.offset + length;
        if (!input.ok || end > bytes.size()) { input.ok = false; return; }
        read();
        if (input.offset != end) input.ok = false;
    };
    body([&] {
        view.player = wire::unit(input);
        view.path_target_x = f32(); view.path_target_y = f32();
        view.running = byte(); view.dead = byte(); view.poisoned = byte(); view.chilled = byte(); view.stamina_blue = byte(); view.stamina_shrine = byte(); view.life_preview = i32(); view.mana_preview = i32(); view.curse = i32(); view.stunned = byte(); view.pmode = i32(); view.prate = f32(); view.walk_percent = i32(); view.stance_rate = i32(); view.armor_pool = i32(); view.armor_max = i32(); view.hostile_to_us = byte() != 0; view.seq_frame_ms = u32(); view.seq_loop = byte(); view.uninterruptable = byte(); view.stacks.count = i32(); view.stacks.max = i32();
        view.one_shots = wire::one_shots(input);
        view.pmode_until = input.time(); view.knocked = byte() != 0; view.fhr = i32();
        view.seq.clear();
        for (int count = u16(); count > 0 && input.ok; --count) {
            const auto mode = std::uint8_t(byte()), frame = std::uint8_t(byte()), event = std::uint8_t(byte());
            view.seq.push_back({ mode, frame, event });
        }
        for (auto& look_byte : view.gfx) look_byte = std::uint8_t(byte());
        view.gfx.ethereal = std::uint16_t(u16());
        view.gfx.holy_shield = byte() != 0;
        view.merc.reset();
        if (byte()) {
            const auto type = input.str();
            const auto mode = wire::intern(input.str());
            const auto unit = wire::unit(input);
            const int fhr = i32();   // its faster hit recovery: its get-hit's drawn frames (session/view.cpp)
            const int merc_id = i32(), merc_type = i32();
            auto shots = wire::one_shots(input);
            std::vector<std::string_view> states;
            for (int count = u16(); count > 0 && input.ok; --count) states.push_back(wire::intern(input.str()));
            if (const auto found = game_data.mercs.find(std::atoi(type.c_str())); found != game_data.mercs.end())
                view.merc = View::Merc{ unit, &found->second.npc, mode, fhr, std::move(shots), std::move(states), merc_id, merc_type };
        }
        view.merc_sheet.reset();
        if (byte()) {
            View::MercSheet sheet;
            sheet.level = i32(); sheet.str = i32(); sheet.dex = i32(); sheet.min = i32(); sheet.max = i32(); sheet.defense = i32(); sheet.life = i32(); sheet.max_life = i32(); sheet.cls = i32();
            const std::uint64_t exp_low = u32(), exp_high = u32(), next_low = u32(), next_high = u32();
            sheet.exp = std::int64_t(exp_low | exp_high << 32); sheet.next = std::int64_t(next_low | next_high << 32);
            for (auto& resist : sheet.res) resist = i32();
            for (auto& colour : sheet.colour) colour = i32();
            view.merc_sheet = sheet;
        }
        view.attack = i32(); view.attack_skill = i32(); view.aura = i32(); view.day.phase = std::clamp(i32(), 0, 5); view.day.time = std::clamp(i32(), 0, 360 * d2d::rules::kDayScale); view.day.eclipse = byte() != 0; view.day.dimmed = std::clamp(i32(), 0, 255); view.day.environment = std::clamp(i32(), 0, 255); view.den_cleared = byte() != 0; view.diablo_red = byte() != 0; view.light_bonus = i32();
        for (auto& quest : view.quest_log) quest = std::uint8_t(byte());
        for (auto& serial : view.quest_notices) serial = input.get<std::uint64_t>();
        view.lan_panels.stash = input.get<std::uint64_t>();
        view.lan_panels.orifice = input.get<std::uint64_t>();
        view.lan_panels.orifice_npc = i32();
        view.lan_panels.orifice_kind = i32();
        for (auto& quest : view.game_quests) quest = std::uint16_t(u16());
        view.den_left = i32();
        view.arreat_left = i32();
        auto& panel = view.panel;
        for (auto* number : { &panel.next, &panel.defense }) { const std::uint64_t low = u32(), high = u32(); *number = std::int64_t(low | high << 32); }
        for (auto* numbers : { &panel.res, &panel.res_cap }) for (auto& number : *numbers) number = i32();
        for (auto& number : panel.bonus) number = i32();
        for (auto& number : panel.max_percent) number = i32();
        for (std::size_t k = 0; k < 2; ++k) panel.max_flat[k] = i32();
        for (auto& line : panel.attack) {
            line.skill = i32(); line.damage = byte() != 0; line.min = i32(); line.max = i32(); line.damage_colour = byte();
            line.attack_rating = i32(); line.ar_colour = byte();
        }
        panel.blue = std::uint8_t(byte()); panel.red = std::uint8_t(byte());
        view.stat_sum.clear();
        for (int count = u16(); count > 0 && input.ok; --count) { const int stat = u16(); view.stat_sum.emplace_back(stat, i32()); }
        view.boost.clear();
        for (int count = u16(); count > 0 && input.ok; --count) { const int stat = i32(); view.boost.emplace_back(stat, i32()); }
        view.boost_code = byte();
        view.tome_counts.clear();
        for (int count = u16(); count > 0 && input.ok; --count) { const int skill = i32(); view.tome_counts.emplace_back(skill, i32()); }
        view.gold_lost = i32();
        view.hand_status = { byte(), byte() };
        view.buffs.clear();
        for (int count = u16(); count > 0 && input.ok; --count) view.buffs.push_back(i32());
        view.effects.clear();
        for (int count = u16(); count > 0 && input.ok; --count) {
            const int kind = byte(), code = i32();
            const std::uint64_t low = u32(), high = u32();
            const auto remaining = u32();
            const int dismissible = byte();
            if (kind > 1 || dismissible > 1) { input.ok = false; break; }
            view.effects.push_back({ kind, code, low | (high << 32), remaining, dismissible != 0 });
        }
        view.aura_states.clear();
        for (int count = u16(); count > 0 && input.ok; --count) view.aura_states.push_back(wire::intern(input.str()));
    });
    body([&] {
        for (auto* pets : { &view.pets, &view.party_pets }) {
            pets->clear();
            for (int count = u16(); count > 0 && input.ok; --count) {
                auto npc = wire::npc(input);
                const auto unit = wire::unit(input);
                const auto mode = wire::intern(input.str());
                const auto pettype = wire::intern(input.str());
                const int life = input.get<std::uint8_t>();
                auto shots = wire::one_shots(input);
                const int fhr = i32();
                const int id = i32();
                const auto owner = input.get<std::uint32_t>();
                const int type = i32();
                const int fade = i32();
                std::vector<std::string_view> states;
                for (int states_left = u16(); states_left > 0 && input.ok; --states_left) states.push_back(wire::intern(input.str()));
                pets->push_back({ std::move(npc), unit, mode, pettype, life, std::move(shots), fhr, std::move(states), id, owner, type, fade });
            }
        }
        view.others.clear();
        for (int count = u16(); count > 0 && input.ok; --count) {
            View::OtherPlayer other;
            other.unit = wire::unit(input);
            other.cls = byte(); other.name = input.str(); other.id = u32(); other.mode = i32(); other.running = byte() != 0;
            for (auto& look_byte : other.gfx) look_byte = std::uint8_t(byte());
            other.gfx.ethereal = std::uint16_t(u16());
            other.gfx.holy_shield = byte() != 0;
            for (int states = u16(); states > 0 && input.ok; --states) other.states.push_back(wire::intern(input.str()));
            other.ghost = byte() != 0; other.hostile = byte() != 0; other.walk_percent = i32();
            other.one_shots = wire::one_shots(input);
            other.stacks.count = i32(); other.stacks.max = i32();
            view.others.push_back(std::move(other));
        }
        view.ghost = byte() != 0; view.all_dead = byte() != 0;
        view.bodies.clear();
        for (int count = u16(); count > 0 && input.ok; --count) {
            View::Body lying;
            lying.x = f32(); lying.y = f32(); lying.dir = byte(); lying.id = i32(); lying.cls = byte(); lying.raised = f32(); lying.raisers = byte();
            for (auto& look_byte : lying.gfx) look_byte = std::uint8_t(byte());
            lying.gfx.ethereal = std::uint16_t(u16());
            lying.gfx.holy_shield = byte() != 0;
            view.bodies.push_back(lying);
        }
        view.party = i32();
        view.roster.clear();
        for (int count = u16(); count > 0 && input.ok; --count) {
            View::RosterRow row;
            row.id = u32(); row.name = input.str(); row.cls = byte(); row.level = i32(); row.party = i32(); row.area = i32(); row.button = byte(); row.life = i32(); row.flags = u32(); row.their_flags = u32();
            view.roster.push_back(std::move(row));
        }
    });
    body([&] {
        missiles.emplace();
        missiles_clock_ms = u32();
        for (int count = u16(); count > 0 && input.ok; --count) {
            const auto name = input.str();
            const float x = f32(), y = f32();
            const int dir = byte();
            const auto born = u32();
            const int sound = i32(), anim_rate = i32(), motion_z = i32();
            const auto dies = u32();
            d2d::rules::MotionRecord motion;
            for (auto& value : motion.position) value = i32();
            for (auto& value : motion.velocity) value = i32();
            auto& toss = motion.toss;
            toss.height = i32(); toss.frames = i32(); toss.pull = i32(); toss.ends = byte() != 0; toss.bounces = i32(); toss.keep = i32();
            motion.ahead = byte() != 0 ? 1 : 0;
            motion.pull = i32(); motion.until_over = byte() != 0; motion.from = i32();
            for (auto& value : motion.limit) value = i32();
            const int light = i32();
            if (const auto found = game_data.missiles.find(name); found != game_data.missiles.end())
                missiles->push_back({ &found->second, x, y, dir, born, sound, anim_rate, motion_z, dies, std::nullopt, motion, light, born });
        }
    });
    body([&] {
        view.ground.clear();
        for (int count = u16(); count > 0 && input.ok; --count) {
            Loot::GroundItem ground_item;
            ground_item.id = i32(); ground_item.item.quality = byte();
            (ground_item.item.quality == 5 ? ground_item.item.set_id : ground_item.item.unique_id) = i32();
            ground_item.item.code = input.str(); ground_item.gold = i32(); ground_item.x = f32(); ground_item.y = f32(); ground_item.now_ms = input.time(); ground_item.label = input.str();
            for (auto& channel : ground_item.rgb) channel = std::uint8_t(byte());
            view.ground.push_back(std::move(ground_item));
        }
    });
    body([&] {
        view.fires.clear();
        for (int count = u16(); count > 0 && input.ok; --count) {
            const float x = f32(), y = f32();
            const int which = byte();
            view.fires.push_back({ x, y, which == 2 ? &game_data.afterglow : &game_data.trap_fires[which ? 1 : 0], input.time() });
        }
        view.portals.clear();
        for (int count = u16(); count > 0 && input.ok; --count) {
            View::Portal portal{};
            portal.x = f32(); portal.y = f32(); portal.destination = i32(); portal.born = input.time(); portal.which = byte();
            view.portals.push_back(portal);
        }
        view.corpses.clear();
        for (int count = u16(); count > 0 && input.ok; --count) {
            View::Corpse corpse{};
            corpse.x = f32(); corpse.y = f32(); corpse.dir = byte(); corpse.which = byte();
            for (auto& look_byte : corpse.gfx) look_byte = std::uint8_t(byte());
            corpse.gfx.ethereal = std::uint16_t(u16());
            corpse.gfx.holy_shield = byte() != 0;
            view.corpses.push_back(corpse);
        }
    });
    body([&] {
        const std::size_t length = u32();
        if (length == 0 || !game_data.item_tables) { view.has_character = false; input.offset += length; return; }
        if (input.offset + length > bytes.size()) { input.ok = false; return; }
        try { view.header = d2d::d2s::parse_header(std::as_bytes(bytes.subspan(input.offset, length))); }
        catch (const std::exception&) { input.ok = false; return; }
        input.offset += length;
        view.has_character = true;
    });
    body([&] {
        for (auto& x : view.stats.values) x = u32();
        for (auto& skill_level : view.stats.skills) skill_level = std::uint8_t(byte());
    });
    body([&] {
        if (!byte() || !game_data.item_tables) return;
        view.items = wire::items(input, *game_data.item_tables);
        view.merc_items = wire::items(input, *game_data.item_tables);
        view.held.reset();
        if (byte()) if (auto held_items = wire::items(input, *game_data.item_tables); held_items.size() == 1) view.held = std::move(held_items[0]);
        view.store.reset();
        if (byte()) {
            Store store;
            store.npc = i32(); store.vendor = i32(); store.hc_idx = i32(); store.npc_id = input.str(); store.gamble = byte(); store.reduced = i32();
            for (int k = u16(); k > 0 && input.ok; --k) store.perm.push_back(input.str());
            for (auto& tab : store.tabs) tab = wire::items(input, *game_data.item_tables);
            store.header = view.header;
            view.store = std::move(store);
        }
    });
    body([&] {
        const int state = byte();
        if (state > int(PlayerTrade::State::accepted)) { input.ok = false; return; }
        auto& trade = view.trade = {};
        trade.state = PlayerTrade::State(state);
        if (trade.state == PlayerTrade::State::none) return;
        const int flags = byte();
        trade.they_accepted = (flags & 1) != 0; trade.locked = (flags & 2) != 0;
        trade.with = i32(); trade.our_gold = i32(); trade.their_gold = i32(); trade.revision = u32(); trade.name = input.str();
        if (byte() && game_data.item_tables) trade.theirs = wire::items(input, *game_data.item_tables);
    });
    body([&] {
        view.hire_offers.clear();
        for (int k = u16(); k > 0 && input.ok; --k) {
            d2d::rules::MercOffer offer;
            offer.id = i32(); offer.level = i32(); offer.life = i32(); offer.str = i32(); offer.dex = i32(); offer.cost = i32(); offer.def = i32();
            offer.dmg_min = i32(); offer.dmg_max = i32(); offer.exp = u32(); offer.seed = u32(); offer.name = i32();
            view.hire_offers.push_back(offer);
        }
    });
    // Monsters: looks (new ones too), states, the gone.
    auto mon = [&](int id) -> Monster& {
        const int monster_index = view.monster(id);
        if (monster_index >= 0) return view.monsters[std::size_t(monster_index)];
        view.monsters.emplace_back().id = id;
        return view.monsters.back();
    };
    for (int count = u16(); count > 0 && input.ok; --count) {
        auto& monster = mon(i32());
        wire::monster_look(input, monster);
        if (monster.type < 0 || std::size_t(monster.type) >= game_data.monsters.types.size()) return false;
        monster.killable = game_data.monsters.types[std::size_t(monster.type)].killable;   // not sent: MonStats', as make_monster's
    }
    for (int count = u16(); count > 0 && input.ok; --count) wire::monster_state(input, mon(i32()));
    for (int count = u16(); count > 0 && input.ok; --count) {
        const int monster_index = view.monster(i32());
        if (monster_index >= 0) view.monsters.erase(view.monsters.begin() + monster_index);
    }
    // NPCs.
    view.npc_states.resize(std::size_t(u16()));
    for (int count = u16(); count > 0 && input.ok; --count) {
        const auto npc_index = std::size_t(u16());
        auto unit = wire::unit(input);
        if (npc_index < view.npc_states.size()) view.npc_states[npc_index] = std::move(unit);
    }
    body([&] {
        view.npc_keys.clear();
        for (int count = u16(); count > 0 && input.ok; --count) {
            View::NpcKey listed;
            listed.level = i32(); listed.hc_idx = i32(); listed.object_id = i32(); listed.x = f32(); listed.y = f32(); listed.palace = byte(); listed.quest = i32();
            view.npc_keys.push_back(listed);
        }
    });
    view.events.clear();
    for (int k = u16(); k > 0 && input.ok; --k) {
        const int kind_byte = byte();
        if (kind_byte == 0) {
            const Level* from = level_of(game_data, i32());
            const int how = byte();
            if (from) view.events.push_back(ev::LevelChanged{ from, (how & 1) != 0, (how & 2) != 0, (how & 4) != 0 });
        } else if (kind_byte == 2) {
            const int npc = i32();
            view.events.push_back(ev::Speech{ npc, i32() });
        } else if (kind_byte == 3) {
            const int quest = i32();
            view.events.push_back(ev::QuestNews{ quest, i32() });
        } else if (kind_byte == 4) {
            ev::MusicCue music{ .sound = i32() };
            music.jingle_ms = i32(); music.back_ms = i32(); music.from_block = byte() != 0;
            view.events.push_back(music);
        } else if (kind_byte == 5) {
            view.events.push_back(ev::Reassigned{});
        } else if (kind_byte == 6) {
            view.events.push_back(ev::Lightning{});
        } else if (kind_byte == 7) {
            const auto kind = byte();
            if (kind > d2d::rules::QuestQuake::duriel) return false;
            view.events.push_back(ev::QuestQuake{ d2d::rules::QuestQuake::Kind(kind) });
        } else if (kind_byte == 8) {
            const auto result = d2d::rules::Trade(byte());
            if (result != d2d::rules::Trade::hireling && result != d2d::rules::Trade::refused && result != d2d::rules::Trade::no_room && result != d2d::rules::Trade::no_gold) return false;
            view.events.push_back(ev::TradeResult{ result, i32() });
        } else if (kind_byte == 9) {
            const int fade_in = i32(), hold = i32(), back = i32();
            view.events.push_back(ev::AmbientDip{ fade_in, hold, back, i32() });
        } else if (kind_byte == 10) {
            const int npc = i32();
            view.events.push_back(ev::ServiceResult{ npc, byte() });
        } else if (kind_byte == 12) {
            ev::StoneOrder stones;
            for (auto& stone : stones.order) stone = byte();
            view.events.push_back(std::move(stones));
        } else if (kind_byte == 13) {
            view.events.push_back(ev::UniqueEvent{ byte() });
        } else if (kind_byte == 14) {
            view.events.push_back(ev::UseCursor{ i32() });
        } else if (kind_byte == 15) {
            d2d::rules::Quake quake{ .power = i32() };
            quake.rise = u32(); quake.hold = u32(); quake.fall = u32();
            view.events.push_back(ev::Quake{ quake });
        } else if (kind_byte == 11) {
            const auto kind = byte();
            if (kind > ev::Message::trade) return false;
            auto name = input.str();
            auto text = input.str();
            view.events.push_back(ev::Message{ ev::Message::Kind(kind), std::move(name), std::move(text), byte() });
        } else if (kind_byte == 16) {
            ev::QuestLogs logs;
            for (auto& state : logs.states) state = std::uint8_t(byte());
            view.events.push_back(logs);
        } else {
            const auto kind = ev::OpenUI::Kind(byte());
            ev::OpenUI open_ui{ kind, i32() };
            for (int count = u16(); count > 0 && input.ok; --count) { const int str = i32(); open_ui.quest.push_back({ str, byte() != 0 }); }
            view.events.push_back(std::move(open_ui));
        }
    }
    view.sounds.clear();
    for (int k = u16(); k > 0 && input.ok; --k) {
        const auto when_ms = u32();
        const int snd = i32();
        const float x = f32(), y = f32();
        const int owner = i32();
        const auto unit = input.get<std::uint64_t>();
        const auto hush = std::uint8_t(byte());
        view.sounds.push_back({ when_ms, snd, x, y, owner, unit, hush });
    }
    if (!input.ok || input.offset != bytes.size() || !view.level) return false;
    if (missiles) { view.missiles = std::move(*missiles); view.clock_ms = missiles_clock_ms; }
    return true;
}

// read_view, dropping the last level's missiles when a View fails past a level change.
bool apply_view(const GameData& game_data, std::span<const std::uint8_t> bytes, View& view,
                d2d::rules::HostClock* host_clock, std::uint32_t our_ms) {
    const auto* const shown_level = view.level;
    if (read_view(game_data, bytes, view, host_clock, our_ms)) return true;
    if (view.level != shown_level) view.missiles.clear();   // they were the last level's
    return false;
}

}  // namespace d2d::game
