// SPDX-License-Identifier: GPL-3.0-or-later
// Definitions for scene.hpp: the Scene's sprites loaded on first use.
#include "scene.hpp"

#include "common.hpp"
#include "load.hpp"

#include <cof_anim.hpp>
#include <compcode.hpp>
#include <d2s_items.hpp>
#include <dc6.hpp>
#include <item_art.hpp>
#include <rules.hpp>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <span>
#include <string>
#include <string_view>
#include <tuple>
#include <vector>

namespace d2d::client {

const std::uint8_t* Scene::monster_map(const std::string& code, int colour, int row) const {
    if (colour >= 8 && colour < 38) return rand_transforms.size() >= std::size_t(colour - 7) * 256 ? rand_transforms.data() + (colour - 8) * 256 : nullptr;
    const int table = Npc::palshift_table(colour, row >= 0 && std::size_t(row) < mon_npc.size() ? mon_npc[std::size_t(row)].hc_idx : -1);
    if (table < 0 || code.empty()) return nullptr;
    auto [found, fresh] = palshifts.try_emplace(code);
    if (fresh)
        if (auto bytes = mpqs.try_read(R"(data\global\monsters\)" + code + R"(\COF\palshift.dat)"))   // 0x477030, 0x477170
            found->second.assign(reinterpret_cast<const std::uint8_t*>(bytes->data()), reinterpret_cast<const std::uint8_t*>(bytes->data()) + bytes->size());
    return found->second.size() >= std::size_t(table + 1) * 256 ? found->second.data() + table * 256 : nullptr;
}

// A hero's animation for a mode. The in-game unit's COF is named by its own weapon class (FUN_0046e740 ->
// FUN_0064fa00 -> FUN_0064f060, rules::draw_weapon_class), the look bytes' class (FUN_00504af0) only the
// char-select and roster previews'; `weapon_class` empty leaves that one's (a co-op partner's: not traced).
const Scene::PlayerAnim& Scene::composite(int d2s_class, int mode, const Appearance& gfx, std::string_view weapon_class) const {
    std::array<std::uint8_t, 38> key{ std::uint8_t(d2s_class), std::uint8_t(mode) };
    std::copy(gfx.begin(), gfx.end(), key.begin() + 2);
    // The token as its id names it, as GameData::composite_timing keys it, so the key and the COF agree.
    const int class_id = weapon_class.empty() ? -1 : d2d::compcode::wclass_id(weapon_class);
    key[34] = class_id < 0 ? std::uint8_t(0xff) : std::uint8_t(class_id);
    key[35] = std::uint8_t(gfx.ethereal & 0xff); key[36] = std::uint8_t(gfx.ethereal >> 8);
    key[37] = std::uint8_t(gfx.holy_shield);
    const std::string_view canonical = class_id < 0 ? std::string_view{} : d2d::compcode::kWClass[std::size_t(class_id)];
    auto found = composites.find(key);
    if (found == composites.end()) {
        found = composites.emplace(key, load_composite(mpqs, comp, colormaps, d2s_class, mode, gfx, canonical)).first;
        if (const auto anim_info = anim_data.find(found->second.name); anim_info != anim_data.end())
            std::tie(found->second.speed, found->second.frames, found->second.action) = std::tuple{ anim_info->second.speed, anim_info->second.frames, anim_info->second.action };
        found->second.kind = "chars";               // logged when draw_composite blits it
    }
    return found->second;
}

// A monster's or object's animation for a mode, loaded once per COF it names.
const Scene::PlayerAnim& Scene::npc_anim(const Npc& npc, std::string_view mode) const {
    const std::string mode_text(mode);
    auto key = npc.root + "/" + npc.code + "/" + mode_text + "/" + std::string(cof_weapon_class(npc, mode));
    for (const auto& component : npc.comp) key += "/" + component;
    auto found = npc_anims.find(key);
    if (found == npc_anims.end()) {
        found = npc_anims.emplace(key, load_npc_composite(mpqs, npc, mode_text, sprite_store)).first;
        if (const auto anim_info = anim_data.find(found->second.name); anim_info != anim_data.end())
            std::tie(found->second.speed, found->second.frames, found->second.action) = std::tuple{ anim_info->second.speed, anim_info->second.frames, anim_info->second.action };
        found->second.kind = npc.root;
        // FUN_004db7b0 names a layer's item by its token (FUN_00633640): a Fallen's torch, misc.txt transparent.
        for (std::size_t layer = 0; layer < npc.comp.size() && layer < found->second.effect.size(); ++layer)
            if (const auto item = rules.item_info.find(npc.comp[layer]); item != rules.item_info.end()) found->second.effect[layer] = item->second.draw_effect;
    }
    return found->second;
}

// GameData::disguise_of's monster in its mode; a COF that doesn't load
// leaves the class's own body.
const Scene::PlayerAnim* Scene::disguise_anim(std::span<const std::string_view> held, int mode) const {
    const auto shown = disguise_of(held, mode);
    if (!shown) return nullptr;
    const auto& anim = npc_anim(mon_npc[shown->row], shown->mode);
    return anim.cof.layer_defs().empty() ? nullptr : &anim;
}

// A unique's or set item's column at its row, "" without one.
static std::string_view special_art(const d2d::d2s::Item& item, const std::vector<std::string>& unique, const std::vector<std::string>& set) {
    if (item.quality != 5 && item.quality != 7) return {};
    const auto& names = item.quality == 7 ? unique : set;
    const int row = item.quality == 7 ? item.unique_id : item.set_id;
    return row >= 0 && std::size_t(row) < names.size() ? std::string_view(names[std::size_t(row)]) : std::string_view{};
}

std::string_view Scene::flippy_file(const d2d::d2s::Item& item) const {
    const auto info = rules.item_info.find(item.code);
    return info == rules.item_info.end() ? std::string_view{} : d2d::rules::ground_art(info->second, special_art(item, unique_flippy, set_flippy));
}

const d2d::dc6::Sprite* Scene::flippy(std::string_view file) const {
    if (file.empty()) return nullptr;
    const std::string name(file);
    auto [found, fresh] = flippy_sprites.try_emplace(name);
    if (fresh)
        if (auto bytes = mpqs.try_read(R"(data\global\items\)" + name + ".dc6"))
            found->second = d2d::dc6::Sprite(*bytes);
    return found->second ? &*found->second : nullptr;
}

const d2d::dc6::Sprite* Scene::item_sprite(const d2d::d2s::Item& item) const {
    const auto info = rules.item_info.find(item.code);
    if (info == rules.item_info.end()) return nullptr;
    std::string_view picture;
    if (item.picture >= 0 && item.picture < 6)
        if (const auto found = type_invgfx.find(info->second.type); found != type_invgfx.end())
            picture = found->second[std::size_t(item.picture)];   // 0x62e920
    const std::string file(d2d::rules::inventory_art(info->second, item.quality, item.identified, item.quality == 7 ? item.unique_id : item.set_id,
                                                     special_art(item, unique_inv, set_inv), picture));
    if (file.empty()) return nullptr;
    auto [found, fresh] = item_sprites.try_emplace(file);
    if (fresh)
        if (auto bytes = mpqs.try_read(R"(data\global\items\)" + file + ".dc6"))
            found->second = d2d::dc6::Sprite(*bytes);
    return found->second ? &*found->second : nullptr;
}

// FUN_00493240: loaded when first drawn, kept.
const d2d::dc6::Sprite* Scene::hireable_icon(const std::string& name) const {
    if (name.empty()) return nullptr;
    auto [found, fresh] = hireable_icons.try_emplace(name);
    if (fresh)
        if (auto bytes = mpqs.try_read(R"(data\global\ui\Hireables\)" + name + ".dc6"))
            found->second = d2d::dc6::Sprite(*bytes);
    return found->second ? &*found->second : nullptr;
}

}  // namespace d2d::client
