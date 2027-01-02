// SPDX-License-Identifier: GPL-3.0-or-later
// ClientSession (session.hpp): keys, hotkeys, speech, the party rows and help. The rest is in this
// directory.
#include "input/touch/flick.hpp"
#include "session.hpp"

#include "common.hpp"
#include "input/gamepad_map.hpp"
#include "input/key_walk.hpp"
#include "input/keyconfig.hpp"
#include "panels/controls.hpp"
#include "panels/panels.hpp"
#include "panels/party.hpp"
#include "platform.hpp"
#include "render/ingame.hpp"
#include "scene.hpp"
#include "session/lan_ignore.hpp"
#include "skills/pad.hpp"
#include "ui.hpp"

#include <cues.hpp>
#include <d2gs/c2s.hpp>
#include <d2gs/wire.hpp>
#include <d2s_items.hpp>
#include <level_ids.hpp>
#include <log.hpp>
#include <party_hover.hpp>
#include <player_relations.hpp>
#include <protocol.hpp>
#include <sound_ids.hpp>
#include <userdir.hpp>
#include <world.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <format>
#include <fstream>
#include <ios>
#include <iterator>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

// The character's key config (FUN_0046aae0): its <name>.key when that's
// whole, else the save folder's default.key, else the install defaults;
// then kept as <name>.key.
/**
 * Load character key bindings with the shared/default fallback, then load independent controller
 * and touch sheets. Reset transient touch and WASD walk state so neither crosses character sessions.
 */
auto ClientSession::load_keys() -> void {
        const auto read = [](const std::filesystem::path& path) {
            std::ifstream file(path, std::ios::binary);
            return std::vector<std::uint8_t>{ std::istreambuf_iterator<char>(file), {} };
        };
        key_table = scene->default_keys;
        if (!key_dir.empty()) {
            if (const auto own = keys::read_character(read(key_dir / (character.name + ".key")))) { key_table = *own; }
            else {
                if (const auto shared = keys::read_default(read(key_dir / "default.key")); shared && keys::valid(*shared)) key_table = *shared;
                save_keys(false);
            }
        }
        update_hotkey_names();
        load_skill_sheet(character.name);
        load_touch_sheet(character.name);
        load_touch_settings();
        touch_fades = {}; touch_refill.clear(); touch_ask = touch::FlickLesson::Ask::None; touch_fighting = false;
        loot_chooser.clear(); touch_effect.cancel(); touch_get_hold.clear(); touch_clicks = {};
        pad.teleport.clear(); touch_teleport.clear(); touch_skill_hold.clear(); touch_stop_chase = false;
        touch_input.clear(); touch_input.alternate = touch_input.alternate_once = false; touch_player = {}; key_player = {};
        touch_item_finger = -1; touch_ground_finger = -1; touch_item = touch_sell_vendor = touch_sell_tab = -1; touch_stock = {}; touch_cancelled_item_finger = -1; touch_item_hint.clear();
        touch_fingers = 0; touch_item_drag = false; touch_pointer = {}; touch_sheet = {}; touch_identify_target = -1;
        touch_learn_skill = -1; touch_more = touch_list.open = touch_exit = false; touch_menu_line = -2; touch_menu_finger = -1; touch_page_ask = PageAsk::None; touch_press = {}; touch_game = {}; touch_mark = {}; touch_told.clear(); touch_assign = skillpad::kUnset;
        touch_bag = {}; touch_plan.clear(); touch_arranging = false;
    }

// <name>.key, and with `shared` the save folder's default.key (Accept,
// FUN_00469780).
auto ClientSession::save_keys(bool shared) const -> void {   // 0x469650
        if (key_dir.empty()) return;
        const auto write = [](const std::filesystem::path& path, const std::vector<std::uint8_t>& bytes) {
            std::ofstream file(path, std::ios::binary);
            file.write(reinterpret_cast<const char*>(bytes.data()), std::streamsize(bytes.size()));
            if (!file) d2d::log::warn("{}: not written", path.string());
        };
        write(key_dir / (character.name + ".key"), keys::write_character(key_table));
        if (shared) write(key_dir / "default.key", keys::write_default(key_table));
    }

