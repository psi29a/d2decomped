// SPDX-License-Identifier: GPL-3.0-or-later
// What the other players and the monsters of a joined game cast. A game.exe host sends a skill's start (S->C 0x4c / 0x4d) and no missile: each
// client runs the skill's client functions itself (FUN_004c6140, FUN_004c6680).
#pragma once

#include <ai/units.hpp>
#include <cues.hpp>
#include <d2s_items.hpp>
#include <level.hpp>

#include <cstdint>
#include <memory>
#include <span>
#include <string_view>
#include <utility>
#include <vector>

namespace d2d::game {
struct GameData;
struct Spawning;
struct World;
}

namespace d2d::client {

// The casts run through the game's own rules on stand-ins, in a World of their own: nothing here reaches the player's.
class HostShows {
public:
    struct Cast {
        int skill = 0, level = 1;
        int target = -1;             // a monster's unit id
        float to_x = 0, to_y = 0;    // cells
        std::uint32_t at_ms = 0;
    };
    struct Player {
        std::uint32_t id = 0;
        int cls = 0, level = 1;
        std::vector<d2d::d2s::Item> worn;
        float x = 0, y = 0;
    };

    struct Spot { int id = -1; float x = 0, y = 0; };   // a player
    struct MonsterCast {
        int skill = -1;              // -1: the missile of its mode
        std::string_view mode;
        bool sequence = false;       // `at_ms` is its start, else its action frame
        int target = -1;             // a player's unit id
        float to_x = 0, to_y = 0;
        std::uint32_t at_ms = 0;
    };

    explicit HostShows(const d2d::game::GameData& game_data);
    ~HostShows();
    HostShows(const HostShows&) = delete;
    HostShows& operator=(const HostShows&) = delete;

    // Begun at the next step, once the monster it names is there.
    void cast(Player caster, const Cast& started) { waiting_.emplace_back(std::move(caster), started); }
    void cast(const d2d::game::Monster& caster, const MonsterCast& started);
    // It walked, died or left: a cast still going stops, what it sent flies on.
    void interrupt(std::uint32_t player);
    // On to `now_ms` in client frames, among the host's monsters as they stand; `rooms`: those that are up.
    void step(const d2d::game::Level& level, const d2d::game::Spawning& rooms, std::span<const d2d::game::Monster> monsters, std::span<const Spot> players,
              std::uint32_t now_ms);
    [[nodiscard]] const std::vector<d2d::game::Missile>& missiles() const;
    [[nodiscard]] std::vector<d2d::game::Cues::Cue> take_cues();

private:
    struct StandIn;
    StandIn* find(std::uint32_t player);
    StandIn& stand_in(const Player& player);
    void begin(const Player& player, const Cast& started);
    void act(StandIn& caster, std::uint32_t now_ms);
    void sync(std::span<const d2d::game::Monster> monsters);
    void retire_casters();
    void drop_cut_casts(std::span<const d2d::game::Monster> monsters);
    void act_monsters(std::span<const Spot> players, std::uint32_t now_ms);
    void fly(const d2d::game::Spawning& rooms, std::span<const Spot> players, std::uint32_t now_ms);
    void enter(const d2d::game::Level& level);
    [[nodiscard]] bool idle() const;

    const d2d::game::GameData& game_data_;
    std::unique_ptr<d2d::game::World> world_;
    std::vector<std::unique_ptr<StandIn>> casters_;
    std::vector<d2d::game::Monster> starting_;    // monsters' casts not yet begun
    std::vector<d2d::game::Monster> acting_;      // the casting monsters' stand-ins, till their cast is over
    std::vector<std::pair<Player, Cast>> waiting_;
    std::uint32_t stepped_ = 0;
};

}  // namespace d2d::client
