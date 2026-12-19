// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// A dying monster lets go of its own sounds (FUN_004cb2c0, from FUN_004cc410 on DT and
// FUN_004cc5b0 on DD): the ones of its MonSounds row's Attack1/2, HitSound, Skill1..4,
// Neutral, Init, Taunt and Flee groups, still due or playing; not its weapons, its
// DeathSound or another unit's. A playing one stops only when no other unit holds it
// (FUN_004ba790 flag 1: rules::release_unit). Through the REAL Fight::monster_sounds.

#include <ai.hpp>
#include <character.hpp>
#include <character_store.hpp>
#include <cues.hpp>
#include <fight.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <rules.hpp>
#include <sound_start.hpp>
#include <world.hpp>

#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <memory>
#include <vector>

using namespace d2d::game;

namespace {

void check_release_unit() {
    using d2d::rules::release_unit;
    std::uint64_t unit = 5;
    std::vector<std::uint64_t> merged;
    assert(!release_unit(unit, merged, 6) && unit == 5);            // not on it: nothing
    assert(!release_unit(unit, merged, 0) && unit == 5);
    assert(release_unit(unit, merged, 5) && unit == 0);             // the only unit: it stops
    unit = 5;
    merged = { 7, 8 };
    assert(!release_unit(unit, merged, 5));                         // a merge's unit still holds it
    assert(unit == 7 && (merged == std::vector<std::uint64_t>{ 8 }));
    assert(!release_unit(unit, merged, 8) && unit == 7 && merged.empty());
    assert(release_unit(unit, merged, 7) && unit == 0);
}

bool due_on(const Cues& cues, std::uint64_t unit, int sound) {
    return std::ranges::any_of(cues.due, [&](const Cues::Cue& cue) { return cue.unit == unit && cue.sound == sound; });
}

}  // namespace

int main() try {
    check_release_unit();
    std::printf("OK: release_unit takes one unit off a sound, true once none holds it\n");
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const std::filesystem::path data_dir = mpq_dir ? std::filesystem::path(mpq_dir) : std::filesystem::path(home ? home : "") / "Workspace/private/diablo2";
    if (!std::filesystem::exists(data_dir / "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    auto data = load_game_data(data_dir, patch ? std::filesystem::path(patch) : std::filesystem::path{}, 0x1234);
    assert(data);

    // A monster whose MonSounds row has an attack, a weapon, a hit and a death sound, each its own group.
    int type = -1;
    const GameData::MonSound* sounds = nullptr;
    for (std::size_t index = 0; index < data->monsters.types.size() && type < 0; ++index) {
        const auto found = data->mon_sounds.find(data->monsters.types[index].sound);
        if (found == data->mon_sounds.end()) continue;
        const auto& row = found->second;
        if (row.attack[0] > 0 && row.weapon[0] > 0 && row.hit > 0 && row.death > 0 && row.attack[0] != row.weapon[0] && row.death != row.attack[0]) {
            type = int(index);
            sounds = &row;
        }
    }
    assert(type >= 0 && sounds);

    d2d::rules::Rng rng{ 7 };
    Character character;
    auto made = new_character(*data, 0, "Headless", false, true, rng);
    character.name = "Headless";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    auto world = std::make_unique<World>(&*data, -1, -1);
    world->enter(character);
    Level open = *data->level(d2d::rules::level_ids::kBloodMoor);
    world->level = &open;
    world->fight.enter(&open);
    const std::uint32_t now = 1000 * kTickMs;

    auto monster = make_monster(*data, type, 10.f, 10.f, rng, 0);
    monster.id = 7;
    monster.sounded = true;
    monster.last_mode = monster.mode;
    const auto key = unit_key(kSoundOnMonster, monster.id), other = unit_key(kSoundOnMonster, 8);
    auto& cues = world->cues;
    cues.due.clear();
    cues.cue_on(key, sounds->attack[0], now + 10 * kTickMs, 10.f, 10.f);      // its cry, still due
    cues.cue_on(key, sounds->weapon[0], now + 10 * kTickMs, 10.f, 10.f);      // its weapon's, still due
    cues.cue_on(other, sounds->attack[0], now + 10 * kTickMs, 10.f, 10.f);    // another unit's cry
    monster.mode = "DT";
    world->fight.monster_sounds(monster, now);
    assert(cues.releases.size() == 1 && cues.releases[0].unit == key);
    const auto& groups = cues.releases[0].groups;
    assert(std::ranges::contains(groups, sounds->attack[0]) && std::ranges::contains(groups, sounds->hit));
    assert(!std::ranges::contains(groups, sounds->weapon[0]) && !std::ranges::contains(groups, sounds->death));
    assert(!due_on(cues, key, sounds->attack[0]));                            // dropped
    assert(cues.due[0].sound == 0 && cues.due[1].sound == sounds->weapon[0]);  // in place: a LAN host's cursor keeps its places
    assert(due_on(cues, key, sounds->weapon[0]) && due_on(cues, other, sounds->attack[0]));
    assert(due_on(cues, key, sounds->death));                                 // the death cry comes after the release
    std::printf("OK: DT lets go of its own MonSounds groups, its weapon and death cries stay\n");

    // The client's cues: what is still due there on it drops too, the release goes on to Audio.
    Cues client{ &*data };
    client.cue_on(key, sounds->hit, now + 5 * kTickMs, 10.f, 10.f);
    client.cue_on(key, sounds->death, now + 5 * kTickMs, 10.f, 10.f);
    client.take_releases(cues);
    assert(cues.releases.empty() && client.releases.size() == 1 && client.releases[0].unit == key);
    assert(!due_on(client, key, sounds->hit) && due_on(client, key, sounds->death));
    assert(std::ranges::none_of(cues.due, [](const Cues::Cue& cue) { return cue.sound <= 0; }));   // the World's blanks go
    assert(std::ranges::none_of(client.due, [](const Cues::Cue& cue) { return cue.sound <= 0; }));
    std::printf("OK: the client drops its own due ones and keeps the release for Audio\n");

    monster.mode = "DD";                                                      // dead: again (mode 0xc)
    world->fight.monster_sounds(monster, now + 20 * kTickMs);
    assert(cues.releases.size() == 1 && cues.releases[0].unit == key);
    cues.releases.clear();
    monster.mode = "GH";                                                      // struck: no release
    world->fight.monster_sounds(monster, now + 40 * kTickMs);
    assert(cues.releases.empty());
    std::printf("OK: DD lets go again, GH doesn't\n");
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_dying_stop: %s\n", error.what());
    return 1;
}
