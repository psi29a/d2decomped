// SPDX-License-Identifier: GPL-3.0-or-later
// The in-game client (session.hpp): ClientSession, the view to units, the frame's
// light, the HUD overlays.
// This part: publishing the world, entering, saving, the game menu and the quest log. The rest
// of ClientSession (session.hpp) is in this directory, by subsystem.
#include "input/touch/pages.hpp"
#include "session.hpp"

#include "common.hpp"
#include "input/always_run.hpp"
#include "input/pad_items.hpp"
#include "internal.hpp"
#include "panels/controls.hpp"
#include "panels/mini_panel.hpp"
#include "panels/panels.hpp"
#include "panels/party.hpp"
#include "panels/storage_close.hpp"
#include "platform.hpp"
#include "render/ingame.hpp"
#include "render/object_frames.hpp"
#include "scene.hpp"
#include "skills/list.hpp"
#include "ui.hpp"

#include <cues.hpp>
#include <d2s_items.hpp>
#include <extras.hpp>
#include <hotkey.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <log.hpp>
#include <quest_log_send.hpp>
#include <quests.hpp>
#include <rules.hpp>
#include <shake.hpp>
#include <spawning.hpp>
#include <userdir.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <format>
#include <fstream>
#include <ios>
#include <optional>
#include <span>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace d2d::client {

// ClientSession
/**
 * Publish the focused player world snapshot to the client view. Preserve client-owned hotkey
 * metadata when replacing the display character header.
 */
auto ClientSession::publish() -> void {
        auto& owner = focused();                        // local co-op: the screen's player
        world.act_as(owner);
        auto out = world.view();
        world.act_as(world.lead());
        out.clock_ms = world_ms;
        cues.take_releases(world.cues);                 // before the View's sounds join cues (a death cry after its release)
        out.sounds = std::move(world.cues.due);
        world.cues.due.clear();
        out.events = std::move(owner.events);
        owner.events.clear();
        net.to_client = encode_view(*scene, out, view_enc);
        // D2D_VIEW_STATS=1: each View's size in the log (the replication budget).
        if (std::getenv("D2D_VIEW_STATS")) d2d::log::info("VIEWSTAT total={} monsters={} ground={} items={}", net.to_client.size(), out.monsters.size(), out.ground.size(), out.items.size());
        if (!take_view(net.to_client, &out)) view_enc.reset();   // lost track: the next one is whole
    }

