// SPDX-License-Identifier: GPL-3.0-or-later
#include "ds1.hpp"

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <span>
#include <stdexcept>
#include <utility>
#include <vector>

namespace d2d::ds1 {

Map::Map(int width, int height, int walls, int floors)
: version_(18), width_(width), height_(height), act_(1) {
    const auto cells = std::size_t(width) * std::size_t(height);
    walls_.assign(std::size_t(walls), Layer{ std::vector<Tile>(cells) });
    floors_.assign(std::size_t(floors), Layer{ std::vector<Tile>(cells) });
    shadows_.assign(1, Layer{ std::vector<Tile>(cells) });
}

std::uint32_t Map::word(const Tile& tile) {
    return std::uint32_t(tile.prop1) | std::uint32_t(tile.sequence) << 8 | std::uint32_t(tile.unknown1) << 14
         | std::uint32_t(tile.style) << 20 | std::uint32_t(tile.unknown2) << 26 | (tile.hidden ? 0x80000000u : 0u);
}

std::int32_t Map::Cursor::rd_i32() {
    if (at + 4 > end) throw std::runtime_error("DS1: read past end");
    std::int32_t value; std::memcpy(&value, at, 4); at += 4; return value;
}

std::uint32_t Map::Cursor::rd_u32() {
    if (at + 4 > end) throw std::runtime_error("DS1: read past end");
    std::uint32_t value; std::memcpy(&value, at, 4); at += 4; return value;
}

std::uint8_t Map::Cursor::rd_u8() {
    if (at >= end) throw std::runtime_error("DS1: read past end");
    return std::uint8_t(*at++);
}

void Map::Cursor::skip(std::size_t count) {
    if (count > static_cast<std::size_t>(end - at)) throw std::runtime_error("DS1: skip past end");
    at += count;
}

void Map::decode_tile_dword(std::uint32_t packed, Tile& tile) {
    tile.prop1     = std::uint8_t( packed        & 0xFF);
    tile.sequence  = std::uint8_t((packed >>  8) & 0x3F);
    tile.unknown1  = std::uint8_t((packed >> 14) & 0x3F);
    tile.style     = std::uint8_t((packed >> 20) & 0x3F);
    tile.unknown2  = std::uint8_t((packed >> 26) & 0x1F);
    tile.hidden    = (packed & 0x80000000u) != 0;
}

void Map::parse(std::span<const std::byte> bytes) {
    Cursor cursor{bytes.data(), bytes.data() + bytes.size()};

    version_ = cursor.rd_i32();
    // Sanity — real D2 DS1s span v3..v18 in the wild.
    if (version_ < 0 || version_ > 40)
        throw std::runtime_error("DS1: bogus version");

    width_  = cursor.rd_i32() + 1;
    height_ = cursor.rd_i32() + 1;
    if (width_  <= 0 || width_  > 1024) throw std::runtime_error("DS1: bad width");
    if (height_ <= 0 || height_ > 1024) throw std::runtime_error("DS1: bad height");

    if (version_ >= 8) act_ = cursor.rd_i32() + 1;
    std::int32_t sub_type = 0;
    if (version_ >= 10) sub_type = cursor.rd_i32();
    sub_type_ = sub_type;

    // File list (v3+).
    if (version_ >= 3) {
        const auto file_count = cursor.rd_i32();
        if (file_count < 0 || file_count > 64) throw std::runtime_error("DS1: bogus file count");
        files_.resize(file_count);
        for (auto& file : files_) {
            while (true) {
                const auto letter = cursor.rd_u8();
                if (letter == 0) break;
                file.push_back(static_cast<char>(letter));
            }
        }
    }

    // Unknown 8-byte block (v9..v13 only).
    if (version_ >= 9 && version_ <= 13) cursor.skip(8);

    // Layer counts.
    std::int32_t num_walls = 0;
    std::int32_t num_floors = 1;                // default when not specified
    std::int32_t num_shadows = 1;               // always exactly 1 unless zero
    if (version_ >= 4) {
        num_walls = cursor.rd_i32();
        if (version_ >= 16) num_floors = cursor.rd_i32();
    }
    if (num_walls   < 0 || num_walls   > 4) throw std::runtime_error("DS1: bad walls");
    if (num_floors  < 0 || num_floors  > 2) throw std::runtime_error("DS1: bad floors");

    walls_.assign(num_walls,  Layer{});
    floors_.assign(num_floors, Layer{});
    shadows_.assign(num_shadows, Layer{});
    const auto cells = std::size_t(width_) * height_;
    for (auto& layer : walls_)   layer.cells.assign(cells, Tile{});
    for (auto& layer : floors_)  layer.cells.assign(cells, Tile{});
    for (auto& layer : shadows_) layer.cells.assign(cells, Tile{});

    // Layer stream: interleaved per Blizzard's order.
    // For versions <4 the schema is one wall + one floor + orientation +
    // one substitute + one shadow, back-to-back. We don't hit that in
    // practice (D2 LoD uses v17+), so throw fast if encountered.
    if (version_ < 4)
        throw std::runtime_error("DS1: v<4 layer schema not supported");

    for (std::int32_t wall = 0; wall < num_walls; ++wall) {
        // wall dword
        for (std::size_t i = 0; i < cells; ++i) {
            decode_tile_dword(cursor.rd_u32(), walls_[wall].cells[i]);
        }
        // orientation dword (paired with each wall)
        for (std::size_t i = 0; i < cells; ++i) {
            const auto packed = cursor.rd_u32();
            auto& tile = walls_[wall].cells[i];
            tile.wall_type = std::uint8_t(packed & 0xFF);
            tile.wall_zero = (packed >> 8) & 0x00FFFFFFu;
        }
    }
    for (std::int32_t floor = 0; floor < num_floors; ++floor) {
        for (std::size_t i = 0; i < cells; ++i) {
            decode_tile_dword(cursor.rd_u32(), floors_[floor].cells[i]);
        }
    }
    if (!shadows_.empty()) {
        for (std::size_t i = 0; i < cells; ++i) {
            decode_tile_dword(cursor.rd_u32(), shadows_[0].cells[i]);
        }
    }
    // FUN_00665950 consumes the layer for types 1 and 2 as soon as the
    // header has a substitution type (v10). Groups start later, at v12.
    if (sub_type == 1 || sub_type == 2) cursor.skip(cells * sizeof(std::uint32_t));

    // Objects (v3+).
    if (version_ >= 3) {
        const auto object_count = cursor.rd_i32();
        if (object_count < 0 || object_count > 100000) throw std::runtime_error("DS1: bogus object count");
        objects_.resize(object_count);
        for (auto& object : objects_) {
            object.type  = cursor.rd_i32();
            object.id    = cursor.rd_i32();
            object.x     = cursor.rd_i32();
            object.y     = cursor.rd_i32();
            object.flags = cursor.rd_i32();
        }
    }

    // Substitution groups (v12+, sub_type 1/2).
    if (version_ >= 12 && (sub_type == 1 || sub_type == 2) && cursor.at < cursor.end) {
        if (version_ >= 18) cursor.skip(4);
        const auto group_count = cursor.rd_i32();
        if (group_count < 0 || group_count > 100000) throw std::runtime_error("DS1: bogus group count");
        groups_.resize(std::size_t(group_count));
        // Act1/Outdoors/Trees.ds1 (v12) says 14 groups and ends 12 bytes
        // into the 14th; game.exe (FUN_00665950) reads on past its buffer.
        // Past the end reads as 0 here (a 0x0 group that stamps nothing).
        auto read_i32 = [&] { return cursor.at + 4 <= cursor.end ? cursor.rd_i32() : (cursor.at = cursor.end, 0); };
        for (auto& group : groups_) {
            group.x = read_i32(); group.y = read_i32(); group.width = read_i32(); group.height = read_i32();
            if (version_ >= 13) group.variants = read_i32();
        }
    }

    // NPC paths (v14+): {count, x, y} then `count` points. The path
    // belongs to the last object loaded at (x, y): FUN_00665950
    // adds each unit at the head of its list before looking up paths.
    if (version_ >= 14 && cursor.at < cursor.end) {
        const auto point_count = cursor.rd_i32();
        if (point_count < 0 || point_count > 100000) throw std::runtime_error("DS1: bogus path count");
        for (std::int32_t k = 0; k < point_count; ++k) {
            const auto count = cursor.rd_i32();
            const auto x = cursor.rd_i32(), y = cursor.rd_i32();
            if (count < 0 || count > 10000) throw std::runtime_error("DS1: bogus path length");
            if (count == 0) continue;
            std::vector<PathPoint> path(static_cast<std::size_t>(count));
            for (auto& point : path) {
                point.x = cursor.rd_i32();
                point.y = cursor.rd_i32();
                if (version_ >= 15) point.action = cursor.rd_i32();
            }
            for (auto object = objects_.rbegin(); object != objects_.rend(); ++object) {
                if (object->id < 0 || object->x != x || object->y != y) continue;
                object->path = std::move(path);
                break;
            }
        }
    }
}

}  // namespace d2d::ds1