auto ClientSession::update_hotkey_names() -> void {
        auto name = [&](int action, bool either) -> std::string {
            const auto key = keys::label_key(key_table, action, either);
            if (!key) return std::string{};
            const auto key_name_id = keys::name_id(*key);
            return key_name_id ? string_id(*scene, key_name_id) : std::string(1, char(*key & 0xff));
        };
        for (int slot = 0; slot < 16; ++slot)
            skillbar.hotkey_names[std::size_t(slot)] = name(slot < 8 ? keys::kSkill1 + slot : keys::kSkill9 + slot - 8, false);
        for (int slot = 0; slot < 4; ++slot) belt_key_names[std::size_t(slot)] = name(keys::kBelt1 + slot, true);   // the belt's (FUN_00499040)
        for (int slot = 1; slot >= 0; --slot) {    // the run button's hover (FUN_00497300): slot 1, then slot 0
            const auto key = keys::key_of(key_table, keys::kToggleRun, slot);
            const auto key_name_id = keys::name_id(key);
            run_key_names[std::size_t(1 - slot)] = key == keys::kNone ? std::string{}
                                                 : key_name_id ? string_id(*scene, key_name_id) : std::string(1, char(key & 0xff));
        }
    }

// Accept (0x4a5020): the keys kept, the pad's settings to d2d.cfg, back to the game.
auto ClientSession::accept_controls() -> void {
        key_table = controls.table;
        save_keys(true);
        if (controls.click_rows && controls.clicks != click_keys) {   // d2d's click keys: d2d.cfg, not the .key
            click_keys = controls.clicks;
            if (!cfg_file.empty() && !d2d::userdir::save_cfg(cfg_file, { { "click_attack", keys::click_text(click_keys[keys::kClickAttack]) },
                                                                        { "click_skill", keys::click_text(click_keys[keys::kClickSkill]) } }))
                d2d::log::warn("d2d.cfg: the click keys not saved");
        }
        update_hotkey_names();
        if (!(controls.pad == pad_config)) {
            set_pad_config(controls.pad);
            if (pad_config.hints == 2) pad_config.hints = pad_config.hints_seen = 0;
            pad_config_changed = true;
            if (!cfg_file.empty() && !d2d::userdir::save_cfg(cfg_file, pad::save_config(pad_config))) d2d::log::warn("d2d.cfg: the pad's settings not saved");
        }
    }

/**
 * Apply a keyboard picker assignment and immediately copy changed hotkeys to the local save owner.
 * In a joined game, send only changed slots using host item IDs for item-granted bindings.
 */
auto ClientSession::skill_hotkey(int slot, int mouse_x, int mouse_y) -> void {
        const auto previous = character.header.hotkeys;
        skillbar.hotkey(slot, mouse_x, mouse_y);
        if (previous == character.header.hotkeys) return;
        // Bindings belong to the client; keep the local save owner in sync now,
        // before a publish or Save and Exit can replace the display header.
        focused().character.header.hotkeys = character.header.hotkeys;
        if (!net_game) return;
        std::vector<d2d::net::d2gs::Bytes> packets;
        for (std::size_t index = 0; index < previous.size(); ++index) {
            const auto current = character.header.hotkeys[index];
            if (previous[index] == current) continue;
            std::uint32_t item_id = 0xffffffff;
            if (skillbar.hotkey_items[index] >= 0) {
                const auto item = std::ranges::find(character.items, skillbar.hotkey_items[index], &d2d::d2s::Item::id);
                if (item == character.items.end() || (item_id = net_game->host_item(*item)) == 0) continue;
            }
            packets.push_back(d2d::net::d2gs::c2s::bind_hotkey(int(index), int(current & 0x7fff),
                (current & 0x8000) != 0, item_id));
        }
        if (!packets.empty()) net_game->send_items(packets);
    }