// Applies a replicated View; a change in its quest-log state stands in for the log sends not made at their own sites (FUN_00544190).
auto ClientSession::take_view(std::span<const std::uint8_t> bytes, const View* local) -> bool {
        const std::vector<View::Portal> previous_portals = view.portals;   // apply_view writes over them
        const auto* previous_level = view.level;
        if (!apply_view(*scene, bytes, view)) {
            d2d::log::warn("a View didn't apply ({} bytes)", bytes.size());
            return false;
        }
        // The camp uses preset rooms, absent from Level::rooms. Rebuild
        // their initial client seeds in the order the rooms came up.
        bool ready = true;
        if (view.level == &scene->town && view.level->rooms.empty() && view.level->client_rooms.empty() && !view.portals.empty()) {
            const auto& levels = world.fight.spawning.levels;
            const auto state = levels.find(view.level);
            const std::vector<std::size_t> empty;
            const auto starts = d2d::game::camp_room1_seeds(*scene, state == levels.end() ? empty : state->second.client_order);
            if (!starts) ready = false;   // builder busy: retry on the next snapshot
            else {
                view.level->client_room_starts.assign(starts->begin(), starts->end());
                for (auto start : *starts) view.level->client_rooms.emplace_back(start);
            }
        }
        if (ready) {
            const auto previous = view.level == previous_level ? std::span<const View::Portal>(previous_portals) : std::span<const View::Portal>{};
            // The trace covers one process, including any level changes.
            static const char* const replay = std::getenv("D2D_PORTAL_REPLAY");
            static const char* const record = std::getenv("D2D_PORTAL_RECORD");
            static const char* const history = std::getenv("D2D_PORTAL_HISTORY");
            if (history && (record || replay)) throw std::runtime_error("Run portal history capture separately");
            if (record && replay) throw std::runtime_error("Choose either portal recording or replay");
            static std::ifstream input;
            static std::ofstream output;
            if (replay && !input.is_open()) {
                input.open(replay);
                if (!input) throw std::runtime_error("Cannot open D2D_PORTAL_REPLAY");
            }
            if ((record || history) && !output.is_open()) {
                output.open(history ? history : record, std::ios::app);
                if (!output) throw std::runtime_error("Cannot open portal trace output");
            }
            assign_portals(view, previous, scene->town_portal, now_ms, kPortalOpenMs,
                           { scene->map_seed, replay ? &input : nullptr, record ? &output : nullptr, history ? &output : nullptr });
        }
        if (local && !net_game && local->merc && view.merc) view.merc->fhr = local->merc->fhr;   // the wire has none: a local game keeps what World::view() computed
        if (local && !net_game && local->party_pets.size() == view.party_pets.size())             // nor a party merc's
            for (std::size_t i = 0; i < view.party_pets.size(); ++i) view.party_pets[i].fhr = local->party_pets[i].fhr;
        if (lan_client) lan_take_npcs();
        level = view.level;
        if (net_game) net_overlay();
        cues.due.insert(cues.due.end(), view.sounds.begin(), view.sounds.end());
        if (!view.has_character) return true;
        const auto hotkeys = character.header.hotkeys;  // client-owned bindings, not replicated gameplay state
        // A hand the World put back to Attack (a scroll or tome count's 0, FUN_005701b0: S->C 0x23 to
        // the client) while its button showed the skill it had: the button follows.
        if (character.header.left_skill != view.header.left_skill && view.header.left_skill == 0 && skillbar.left == int(character.header.left_skill) && skillbar.left_item < 0) skillbar.left = 0;
        if (character.header.right_skill != view.header.right_skill && view.header.right_skill == 0 && skillbar.right == int(character.header.right_skill) && skillbar.right_item < 0) skillbar.right = 0;
        skillbar.tome_counts = view.tome_counts;
        // A button ahead of its hand (picked, its 0x3c not answered yet) on a scroll or tome skill whose
        // count is now 0 goes to Attack too, rather than being sent again: game.exe's server takes a
        // known skill whatever its count (FUN_0054be70), and its client only offers a counted one
        // (FUN_004aa3a0) and sends 0x3c at the pick, not each frame. A hand the View confirms stays:
        // a rebuild's 0 (FUN_0055fa40 -> FUN_0055f9c0) clears no hand.
        const auto emptied = [&](int skill_id, int item, std::uint32_t confirmed) {
            const auto* skill = scene->skills.get(skill_id);
            return item < 0 && std::uint32_t(skill_id) != confirmed && skill && skill->list_row == 4 && !d2d::client::picker_lists(*skill, skillbar.tome_counts);
        };
        if (emptied(skillbar.left, skillbar.left_item, view.header.left_skill)) skillbar.left = 0;
        if (emptied(skillbar.right, skillbar.right_item, view.header.right_skill)) skillbar.right = 0;
        character.header = view.header;
        character.header.hotkeys = hotkeys;
        character.stats = view.stats; character.items = view.items; character.merc_items = view.merc_items;
        // A weapon switch brought the other set's skills: the buttons take them.
        if (int(view.header.weapon_set) != skillbar_set) {
            skillbar.left = int(view.header.left_skill); skillbar.right = int(view.header.right_skill); skillbar.left_item = skillbar.right_item = -1;
            skillbar_set = int(view.header.weapon_set);
        }
        character.expansion = view.header.expansion();
        if (lan_places) skillbar.take_items(d2d::game::places_to_ids(*std::exchange(lan_places, std::nullopt), character.items));
        character.panel = view.panel;
        // A quest's log state sent (S->C 0x5d, FUN_004a2cb0): the Quest Log
        // button, or the open log picks it.
        // a2q2's sends are its pickup's only (FUN_00599a30 -> FUN_00544190 record 9, the two calls at
        // 0x599acb and in FUN_00599570): World::item_event makes them an event, so
        // rules::quest_log_sent_by_event excludes its View change too (since 9817e18b).
        // a3q2's pickups are events now (FUN_005b8210 -> FUN_005b81c0, to the
        // one player), and its talk-close log 1 (0x5b804b) too; Nihlathak's think's log 3 (0x58bc6d,
        // FUN_0058bc40: BetrayalQuest::nihlathak_think) is an event. Each event carries the 0x5d's state
        // byte (ev::QuestNews::state, the client's quest_log.shown); a2q2's is the View's working-out of
        // record 9's log at the pickup. The other sends are events (rules::quest_log_sent_by_event; act 1's
        // six since FUN_0058fbe0 .. FUN_00595b20, act 2's five since FUN_005988b0 .. FUN_0059c650, act 3's
        // five since FUN_005b7340 .. FUN_005bc210, act 4's three since FUN_005b3940 .. FUN_005b59c0, act 5's
        // six since FUN_00586c80 .. FUN_0058d770). Both local paths make FUN_00544190's act test (the player's
        // level's act against the record's); a joined game's 0x5d comes already tested.
        for (std::size_t quest = 1; !net_game && quest < view.quest_log.size(); ++quest) {   // a joined game's come as 0x5d (net_quests)
            if (!quest_log.sent_known) { quest_log.shown[quest] = view.quest_log[quest]; continue; }   // the first View: every state
            if (view.quest_log[quest] && view.quest_log[quest] != quest_log.sent[quest] && !d2d::rules::quest_log_sent_by_event(int(quest))
                && d2d::rules::quest_log_send_in_act(int(quest), view_act())) {
                quest_log.shown[quest] = view.quest_log[quest];
                quest_log_notify(quest_log, int(quest));
            }
        }
        quest_log.sent = view.quest_log;
        quest_log.sent_known = true;
        held = view.held;
        if (view.store) {
            const auto keep = std::move(store);
            store = *view.store;
            if (keep.npc == store.npc) { store.tab = keep.tab; store.mode = keep.mode; store.pressed = keep.pressed; }
            else store.first_tab();                 // the tab isn't sent: the World's pick again
        } else {
            store = {};
        }
        hire_offers = view.hire_offers;
        if (const auto found = scene->mercs.find(character.header.merc_type); view.merc && found != scene->mercs.end())
            merc_label = merc_name(*scene, found->second, character.header.merc_name);
        return true;
    }

