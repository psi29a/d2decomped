// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp DS1 (Diablo Stamp 1) level parser.
//
// DS1 = a grid of tile references + object placements that make up one map
// stamp. Blizzard reused this format across a decade of builds, so the
// header is version-gated with many optional fields; we cover versions
// 3..18 which spans classic → 1.14d.
//
// What we parse:
//   • header: version, grid dimensions, act, substitution type
//   • referenced file list (relative .dt1 / .dcc paths — the tileset this
//     stamp draws from)
//   • layer counts (walls / floors / shadows)
//   • per-cell tile references (packed dwords, one per layer per cell)
//   • object placements (type / id / x / y / flags)
//
//   • substitution groups: rectangles LvlSub stamps copy from (DRLG)
//
// What we skip (add when needed):
//   • orientation dword decoding beyond the type byte (the rest is
//     "zero" padding — kept as `wall_zero` if the caller cares)
//
// Tile record dword layout (all layers except substitution):
//   bits  0..7   prop1
//   bits  8..13  sequence
//   bits 14..19  unknown1
//   bits 20..25  style
//   bits 26..30  unknown2
//   bit    31    hidden
// The (style, sequence) pair (plus the wall type from the orientation
// stream) is what the renderer feeds into a DT1 tile lookup.
//
// Layer stream ORDER, as FUN_00665950 reads it (drlg.md "The DS1 file
// layout"; the version gates differ for old files, noted there):
//   for each wall i:   wall_i dword, then orientation_i dword
//   for each floor i:  floor_i dword
//   if shadows > 0:    shadow dword
//   if subs > 0:       substitution dword
// Each stream is width*height dwords, row-major, top-left origin.
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <span>
#include <string>
#include <vector>

namespace d2d::ds1 {

struct Tile {
    std::uint8_t prop1{};
    std::uint8_t sequence{};
    std::uint8_t unknown1{};
    std::uint8_t style{};
    std::uint8_t unknown2{};
    bool         hidden{};
    // Wall layers only — from the paired orientation dword:
    std::uint8_t wall_type{};   // low byte of orientation dword
    std::uint32_t wall_zero{};  // upper 24 bits (usually zero)
    // Substitution layers only — raw dword.
    std::uint32_t substitution{};
};

struct Layer {
    std::vector<Tile> cells;   // width * height, row-major
};

struct PathPoint {
    std::int32_t x{}, y{};      // subtiles, like Object::x/y
    std::int32_t action{};      // v15+: what the NPC does on arrival
};

// A substitution group (DS1 substitution type 1 / 2): a rectangle of
// tiles; `variants` (v13+) counts the alternatives laid out to its right.
struct Group { std::int32_t x{}, y{}, width{}, height{}, variants{}; };

struct Object {
    std::int32_t type{};
    std::int32_t id{};
    std::int32_t x{};
    std::int32_t y{};
    std::int32_t flags{};
    std::vector<PathPoint> path;   // NPC patrol path (v14+), empty if none
};

class Map {
public:
    Map() = default;
    explicit Map(std::span<const std::byte> bytes) { parse(bytes); }
    // An empty map to build into (the DRLG's generated levels).
    Map(int width, int height, int walls, int floors);

    // A tile dword and back (lossless; walls keep their orientation apart).
    [[nodiscard]] static Tile tile(std::uint32_t packed) { Tile decoded; decode_tile_dword(packed, decoded); return decoded; }
    [[nodiscard]] static std::uint32_t word(const Tile& tile);

    [[nodiscard]] int version()          const noexcept { return version_; }
    [[nodiscard]] int width()            const noexcept { return width_; }
    [[nodiscard]] int height()           const noexcept { return height_; }
    [[nodiscard]] std::int32_t act()     const noexcept { return act_; }
    [[nodiscard]] const std::vector<std::string>& files()   const noexcept { return files_; }
    [[nodiscard]] const std::vector<Layer>& walls()         const noexcept { return walls_; }
    [[nodiscard]] const std::vector<Layer>& floors()        const noexcept { return floors_; }
    [[nodiscard]] const std::vector<Layer>& shadows()       const noexcept { return shadows_; }
    [[nodiscard]] const std::vector<Object>& objects()      const noexcept { return objects_; }
    [[nodiscard]] int sub_type()                              const noexcept { return sub_type_; }
    [[nodiscard]] const std::vector<Group>& groups()        const noexcept { return groups_; }
    std::vector<Layer>& walls()   noexcept { return walls_; }
    std::vector<Layer>& floors()  noexcept { return floors_; }
    std::vector<Layer>& shadows() noexcept { return shadows_; }

private:
    struct Cursor {
        const std::byte* at;
        const std::byte* end;
        std::int32_t rd_i32();
        std::uint32_t rd_u32();
        std::uint8_t rd_u8();
        void skip(std::size_t count);
    };

    static void decode_tile_dword(std::uint32_t packed, Tile& tile);

    void parse(std::span<const std::byte> bytes);

    int                        version_{};
    int                        width_{};
    int                        height_{};
    std::int32_t               act_{};
    std::vector<std::string>   files_;
    std::vector<Layer>         walls_;
    std::vector<Layer>         floors_;
    std::vector<Layer>         shadows_;
    std::vector<Object>        objects_;
    int                        sub_type_{};
    std::vector<Group>         groups_;
};

}  // namespace d2d::ds1