// Whether a key of `action` is held (0x44ce90). With the wasd_move toggle on,
// W, A, S and D walk and hold no function (key_walk.hpp).
auto ClientSession::function_held(int action) const -> bool {
        const auto bound_held = [&](std::uint16_t key) { return !key_walk::takes(wasd_move, key) && key_held(key); };
        return bound_held(keys::key_of(key_table, action, 0)) || bound_held(keys::key_of(key_table, action, 1));
    }

// Say (0x468f80..0x468ff0): phrase 0x19 + n to the server (C→S 0x3f),
// which sets it on the player; every client then plays the class's
// voice (FUN_004cb9c0: its sound table's +0x20, - 0x32 + phrase * 2: one
// of the phrase's two takes). English shows no text with it (FUN_004a0200
// only does for languages 6, 7 and 9: take_heard_sounds).
auto ClientSession::say(int phrase) -> void {
        if (!net_game) { send(cmd::Phrase{ phrase }); return; }
        audio_say = d2d::rules::sound_ids::phrase(int(character.header.cls), phrase);
        net_game->phrase(std::uint16_t(d2d::rules::sound_ids::kFirstPhrase + phrase));
    }

// Clear Screen (FUN_0044c6b0): every closable panel shuts, and the automap.
auto ClientSession::clear_screen() -> void {
        inv_open = char_open = stash_open = cube_open = tree_open = quest_log.open = belt_open = hireling.open = party.open = false;
        if (help.open) toggle_help();
        automap.open = false;
        skillbar.picking = 0;
    }

// The Help screen (0x4689d0: UI 0x21): it brings the mini-panel up while
// it's open (FUN_004966c0, 0x7bef00) and puts it away after (FUN_00494fc0).
// The Party screen's roster (FUN_0049a640): the other players of the
// joined game, from the roster's own records in the list's order, which NetGame
// regroups as game.exe does (NetGame::roster, PartyRoster::regroup). A player
// whose unit the host removed (0x0a) keeps its row until 0x5c. A d2d LAN game's
// come from the View's roster (World::view), grouped the same way by name.
auto ClientSession::party_rows() const -> std::vector<PartyPanel::Row> {
        std::vector<PartyPanel::Row> rows;
        const auto area_name = [&](int area) -> std::string {
            if (!scene || area <= 0) return {};
            const auto found = scene->level_names.find(area);
            if (found == scene->level_names.end()) return {};
            const auto text = lookup_string(*scene, std::string_view(found->second));
            return text ? u16_to_utf8(*text) : found->second;
        };
        if (lan_game()) {                             // a d2d LAN game: the host's roster (local partners and joiners alike)
            for (const auto& member : view.roster)
                rows.push_back({ member.id, member.name, member.cls, member.level, member.party < 0 ? 0xffff : member.party, member.button, int(member.flags),
                                 area_name(member.area), (member.their_flags & d2d::rules::kRelationHostile) != 0, 0, int(member.their_flags) });
            PartyPanel::regroup(rows, 0, view.party < 0 ? 0xffff : view.party, false);
            return rows;
        }
        if (coop_hud_hidden()) {                      // local co-op: everyone else on the screen, all in its one party
            for (const auto& member : world.players)
                if (member->id != focus_id())
                    rows.push_back({ std::uint32_t(member->id), member->character.name, int(member->character.header.cls), int(member->character.stats.get(d2d::d2s::kLevel)),
                                     1, 1, 0, area_name(level ? level->id : 0), false });
            return rows;
        }
        if (!net_game) return party_preview;
        for (const auto& record : net_game->roster.records) {
            if (record.id == net_game->self_id || record.name.empty()) continue;
            PartyPanel::Row row{ record.id, record.name, record.cls, record.level, record.party, record.relation, record.flags, {}, (record.their_flags & 8) != 0, record.sort_key, record.their_flags };
            row.area = area_name(record.area);
            rows.push_back(std::move(row));
        }
        return rows;
    }

/**
 * Build the local player row for the Party panel. Offline and local-co-op membership is fixed; a
 * joined game supplies the host-reported party ID.
 */
