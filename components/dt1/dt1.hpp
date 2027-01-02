// SPDX-License-Identifier: GPL-3.0-or-later
// D2Decomp DT1 (Diablo Tile) parser.
//
// DT1 = an atlas of tiles that compose a Diablo II level. Each tile is a
// collection of 32×32 pixel blocks positioned within a tile-local bounding
// box. Blocks are stored in one of two encodings (isometric diamond or
// RLE) and decoded into a single palette-indexed pixel buffer per tile.
//
// File layout (little-endian throughout):
//
//   +0x000  i32  majorVersion  (= 7)
//   +0x004  i32  minorVersion  (= 6)
//   +0x008  260 bytes  padding
//   +0x10C  i32  numberOfTiles
//   +0x110  i32  tileHeadersOffset  (usually 0x114 — right after)
//
// Per tile header (96 bytes):
//   i32  direction
//   i16  roofHeight
//   u16  materialFlags
//   i32  height          (can be NEGATIVE — floor tiles extend up from y=0)
//   i32  width
//   4    padding
//   i32  type             (orientation: floor / left-wall / right-wall / …)
//   i32  style
//   i32  sequence
//   i32  rarityFrameIndex
//   4    padding
//   25   subTileFlags     (5×5 grid, walkability + LoS per subtile)
//   7    padding
//   i32  blockHeaderPointer  (file offset)
//   i32  blockHeaderSize
//   i32  numBlocks
//   12   padding
//
// Per block header (20 bytes, at blockHeaderPointer):
//   i16  x, y             (position within tile, in pixels; can be negative)
//   2    padding
//   u8   gridX, gridY
//   i16  format           (0 = RLE, 1 = 3D isometric)
//   i32  length           (encoded pixel data length in bytes)
//   2    padding
//   i32  fileOffset       (RELATIVE to blockHeaderPointer)
//
// Block encoded data:
//   * Isometric (256 bytes exactly):
//     Diamond fill with row widths {4,8,12,16,20,24,28,32,28,24,20,16,12,8,4}
//     and x-offsets  {14,12,10,8,6,4,2,0,2,4,6,8,10,12,14}.
//   * RLE:
//     Pairs (skipX, runLen); skipX advances x by that many transparent
//     pixels, then runLen palette-index bytes follow. When both bytes of the
//     pair are 0, advance to next scanline (x=0, y++).
//
// Block x counts from the cell's left corner in a 160-wide frame, whatever
// the tile's width: draw a tile at the cell's left corner, not centred
// (1677 of the tiles are narrower; every block of every DT1 lies in
// [0, width)).
//
// Output: each tile gets a width × abs(height) row-major byte buffer with
// (none with Pixels::skip: headers and subtile flags only)
// palette indices; index 0 is transparent. game.exe draws the signed block
// coordinates directly (FUN_005130a0); d2d instead shifts blocks by
// max(0, -min(block.y)) to pack this nonnegative buffer (docs/research/re/dt1.md).
#pragma once

#include <picture.hpp>

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <span>
#include <utility>
#include <vector>

namespace d2d::dt1 {

struct Tile {
    std::int32_t  direction{};
    std::int16_t  roof_height{};
    std::uint16_t material_flags{};
    std::int32_t  height{};     // may be negative (floor tiles)
    std::int32_t  width{};
    std::int32_t  type{};       // orientation code
    std::int32_t  style{};
    std::int32_t  sequence{};
    std::int32_t  rarity_frame_index{};
    std::array<std::uint8_t, 25> subtile_flags{};
    std::int32_t y_shift{};             // added to block y to land in pixels[]
    std::vector<std::uint8_t> pixels;   // width * abs(height), 0=transparent
    picture::Id picture;
    std::vector<std::pair<std::int16_t, std::int16_t>> blocks;   // each block's top left in pixels[] (a wall's draw clips by them)
};

// Whether an archive decodes its tiles' pixels. A headless game server
// needs only the headers and subtile flags (walkability).
enum class Pixels { decode, skip };

class Archive {
public:
    Archive() = default;
    explicit Archive(std::span<const std::byte> bytes, Pixels pixels = Pixels::decode) { parse(bytes, pixels); }

    [[nodiscard]] std::span<const Tile> tiles() const noexcept { return tiles_; }
    [[nodiscard]] std::size_t size() const noexcept { return tiles_.size(); }

private:
    static std::int16_t rd_i16(const std::byte* source);
    static std::uint16_t rd_u16(const std::byte* source);
    static std::int32_t rd_i32(const std::byte* source);

    void parse(std::span<const std::byte> bytes, Pixels pixels);

    static std::size_t buf_height(const Tile& tile);

    static void allocate_pixels(Tile& tile);

    static void put_pixel(Tile& tile, std::int32_t pixel_x, std::int32_t pixel_y,
                          std::uint8_t value);

    static void decode_isometric(Tile& tile, std::int16_t block_x, std::int16_t block_y,
                                 std::span<const std::byte> enc);

    static void decode_rle(Tile& tile, std::int16_t block_x, std::int16_t block_y,
                           std::span<const std::byte> enc);

    std::vector<Tile> tiles_;
};

}  // namespace d2d::dt1
