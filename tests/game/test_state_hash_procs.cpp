// SPDX-License-Identifier: GPL-3.0-or-later
// test-links: game
// d2d.statehash/1 across processes: one scenario (a Barbarian who fights the nearest
// monster, three level changes by World::arrive) run in FIVE separate processes started together on the same seed gives the same
// wide state hash (state_hash.hpp) and the same event lines at every tick, and a run on another seed does not. Separate
// processes have separate address spaces and heaps, so an order that follows a pointer, a thread that finishes at its
// own speed or a read of the wall clock or of an unseeded generator shows as a difference one process running twice
// cannot show. Needs the game data (skips without).
//
// The test runs itself: with no argument it starts the child runs through popen, `<this> --stream <seed>`, and
// compares what they print.

#include "ai/units.hpp"
#include <character.hpp>
#include <character_store.hpp>
#include <gamedata.hpp>
#include <gamedata_load.hpp>
#include <install.hpp>
#include <level.hpp>
#include <level_ids.hpp>
#include <protocol.hpp>
#include <rules.hpp>
#include <state_hash.hpp>
#include <world.hpp>
#include <world/order.hpp>

#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <exception>
#include <filesystem>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#ifdef _WIN32
#define D2D_POPEN _popen
#define D2D_PCLOSE _pclose
#else
#define D2D_POPEN popen
#define D2D_PCLOSE pclose
#endif

#ifndef _WIN32
#include <sys/wait.h>
#endif

namespace fs = std::filesystem;
using namespace d2d::game;

