// SPDX-License-Identifier: GPL-3.0-or-later
// The CharacterStore (docs/design/multiplayer.md, rule 7): where the game
// server loads characters from and writes them to, kept apart from the live
// game. Locally, the .d2s files in the save directory (d2s_write.hpp).
// A save is written only when the new bytes parse back as the same
// character; into a temp file renamed over the old one only when the whole
// file reached the disk (save_file.hpp); and the first time
// d2d writes over a save it didn't make, the original is kept as .d2s.bak.
#pragma once

#include "gamedata.hpp"

#include <d2s.hpp>
#include <d2s_items.hpp>
#include <rules.hpp>

#include <cstddef>
#include <filesystem>
#include <optional>
#include <span>
#include <string>
#include <vector>

namespace d2d::game {

struct CharacterStore {
    std::filesystem::path dir;
    const d2d::d2s::ItemTables* tables = nullptr;

    [[nodiscard]] std::filesystem::path path(const std::string& name) const { return dir / (name + ".d2s"); }

    // Writes the character; "" when it's done, else why not (nothing written).
    // `merc`: what the merc wears (write_save's), nullptr to keep the file's.
    std::string save(const d2d::d2s::Header& header, const d2d::d2s::Stats& stats, const std::vector<d2d::d2s::Item>& items,
                     const std::vector<d2d::d2s::Item>* corpse = nullptr, const std::vector<d2d::d2s::Item>* merc = nullptr,
                     const std::optional<d2d::d2s::Item>* golem = nullptr) const;

    // A whole .d2s from elsewhere (a game.exe host's save-back, net-join.md
    // "Save-back"): written when it parses as a save of `name` with a
    // good checksum. FUN_0045c520 checks only the magic and the size; d2d
    // checks more and keeps the .bak, as save() does.
    std::string save_bytes(const std::string& name, std::span<const std::byte> bytes) const;

private:
    // `out` over `file` (whose bytes were `raw`): the first .bak, then
    // save_file.hpp's checked temp file and rename, so a failed write (a
    // full disk) leaves `file` as it was.
    std::string replace(const std::filesystem::path& file, const std::vector<char>& raw, const std::vector<std::byte>& out) const;
};

// A character made in d2d (the char-create screen): CharStats.txt's start
// (stats, life = vit + hpadd, mana = int, stamina; the start skill at 1;
// its items, each count of them: beltable ones in the belt, one with a loc
// on that body slot, the rest and those that can't in the class's inventory
// grid, as game.exe places them), level 1, normal difficulty, no hotkeys. A stack comes
// full (javelins: 60), a quiver with 250 in a hand or 100 elsewhere.
// Each item of the first slot gets +1 to StartSkill (FUN_00534c70: stat
// 0x6b, item_singleskill, param the skill: Fire Bolt on the Sorceress's
// staff, Raise Skeleton on the Necromancer's wand).
struct NewCharacter { d2d::d2s::Header header; d2d::d2s::Stats stats; std::vector<d2d::d2s::Item> items; };
NewCharacter new_character(const GameData& game_data, int cls, const std::string& name, bool hardcore, bool expansion, d2d::rules::Rng& rng);

}  // namespace d2d::game
