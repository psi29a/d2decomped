// SPDX-License-Identifier: GPL-3.0-or-later
// Chat text as game.exe handles it: its window is ANSI, so the chat box holds
// code-page bytes, narrowed again to send and widened on receipt
// (chat-commands.md "Chat", net-packets.md 0x26). d2d's code page is 1252.
#pragma once

#include <cstddef>
#include <optional>
#include <string>
#include <string_view>

namespace d2d::tbl {

// A unit's byte in code page 1252, best-fit entries included; '?' for a
// unit the page has none for (WideCharToMultiByte without
// WC_NO_BEST_FIT_CHARS, and an ANSI window's WM_CHAR).
[[nodiscard]] auto ansi_byte(char16_t unit) -> char;

// Typed text as an ANSI window's WM_CHAR hands it to the chat box: each
// unit becomes its byte, kept as a unit of that value (FUN_0047ca70).
[[nodiscard]] auto box_units(std::string_view typed) -> std::string;

// The box's text as C->S 0x15 carries it, at most `max_bytes` bytes
// (WideCharToMultiByte at 0x47cc3a).
[[nodiscard]] auto ansi_from_text(std::string_view text, std::size_t max_bytes) -> std::string;

// A chat line's bytes (S->C 0x26 types 1, 2) as the client shows them, or
// none when it isn't shown (FUN_0049f490 -> FUN_0049e280).
[[nodiscard]] auto chat_text(std::string_view bytes, int message_language, int client_language) -> std::optional<std::string>;

}  // namespace d2d::tbl