// Where the automap's files go: beside the save (none with saving off).
std::filesystem::path automap_dir(const World& world) { return world.characters ? world.characters->dir : std::filesystem::path{}; }

/**
 * Initialize the client view and input presentation when entering the current world. Refresh the
 * controller panel shortcuts alongside other screen state.
 */
auto ClientSession::enter() -> void {
        // The camp can survive a new game with the same map seed and difficulty.
        if (scene && scene->town.rooms.empty()) {
            scene->town.client_rooms.clear();
            scene->town.client_room_starts.clear();
        }
        shake = {}; quest_quakes.clear(); shake_rng = d2d::rules::Rng{ 666 };
        automap.cells.clear();                    // a new game: what the files beside the save kept
        for (auto& tree : automap.trees) tree.clear();
        automap_reveal.new_game();                // its rooms' tiles come with clear flags
        other_automaps.clear();
        quest_log = {};                           // done animations play again in a new game
        unclickable_npcs.clear();                 // ... and its units come anew, clickable
        net_alerts.reset();
        alert_clocks.clear();                      // ClientSession is reused when a second game starts on the same level
        spark_trail.clear();                       // ... and the trails were the last game's
        alert_level = nullptr;
        known_waypoints = {};                      // ... and the next character's own waypoints
        subtitles.clear();                        // the last game's voice lines, keyed by its unit ids
        cues.due.clear();                         // ... and its sounds still due, which would bring theirs back
        state_clock = {};                         // ... and what its units wore: the ids start over
        critters.clear();                         // a new game's map: its own critters
        river_objects.clear();
        river_sounds.clear();
        river_presets.clear();
        critters_level = -1;
        critter_rooms.clear();
        door_hover_sent.clear();                  // a new game's units: +0xd4 starts at 0 (FUN_00466de0's 500 ms)
        preload_level = nullptr;                  // its regions roll anew: other monsters, the same area or not
        preload_asked.clear();
        entry_level = 0;                          // its first level shows no "entering" art
        entry_until = 0;
        mini = {};
        light_quality.rate = {};                     // a game's start sets 0x7a04a8 to 25 (lighting.md); the level carries over
        light_quality.counting = false;
        bool run_at_start = false;
        if (!cfg_file.empty()) {                  // FUN_004567f0: open unless the registry's "Mini Panel" reads nonzero
            d2d::userdir::Config cfg;
            d2d::userdir::load_cfg(cfg_file, cfg);
            mini.open = mini_panel::opens(cfg["mini_panel"]);
            life_text = cfg["show_hp_text"] == "1";   // FUN_004967f0: the registry's Show HP / MP Text
            mana_text = cfg["show_mp_text"] == "1";
            run_at_start = always_run::runs(cfg["always_run"]);
            help_used = cfg["help_menu"] == "1";      // FUN_004942d0
        }
        game_menu.open = false;
        controls.open = false;
        world_ms = 0;                             // the World's clock starts from this frame (walk), not the last game's last tick
        tree_close_down = false;
        chat_history = {};                              // 0x44e360
        panel_tohit_class = panel_behit_class = 0x13;   // FUN_00467a00: a new game's
        world.auto_party = auto_party;
        world.enter(character);
        lan_places.reset();
        const auto places = d2d::d2s::take_places(character.header);
        if (lan_client) lan_places = places;
        // FUN_0047e720 (from the game's UI start, FUN_00453d90): the run toggle
        // (0x7a0660) from the registry's "Always Run", 0 when there's none. A
        // joined LAN game's player is the host's: it's told.
        run_held = false;
        hero.running = run_at_start;
        if (lan_client) send(cmd::Run{ run_at_start });
        if (scene) load_keys();
        coop.clear();                             // a new game: its first player alone
        lead_colour = 0;
        focus = 0;
        // The hands are checked against this game's counts (the join's, Hero::tomes), not the last game's.
        if (world.actor) skillbar.tome_counts = world.actor->tomes.entries;
        skillbar.new_game();
        if (!lan_client) skillbar.take_items(hero.charged);
        slide_from.clear();                          // a new View, not the next tick: nothing slides into it
        publish();
        if (scene && level) rain_join();
        if (scene && level) load_automap(automap, automap_dir(world), character.name, automap_seeds(*scene), level->layer, automap_cel_counts(*scene));
    }