auto ClientSession::party_own() const -> PartyPanel::Own {
        PartyPanel::Own own{ character.name, int(character.stats.get(d2d::d2s::kLevel)), party_preview.empty() ? 0xffff : 1, level && d2d::rules::level_ids::is_town(level->id) };
        own.hardcore = character.hardcore;
        if (lan_game()) { own.party = view.party < 0 ? 0xffff : view.party; return own; }   // a d2d LAN game: the host's word
        if (coop_hud_hidden()) { own.party = 1; own.fixed = true; }   // the screen's player (`character`), in local co-op's one party
        if (!net_game && party_preview.empty()) own.fixed = true;  // offline controller Party page is informational
        if (net_game)
            if (const auto self = net_game->units.find(std::uint64_t(net_game->self_id)); self != net_game->units.end()) own.party = self->second.party;
        return own;
    }

// The panel's click as game.exe's client sends it (party.md "Clicks"): the party button by its
// state, 0 -> 6 invite, 4 -> 7 cancel, 2 -> 8 accept, 3 -> 9 leave (FUN_00479eb0); a box with its
// flag's new bits (FUN_00479d30 / FUN_00478740: 1 loot, 2 hear, 4 squelch, 8 hostile as actions
// 1..4); LEAVE 9 (FUN_00479fc0, d2d names no one: the host takes the sender).
auto ClientSession::lan_party_click(const PartyPanel::Click& click) -> void {
        if (click.kind == PartyPanel::Click::kLeave) { send(cmd::PartyScreen{ 9, -1, 0 }); return; }
        const auto row = std::ranges::find(view.roster, click.player, &View::RosterRow::id);
        if (row == view.roster.end()) return;
        if (click.kind == PartyPanel::Click::kButton) {
            const int action = row->button == 0 ? 6 : row->button == 4 ? 7 : row->button == 2 ? 8 : row->button == 3 ? 9 : 0;
            if (action) send(cmd::PartyScreen{ action, int(row->id), 0 });
        } else if (click.kind == PartyPanel::Click::kFlag) {
            const auto box = d2d::rules::party_box_click(click.flag, int(row->flags), row->level);
            if (box.type != 0) send(cmd::PartyScreen{ box.type, int(row->id), box.enable ? std::uint32_t(click.flag) : 0U });
            if (!d2d::client::lan_squelch_click(lan_ignored, box, click.flag, row->name)) d2d::log::warn("lan: the ignore list wasn't saved");
        }
    }

auto ClientSession::hostile_to_us() const -> bool {
        if (!net_game) return view.hostile_to_us;
        return std::ranges::any_of(net_game->roster.records, [](const auto& record) { return (record.their_flags & d2d::rules::kRelationHostile) != 0; });
    }

auto ClientSession::mini_left() const -> bool { return left_panel_open() || scroll.open || message_log || skillbar.picking == 1 || skillbar.picking == 2; }

auto ClientSession::help_button_shown() const -> bool {
        const bool covered = tree_open || skillbar.picking != 0 || inv_open || store.npc >= 0 || stash_open || (net_game && net_game->trade.state != 0);   // FUN_00495180
        return !help_used && !covered && !coop_hud_hidden() && !touch_enabled && !pad_playing;
    }

auto ClientSession::toggle_help() -> void {
        if (!std::exchange(help_used, true) && !cfg_file.empty() && !d2d::userdir::save_cfg(cfg_file, { { "help_menu", "1" } }))
            d2d::log::warn("d2d.cfg: the Help button not saved");
        help.open = !help.open;
        if (help.open && !mini.open) { mini.open = true; help_opened_mini = true; }
        if (!help.open && help_opened_mini) { mini.open = false; help_opened_mini = false; }
    }

auto ClientSession::pad_field_or_free() const -> bool {
        return have_world && !game_menu.open && !controls.open && npc_menu.npc < 0 && store.npc < 0 && !inv_open && !stash_open && !cube_open;
    }

}  // namespace d2d::client
