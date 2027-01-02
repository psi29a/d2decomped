// SPDX-License-Identifier: GPL-3.0-or-later
// Loading the Scene: composites, saves, and load_scene.
#pragma once

#include "common.hpp"
#include "scene.hpp"

#include <cof.hpp>
#include <compcode.hpp>
#include <d2s.hpp>
#include <fs.hpp>
#include <mpq.hpp>
#include <rules.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <memory>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::client {

// Load one composite: COF <CC><mode><wclass>, then per COF layer the DCC
// <CC><LY><component><mode><layer wclass>. The weapon class comes from
// the unit's own `unit_class` (rules::draw_weapon_class) when given, else the
// hand/shield bytes' (compcode::weapon_class, falling back to hth when
// D2 would reject the combination). Empty body layers wear "lit" (a bare
// head under a circlet, say); empty RH/LH/SH draw nothing.
// Each layer's tint (gfx[16 + layer]) maps its pixels through the item
// colormap first (compcode.md "Tints"). A dead hardcore character's ghost
// is monsters\RH (frontend.hpp).
Scene::PlayerAnim load_composite(const d2d::mpq::Stack& mpqs,
                                 const std::vector<d2d::compcode::Entry>& comp,
                                 const std::array<std::vector<std::uint8_t>, 9>& colormaps,
                                 int cls, int mode, const Scene::Appearance& gfx,
                                 std::string_view unit_class = {});

// Load an NPC/object composite: COF <root>\<code>\COF\<code><mode><class>
// (cof_weapon_class: BaseW, hth for a monster's DT / DD),
// then per COF layer <root>\<code>\<LY>\<code><LY><comp><mode><wclass>
// with the recipe's component for that layer ("lit" when blank).
// A layer is opened when first drawn: `store`'s when it has it, else from `mpqs`, which outlives this.
Scene::PlayerAnim load_npc_composite(const d2d::mpq::Stack& mpqs, const Npc& npc,
                                     const std::string& mode, std::shared_ptr<SpriteStore> store = nullptr);
struct LayerFile { std::size_t layer; std::string path; };
std::vector<LayerFile> npc_layer_files(const Npc& npc, std::string_view mode, const d2d::cof::Cof& cof);

// Headers (and items) of every valid .d2s in `dir`, most recently played first. Bad files are
// logged and skipped — saves are user-supplied.
void load_saves(Scene& scene, const fs::path& dir);
// Save `index` (Scene::saves' order) as the in-game character: its header,
// items, stats, corpse, its merc's items, the char panel's numbers.
[[nodiscard]] Character character_of_save(const Scene& scene, std::size_t index);
// A whole .d2s's bytes as the in-game character, as character_of_save reads a save
// (a LAN joiner's, docs/design/lan-host.md). Empty when the bytes don't parse.
[[nodiscard]] std::optional<Character> character_of_bytes(const Scene& scene, std::span<const std::byte> bytes);
// A new character as char-create's OK makes one (CharStats.txt's start; not
// saved yet): its header, stats, items, the char panel's numbers.
[[nodiscard]] Character made_character(const Scene& scene, int save_cls, const std::string& name, bool hardcore, bool expansion, d2d::rules::Rng& rng);
// The act's palette into Scene::act_pal / act_lit (0-based act).
void load_act_palettes(Scene& scene, const d2d::mpq::Stack& mpqs, int act);

// The MPQs and strings (open_game_data) and the menus' sprites, fonts and
// palettes: enough for the title. nullopt: no game data.
std::optional<Scene> load_scene(const fs::path& data_dir, const fs::path& patch_installer, bool direct = false, bool txt = false);
// The rest, off the main thread while the title shows: every table, the
// saves, Act 1 on the first save's map (save_seed) else map_seed, the game's
// sprites and palettes. Nothing may read those until it returns. Returns the
// error that stopped it (logged), empty when all loaded: the game can't run on a part.
std::string finish_scene(Scene& scene, const fs::path& save_dir, std::uint32_t map_seed,
                  std::uint32_t (*save_seed)(const d2d::d2s::Header&));

}  // namespace d2d::client