namespace {

constexpr int kTicks = 1000;   // 40 s of game time
constexpr int kProcesses = 5;
constexpr std::uint32_t kSeed = 4660;
constexpr std::uint32_t kOtherSeed = 4661;

// A level change at each of these ticks: the World leaves the level it is on
// and builds the next, with its neighbours built on threads during the ticks.
constexpr int kHopTicks[] = { 250, 500, 750 };
constexpr int kHopLevels[] = { d2d::rules::level_ids::kColdPlains, d2d::rules::level_ids::kStonyField, d2d::rules::level_ids::kBloodMoor };

// The player walks at the nearest live monster and hits it when close:
// a choice made from the World's state alone, so two runs issue the same
// commands as long as the World stays the same.
std::vector<Order> orders_for(const World& world, int tick) {
    std::vector<Order> orders;
    if (tick % 5 != 0) return orders;
    const auto& lead = world.lead();
    const float x = lead.player.x, y = lead.player.y;
    const Monster* nearest = nullptr;
    float best = 1e9f;
    for (const auto& monster : world.fight.monsters) {
        if (monster.hit_points <= 0) continue;
        const float dx = monster.unit.x - x, dy = monster.unit.y - y;
        if (const float distance = dx * dx + dy * dy; distance < best) { best = distance; nearest = &monster; }
    }
    if (!nearest) return orders;
    const float to_x = nearest->unit.x, to_y = nearest->unit.y;
    if (best > 9.f) orders.push_back({ lead.id, cmd::Move{ .x = to_x, .y = to_y, .fresh = true } });
    else orders.push_back({ lead.id, cmd::UseSkill{ .skill = 0, .x = to_x, .y = to_y, .unit = nearest->id, .left = true } });
    return orders;
}


// One run: the lines "@ <tick> <16 hex digits>", one a tick, and an "@ hop" line a level change.
// Only "@ " lines are the run's: the engine's own log lines (with their times) share stdout.
// The seed goes to the game data (what the levels and monsters are made from), which reaches the
// hash from tick 0, and to the character; the control run proves a changed seed changes the stream.
int stream(std::uint32_t seed) {
    const char* mpq_dir = std::getenv("D2_MPQ_DIR");
    const char* home = std::getenv("HOME");
    const fs::path data_dir = mpq_dir ? fs::path(mpq_dir) : fs::path(home ? home : "") / "Workspace/private/diablo2";
    if (!d2d::install::find_file(data_dir, "d2data.mpq")) { std::printf("SKIP: no d2data.mpq in %s\n", data_dir.string().c_str()); return D2D_TEST_SKIPPED; }
    const char* patch = std::getenv("D2_PATCH_INSTALLER");
    d2d::game::wait_for_level_builds = true;   // levels are installed in id order, never "when a thread is done"
    auto data = load_game_data(data_dir, patch ? fs::path(patch) : fs::path{}, seed);
    assert(data);
    const auto* moor = data->level(d2d::rules::level_ids::kBloodMoor);
    assert(moor);

    d2d::rules::Rng rng(seed);
    constexpr int kBarbarian = 4;
    auto made = new_character(*data, kBarbarian, "Twice", false, true, rng);
    Character character;
    character.character_class = kBarbarian;
    character.name = "Twice";
    character.header = made.header;
    character.stats = made.stats;
    character.items = made.items;
    character.panel = panel_stats(*data, character.header, character.items, character.stats);

    World world(&*data, -1, -1);
    world.enter(character);
    world.arrive(moor, float(moor->ds1.width()) / 2, float(moor->ds1.height()) / 2, "a test");
    const std::uint32_t start_ms = 60 * kTickMs;
    std::uint32_t now_ms = start_ms;
    std::size_t most_monsters = 0, event_lines = 0;
    for (int tick = 0; tick < kTicks; ++tick, now_ms += kTickMs) {
        for (int hop = 0; hop < 3; ++hop) {
            if (tick != kHopTicks[hop]) continue;
            const Level* dest = data->level(kHopLevels[hop]);
            if (!dest) throw std::runtime_error("a level of the scenario is missing from the game data");
            world.arrive(dest, float(dest->ds1.width()) / 2, float(dest->ds1.height()) / 2, "a hop");
            if (world.level != dest) throw std::runtime_error("the level change did not land");
            std::printf("@ hop %d to level %d\n", tick, kHopLevels[hop]);
        }
        for (auto& monster : world.fight.monsters)
            if (monster.hit_points > 1 && monster.align == 0) monster.set_life_fine(256);
        const auto orders = orders_for(world, tick);
        most_monsters = std::max(most_monsters, world.fight.monsters.size());
        world.tick(orders, now_ms + kTickMs, now_ms);
        // The event lines of the tick: their number and a digest of their text, with the hash.
        std::uint64_t events_digest = 0xcbf29ce484222325ull;
        const auto lines = take_event_lines(world, tick);
        for (const auto& line : lines) for (const char letter : line + '\n') events_digest = (events_digest ^ std::uint8_t(letter)) * 0x100000001b3ull;
        event_lines += lines.size();
        const StateHash hash = hash_state(world, *data, start_ms, tick + 1);
        std::printf("@ %d %016llx %zu %016llx", tick, static_cast<unsigned long long>(hash.fnv), lines.size(), static_cast<unsigned long long>(events_digest));
        for (const auto& section : hash.sections) std::printf(" %s=%016llx", section.name.c_str(), static_cast<unsigned long long>(section.fnv));   // where two runs differ
        std::printf("\n");
    }
    std::printf("@ most monsters at once %zu\n", most_monsters);
    std::printf("@ event lines %zu\n", event_lines);
    return 0;
}

// The exit code of a pclose status (POSIX gives a wait status).
int exit_code(int status) {
#ifdef _WIN32
    return status;
#else
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
#endif
}

struct Child {
    std::FILE* pipe = nullptr;
    std::string text;
    int status = -1;
};

// Starts every child before reading any, so they start together (a child whose pipe buffer fills waits for the parent to read it, so they do not run fully concurrently).
std::vector<Child> run_children(const std::string& self, const std::vector<std::uint32_t>& seeds) {
    std::vector<Child> children(seeds.size());
    for (std::size_t pos = 0; pos < seeds.size(); ++pos) {
#ifdef _WIN32
        // cmd.exe: the path in double quotes (a path cannot hold one), the whole command in another pair.
        const std::string command = "\"\"" + self + "\" --stream " + std::to_string(seeds[pos]) + "\"";
#else
        // sh: the path in single quotes, so $, a backtick and " stay literal; a ' in it is closed, escaped, reopened.
        std::string quoted = "'";
        for (const char letter : self) quoted += letter == '\'' ? std::string("'\\''") : std::string(1, letter);
        quoted += "'";
        const std::string command = quoted + " --stream " + std::to_string(seeds[pos]);
#endif
        children[pos].pipe = D2D_POPEN(command.c_str(), "r");
        if (!children[pos].pipe) throw std::runtime_error("cannot start " + command);
    }
    for (auto& child : children) {
        std::array<char, 65536> buffer;
        while (const std::size_t got = std::fread(buffer.data(), 1, buffer.size(), child.pipe)) child.text.append(buffer.data(), got);
        child.status = D2D_PCLOSE(child.pipe);
        std::string kept;
        for (std::size_t pos = 0; pos < child.text.size();) {
            const std::size_t end = child.text.find('\n', pos);
            const std::string line = child.text.substr(pos, end == std::string::npos ? std::string::npos : end - pos);
            pos = end == std::string::npos ? child.text.size() : end + 1;
            if (line.rfind("@ ", 0) == 0) kept += line.substr(2) + '\n';
            else if (line.rfind("SKIP:", 0) == 0) kept += line + '\n';
        }
        child.text = std::move(kept);
    }
    return children;
}

}  // namespace