// The automap's new cells go out with the save, as on leaving a game
// (FUN_0045a5c0).
auto ClientSession::save() -> std::string {
        if (scene && level) save_automap(automap, automap_dir(world), character.name, automap_seeds(*scene), level->layer);
        if (lan_client) { lan_leave(); return ""; }      // a joined game: the host's Save is ours
        for (auto& lan_player : lan_players) lan_send_save(lan_player);
        for (const auto& other : world.players) {         // the other co-op players' characters too, whatever level they're on
            if (other.get() == &hero || other->own_screen) continue;   // a LAN joiner's is on their machine
            world.act_as(*other);
            if (const auto why = world.save(); !why.empty()) d2d::log::warn("{}: {}", other->character.name, why);
        }
        world.act_as(hero);
        return world.save();
    }

auto ClientSession::operate(int npc_index, std::uint32_t frame_ms, int force ) -> void { world.operate(npc_index, frame_ms, force); }

/**
 * Reset session state for a newly started game, including skill-assignment state that must not
 * survive the previous session.
 */
auto ClientSession::new_game() -> void {
        tree_close_down = false;
        world.new_game();
        skillbar.new_game();
        skillbar.take_items(hero.charged);
    }

// FUN_0047e750 (from the game's UI end, FUN_00453de0) writes the run toggle
// to the registry's "Always Run" beside FUN_0047f130's "Mini Panel".
auto ClientSession::game_ended() -> void {
        pad_last_panel = kPadFirstPanel;              // the next game's Start opens the inventory first
        touch_last_page = touch::Page::Bag;
        if (!cfg_file.empty() && !d2d::userdir::save_cfg(cfg_file, { { "mini_panel", mini_panel::saved(game_menu.restore_mini) },
                                                                     { "always_run", always_run::saved(run_toggled(), run_held) } }))
            d2d::log::warn("d2d.cfg: mini_panel and always_run not saved");
    }

auto ClientSession::open_game_menu() -> void {
        if (help.open) toggle_help();                 // first: it may have brought the mini-panel up
        game_menu.restore_automap = automap.open;
        game_menu.restore_mini = mini.open;
        automap.open = mini.open = belt_open = false;
        inv_open = char_open = stash_open = cube_open = tree_open = quest_log.open = hireling.open = party.open = touch_more = touch_list.open = false;
        game_menu.expansion = character.expansion;
        game_menu.open = true;
        game_menu.show(0);
    }

// The D2D Options switched in the menu go to d2d.cfg together; those that don't stay marked, for the next change or the menu's close.
auto ClientSession::save_extras() -> void {
        std::vector<std::pair<std::string, std::string>> values;
        for (std::size_t extra = 0; extra < d2d::extras::kCount; ++extra)
            if (game_menu.extra_unsaved[extra]) values.emplace_back(d2d::extras::kExtras[extra].name, game_menu.extra_on[extra] ? "1" : "0");
        for (std::size_t choice = 0; choice < d2d::extras::kChoiceCount; ++choice)
            if (game_menu.choice_unsaved[choice]) values.emplace_back(d2d::extras::kChoices[choice].name, game_menu.choice_now[choice]);
        if (values.empty()) return;
        if (cfg_file.empty() || d2d::userdir::save_cfg(cfg_file, values)) {   // no file: --no-save, nothing's kept
            game_menu.extra_unsaved.fill(false);
            game_menu.choice_unsaved.fill(false);
        }
        else d2d::log::warn("d2d.cfg: {} of D2D Options not saved", values.size());
    }