int main(int argc, char** argv) try {
    if (argc == 3 && std::strcmp(argv[1], "--stream") == 0) return stream(std::uint32_t(std::strtoul(argv[2], nullptr, 0)));
    if (argc != 1) { std::fprintf(stderr, "usage: test_state_hash_procs [--stream <seed>]\n"); return 2; }

    std::vector<std::uint32_t> seeds(kProcesses, kSeed);
    seeds.push_back(kOtherSeed);   // the control: another seed must give another stream
    const auto children = run_children(argv[0], seeds);

    // The data is missing when every child says so; a skip from one only is a failure of the others.
    int skipped = 0;
    for (std::size_t pos = 0; pos < children.size(); ++pos) {
        if (children[pos].text.rfind("SKIP:", 0) == 0 && exit_code(children[pos].status) == D2D_TEST_SKIPPED) { ++skipped; continue; }
        if (children[pos].status != 0) { std::fprintf(stderr, "process %zu failed (status %d)\n", pos, exit_code(children[pos].status)); return 1; }
        if (children[pos].text.empty()) { std::fprintf(stderr, "process %zu printed nothing\n", pos); return 1; }
    }
    if (skipped == int(children.size())) { std::fputs(children[0].text.c_str(), stdout); return D2D_TEST_SKIPPED; }
    if (skipped != 0) { std::fprintf(stderr, "%d of %zu processes skipped for want of data\n", skipped, children.size()); return 1; }

    // The runs are not trivial: every tick has its line, the hash moves, the level changes happened, monsters were there.
    const std::string& first = children[0].text;
    std::set<std::string> distinct;
    int lines = 0, hops = 0;
    std::size_t event_lines = 0;
    std::size_t cursor = 0;
    while (cursor < first.size()) {
        const std::size_t end = first.find('\n', cursor);
        const std::string line = first.substr(cursor, end == std::string::npos ? std::string::npos : end - cursor);
        cursor = end == std::string::npos ? first.size() : end + 1;
        if (line.rfind("hop", 0) == 0) { ++hops; continue; }
        if (line.rfind("most", 0) == 0) continue;
        if (line.rfind("event lines ", 0) == 0) { event_lines = std::strtoul(line.c_str() + 12, nullptr, 10); continue; }
        ++lines;
        // The sections after the header: the header word holds the tick, so a tick alone must not count as the state moving.
        const std::size_t header_at = line.find("header=");
        const std::size_t after_header = header_at == std::string::npos ? std::string::npos : line.find(' ', header_at);
        distinct.insert(after_header == std::string::npos ? std::string() : line.substr(after_header + 1));
    }
    std::printf("%d ticks, %zu distinct section states, %zu event lines, %d level changes, %d processes\n", lines, distinct.size(), event_lines, hops, kProcesses);
    assert(lines == kTicks && hops == 3);
    assert(distinct.size() > std::size_t(kTicks) / 2);
    assert(first.find("most monsters at once 0\n") == std::string::npos);
    assert(event_lines > 0);

    // Five processes, one stream. The first difference, if any, is named by its line.
    for (int other = 1; other < kProcesses; ++other) {
        const std::string& theirs = children[other].text;
        if (theirs == first) continue;
        std::size_t line = 0, pos = 0;
        while (pos < first.size() && pos < theirs.size() && first[pos] == theirs[pos]) { if (first[pos] == '\n') ++line; ++pos; }
        std::fprintf(stderr, "process %d differs from process 0 at output line %zu\n", other, line);
        return 1;
    }
    // The control: a seed that did not reach the hash would make five equal streams mean nothing.
    if (children[kProcesses].text == first) { std::fprintf(stderr, "another seed gave the same stream\n"); return 1; }
    std::printf("state hash across %d processes: ok\n", kProcesses);
    return 0;
} catch (const std::exception& error) {
    std::fprintf(stderr, "test_state_hash_procs: %s\n", error.what());
    return 1;
}