// The menu shut, what it hid open again.
auto ClientSession::close_game_menu() -> void {
        save_extras();
        game_menu.open = false;
        automap.open = game_menu.restore_automap;
        mini.open = game_menu.restore_mini;
    }

auto ClientSession::quest_bits() const -> const d2d::rules::QuestBits& {
        return character.header.quests[std::size_t(std::clamp(character.header.active_difficulty(), 0, 2))];
    }

// The player's act (0-based): the act of the level the View has them on
// (acts 1 and 2 so far; a joined game's too).
auto ClientSession::view_act() const -> int { return view.level ? d2d::rules::level_ids::act_of(view.level->id) : 0; }

auto ClientSession::toggle_quest_log() -> void {
        if (quest_log.open) { quest_log.open = false; return; }
        if (d2d::client::npc_dialog_refuses(d2d::client::kUiQuestLog, npc_menu.npc >= 0 || speech.npc >= 0)) return;
        quest_log_open(quest_log, quest_bits(), quest_state(), view_act());
        quest_log.asked = true;
        send(cmd::UpdateQuests{});
        char_open = stash_open = cube_open = party.open = false;
    }

// The Inventory, Character and Skill Tree keys and the mini-panel's
// buttons: not past the stash, the Cube or a store (storage_close.hpp),
// nor opened past an NPC's menu or speech (its UI 8: npc_dialog_refuses;
// FUN_00453910 checks opens only, so an open one still shuts).
// The inventory stays drawn beside them all; a store passes UI 1, whose
// flag then toggles unseen under it (not modelled: d2d shuts the
// inventory with the store).
auto ClientSession::toggle_inventory() -> void {
        if (d2d::client::panel_key_refused(d2d::client::kUiInventory, stash_open, cube_open, store.npc >= 0) || store.npc >= 0) return;
        if (!inv_open && d2d::client::npc_dialog_refuses(d2d::client::kUiInventory, npc_menu.npc >= 0 || speech.npc >= 0)) return;
        inv_open = !inv_open;
        if (inv_open) tree_open = false;
    }

auto ClientSession::toggle_character() -> void {
        if (d2d::client::panel_key_refused(d2d::client::kUiCharacter, stash_open, cube_open, store.npc >= 0)) return;
        if (!char_open && d2d::client::npc_dialog_refuses(d2d::client::kUiCharacter, npc_menu.npc >= 0 || speech.npc >= 0)) return;
        char_open = !char_open;
        if (char_open) stash_open = cube_open = quest_log.open = hireling.open = party.open = false;
    }

// Party (UI 0x16) and Character (2), Quest Log (0xf), Hireling (0x24)
// shut each other: FUN_00453910's table at 0x711130 has 1 ("shut it") at
// each pair, Party's row at 0x710848.
auto ClientSession::toggle_party() -> void {
        if (!party.open && d2d::client::npc_dialog_refuses(d2d::client::kUiParty, npc_menu.npc >= 0 || speech.npc >= 0)) return;
        party.open = !party.open;
        if (party.open) char_open = stash_open = cube_open = quest_log.open = hireling.open = false;
    }

auto ClientSession::toggle_skill_tree() -> void {
        if (d2d::client::panel_key_refused(d2d::client::kUiSkillTree, stash_open, cube_open, store.npc >= 0)) return;
        if (!tree_open && d2d::client::npc_dialog_refuses(d2d::client::kUiSkillTree, npc_menu.npc >= 0 || speech.npc >= 0)) return;
        tree_open = !tree_open;
        if (tree_open) inv_open = false;
    }

auto ClientSession::quest_log_button_now() const -> QuestLogButton {
        const bool left_open = left_panel_open();
        return quest_log_button(quest_log, left_open, right_side_open(), char_open);
    }

auto ClientSession::level_buttons_now() const -> LevelButtons {
        const bool left_open = left_panel_open();
        auto out = level_buttons(character.stats, left_open, right_side_open(), char_open, tree_open, store.npc >= 0, !coop_hud_hidden() && !touch_hides_classic_hud());
        out.stats_down = stats_down;
        out.skills_down = skills_down;
        return out;
    }

auto ClientSession::hovered_monster() const -> int {
        return hovered_npc <= -10 && hovered_npc > -1000 && std::size_t(-10 - hovered_npc) < view.monsters.size() ? -10 - hovered_npc : -1;
    }

auto ClientSession::hovered_ground() const -> int {
        return hovered_npc <= -1000 && std::size_t(-1000 - hovered_npc) < view.ground.size() ? -1000 - hovered_npc : -1;
    }

}  // namespace d2d::client
