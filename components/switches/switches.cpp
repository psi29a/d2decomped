// SPDX-License-Identifier: GPL-3.0-or-later
// game.exe 1.14d's switch names (docs/research/re/switches.md, the table
// at 0x00705040). Each entry is the token. A wired token also names the
// d2d option. Kind only separates a value word from the next switch:
// a wired switch passes that word through, and an ignored switch drops
// it. This is not game.exe's struct: no offsets, no ini defaults.
#include "switches.hpp"

#include <algorithm>
#include <cstddef>
#include <format>
#include <optional>
#include <span>
#include <string>
#include <string_view>
#include <vector>

namespace d2d::switches {
namespace {

enum class Kind { boolean, integer, text };

struct Token {
    std::string_view name;
    Kind kind;
    // Its row in D2.ini, and the value it has there when the row is missing (FUN_00405450).
    std::string_view section, key;
    int ini_default = 0;
    // Set when this token is wired. Empty means log it and drop it.
    std::string_view long_option{};
    // Set when d2d already does what the switch asks, or the part of it
    // that applies: logged in place of "not supported yet", then dropped.
    std::string_view note{};
};

constexpr Token kTokens[] = {
    { .name = "crash", .kind = Kind::boolean, .section = "DEBUG", .key = "CRASHAPP" },
    { .name = "w", .kind = Kind::boolean, .section = "VIDEO", .key = "WINDOW" },
    { .name = "window", .kind = Kind::boolean, .section = "VIDEO", .key = "WINDOW" },
    { .name = "windowed", .kind = Kind::boolean, .section = "VIDEO", .key = "WINDOW" },
    { .name = "nofixaspect", .kind = Kind::boolean, .section = "VIDEO", .key = "ASPECT" },
    { .name = "3dfx", .kind = Kind::boolean, .section = "VIDEO", .key = "3DFX" },
    { .name = "opengl", .kind = Kind::boolean, .section = "VIDEO", .key = "OPENGL" },
    { .name = "d3d", .kind = Kind::boolean, .section = "VIDEO", .key = "D3D" },
    { .name = "rave", .kind = Kind::boolean, .section = "VIDEO", .key = "RAVE" },
    { .name = "per", .kind = Kind::boolean, .section = "VIDEO", .key = "PERSPECTIVE", .long_option = "--perspective" },
    { .name = "lq", .kind = Kind::boolean, .section = "VIDEO", .key = "QUALITY" },
    { .name = "gamma", .kind = Kind::integer, .section = "VIDEO", .key = "GAMMA" },
    { .name = "vsync", .kind = Kind::boolean, .section = "VIDEO", .key = "VSYNC" },
    { .name = "fr", .kind = Kind::integer, .section = "VIDEO", .key = "FRAMERATE" },
    { .name = "s", .kind = Kind::text, .section = "NETWORK", .key = "SERVERIP" },
    { .name = "gametype", .kind = Kind::integer, .section = "NETWORK", .key = "GAMETYPE" },
    { .name = "arena", .kind = Kind::integer, .section = "NETWORK", .key = "ARENA" },
    { .name = "joinid", .kind = Kind::integer, .section = "NETWORK", .key = "JOINID" },
    { .name = "gamename", .kind = Kind::text, .section = "NETWORK", .key = "GAMENAME" },
    { .name = "bn", .kind = Kind::text, .section = "NETWORK", .key = "BATTLENETIP" },
    { .name = "mcpip", .kind = Kind::text, .section = "NETWORK", .key = "MCPIP" },
    { .name = "ama", .kind = Kind::boolean, .section = "CHARACTER", .key = "AMAZON", .ini_default = 1 },
    { .name = "pal", .kind = Kind::boolean, .section = "CHARACTER", .key = "PALADIN" },
    { .name = "sor", .kind = Kind::boolean, .section = "CHARACTER", .key = "SORCERESS" },
    { .name = "nec", .kind = Kind::boolean, .section = "CHARACTER", .key = "NECROMANCER" },
    { .name = "bar", .kind = Kind::boolean, .section = "CHARACTER", .key = "BARBARIAN" },
    { .name = "i", .kind = Kind::boolean, .section = "CHARACTER", .key = "INVINCIBLE" },
    { .name = "name", .kind = Kind::text, .section = "CHARACTER", .key = "NAME" },
    { .name = "realm", .kind = Kind::text, .section = "CHARACTER", .key = "REALM" },
    { .name = "ctemp", .kind = Kind::integer, .section = "CHARACTER", .key = "CTEMP" },
    { .name = "nm", .kind = Kind::boolean, .section = "MONSTER", .key = "NOMONSTERS" },
    { .name = "m", .kind = Kind::integer, .section = "MONSTER", .key = "MONSTERCLASS" },
    { .name = "minfo", .kind = Kind::boolean, .section = "MONSTER", .key = "MONSTERINFO" },
    { .name = "md", .kind = Kind::integer, .section = "MONSTER", .key = "MONSTERDEBUG" },
    { .name = "rare", .kind = Kind::boolean, .section = "ITEM", .key = "RARE" },
    { .name = "unique", .kind = Kind::boolean, .section = "ITEM", .key = "UNIQUE" },
    { .name = "act", .kind = Kind::integer, .section = "INTERFACE", .key = "ACT", .ini_default = 1 },
    { .name = "log", .kind = Kind::boolean, .section = "DEBUG", .key = "LOG" },
    { .name = "msglog", .kind = Kind::boolean, .section = "DEBUG", .key = "MSGLOG" },
    { .name = "safe", .kind = Kind::boolean, .section = "DEBUG", .key = "SAFEMODE" },
    { .name = "nosave", .kind = Kind::boolean, .section = "DEBUG", .key = "NOSAVE", .long_option = "--no-save" },
    // Ignored on purpose. switches.md: DEBUG/SEED is not traced into the
    // generator, so this is not d2d's --seed.
    { .name = "seed", .kind = Kind::integer, .section = "DEBUG", .key = "SEED" },
    { .name = "nopk", .kind = Kind::boolean, .section = "NETWORK", .key = "NOPK" },
    { .name = "cheats", .kind = Kind::boolean, .section = "DEBUG", .key = "CHEATS" },
    { .name = "teen", .kind = Kind::boolean, .section = "DEBUG", .key = "TEEN" },
    { .name = "ns", .kind = Kind::boolean, .section = "DEBUG", .key = "NOSOUND" },
    { .name = "npl", .kind = Kind::boolean, .section = "FILEIO", .key = "NOPREDLOAD" },
    { .name = "direct", .kind = Kind::boolean, .section = "FILEIO", .key = "DIRECT", .long_option = "--direct" },
    { .name = "lem", .kind = Kind::boolean, .section = "FILEIO", .key = "LOWEND" },
    { .name = "questall", .kind = Kind::boolean, .section = "DEBUG", .key = "QuEsTs" },
    { .name = "comint", .kind = Kind::integer, .section = "NETWORK", .key = "COMINT" },
    { .name = "skiptobnet", .kind = Kind::boolean, .section = "NETWORK", .key = "SKIPTOBNET" },
    { .name = "openc", .kind = Kind::boolean, .section = "NETWORK", .key = "OPENC" },
    { .name = "nocompress", .kind = Kind::boolean, .section = "FILEIO", .key = "NOCOMPRESS" },
    // game.exe always reads the .bin (0x744308 is 1); -txt compiles each
    // .txt into it first (0x44d9c0 sets 0x96c8b4). d2d reads the .txt then,
    // and writes no .bin.
    { .name = "txt", .kind = Kind::boolean, .section = "TXT", .key = "TXT", .long_option = "--txt" },
    { .name = "build", .kind = Kind::boolean, .section = "BUILD", .key = "BUILD" },
    { .name = "nosound", .kind = Kind::boolean, .section = "DEBUG", .key = "NOSOUND" },
    { .name = "sndbkg", .kind = Kind::boolean, .section = "DEBUG", .key = "SOUNDBKG" },
};

static_assert(sizeof(kTokens) / sizeof(kTokens[0]) == 58);

std::string lower_ascii(std::string_view word) {
    std::string lowered(word);
    for (char& character : lowered) {
        if (character >= 'A' && character <= 'Z')
            character = static_cast<char>(character - 'A' + 'a');
    }
    return lowered;
}

// The argument skips a leading space, tab, newline, or colon, and ends at the next (FUN_00405610).
std::string_view trim_argument(std::string_view value) {
    constexpr std::string_view kBetween = " \t\n:";
    value.remove_prefix(std::min(value.find_first_not_of(kBetween), value.size()));
    return value.substr(0, value.find_first_of(kBetween));
}

// Longest token that is a prefix. A one-letter token matches that way too,
// so -music is -m, the same as game.exe. The warning names what was typed.
const Token* match_token(std::string_view word, std::string_view& leftover) {
    const std::string lowered = lower_ascii(word);
    const Token* found = nullptr;
    for (const Token& token : kTokens) {
        if (!lowered.starts_with(token.name)) continue;
        if (found && found->name.size() >= token.name.size()) continue;
        found = &token;
    }
    if (!found) return nullptr;
    leftover = trim_argument(word.substr(found->name.size()));
    return found;
}

bool same_token(std::string_view typed, std::string_view token_name) {
    if (typed.empty() || typed[0] != '-') return false;   // 0x405570
    typed.remove_prefix(1);
    if (typed.size() != token_name.size()) return false;
    for (std::size_t index = 0; index < typed.size(); ++index) {
        char character = typed[index];
        if (character >= 'A' && character <= 'Z')
            character = static_cast<char>(character - 'A' + 'a');
        if (character != token_name[index]) return false;
    }
    return true;
}

// A negative integer value, such as -5. Not a switch: -nosave and --seed stay.
bool negative_integer(std::string_view word) {
    if (word.size() < 2 || word[0] != '-' || word[1] == '-') return false;
    for (std::size_t index = 1; index < word.size(); ++index)
        if (word[index] < '0' || word[index] > '9') return false;
    return true;
}

// True when `next` is this switch's value rather than another switch.
// A glued tail is already the value, so the next word is not. An integer
// value may be negative. The word itself is not read.
bool following_is_value(const Token& token, std::string_view leftover, std::string_view next) {
    if (token.kind == Kind::boolean || !leftover.empty()) return false;
    if (next.empty() || next[0] != '-') return true;
    return token.kind == Kind::integer && negative_integer(next);
}

// game.exe's application modes (FUN_00406340, the names at 0x007065c4).
// A word that starts with one, case and all, is a mode, not a switch.
constexpr std::string_view kModes[] = {"modstate0", "client", "server", "multiplayer", "launcher", "expand"};

// True when game.exe reads `word` (after the dash) as an application mode.
bool mode_word(std::string_view word) {
    for (const std::string_view mode : kModes)
        if (word.starts_with(mode)) return true;
    return false;
}

std::string ignored_line(std::string_view typed, const Token& token) {
    const std::string why = token.note.empty() ? std::string("ignored (not supported yet)") : std::format("ignored: {}", token.note);
    if (same_token(typed, token.name))
        return std::format("game.exe switch {} {}", typed, why);
    return std::format("game.exe switch {} read as -{}, {}", typed, token.name, why);
}

}  // namespace

// Rewrite game.exe's one-dash switches and drop its mode words (switches.hpp).
Translated translate(std::span<const std::string_view> arguments, const ValuesTaken& values_taken) {
    Translated result;
    if (arguments.empty()) return result;
    result.argv.emplace_back(arguments[0]);
    for (std::size_t index = 1; index < arguments.size(); ++index) {
        const std::string_view argument = arguments[index];
        // CLI11's end-of-options marker also ends legacy translation.
        if (argument == "--") {
            for (; index < arguments.size(); ++index) result.argv.emplace_back(arguments[index]);
            break;
        }
        if (argument.starts_with("--")) {
            result.argv.emplace_back(argument);
            const auto equals = argument.find('=');
            // All current d2d value options are scalar. Use the parser's
            // registered arity, not a second list of names or value types.
            // CLI11 also takes the next word for an empty --option=.
            if (equals == std::string_view::npos || equals + 1 == argument.size()) {
                const int required = values_taken(argument.substr(0, equals));
                for (int count = 0; count < required && index + 1 < arguments.size(); ++count)
                    result.argv.emplace_back(arguments[++index]);
            }
            continue;
        }
        // Two dashes are d2d's own. Anything else that isn't one dash plus
        // a word is left for CLI11, including an unknown -zzz.
        if (argument.size() < 2 || argument[0] != '-' || argument[1] == '-') {
            result.argv.emplace_back(argument);
            continue;
        }
        // Several in one argument ("-w -ns", -w-ns): each later dash starts the next (FUN_004058a0). All but the
        // last keep to their own argument, and one that names no switch is passed over.
        if (argument.find('-', 1) != std::string_view::npos) {
            std::string_view rest = argument.substr(1);
            std::string_view last;
            for (bool more = true; more;) {
                const auto dash = rest.find('-');
                more = dash != std::string_view::npos;
                std::string_view piece = rest.substr(0, dash);
                while (piece.ends_with(' ') || piece.ends_with('\t')) piece.remove_suffix(1);
                rest = more ? rest.substr(dash + 1) : std::string_view{};
                std::string_view value;
                const Token* named = match_token(piece, value);
                if (!named) {
                    if (!piece.empty()) result.ignored.push_back(std::format("game.exe switch -{} ignored (no such switch)", piece));
                } else if (!more && named->kind != Kind::boolean && value.empty()) last = piece;      // its value is the next word
                else if (named->long_option.empty()) result.ignored.push_back(ignored_line(std::format("-{}", piece), *named));
                else {
                    result.argv.emplace_back(named->long_option);
                    if (named->kind != Kind::boolean) result.argv.emplace_back(value);
                }
            }
            if (last.empty()) continue;
            std::string_view value;
            const Token* named = match_token(last, value);
            if (named && index + 1 < arguments.size() && following_is_value(*named, value, arguments[index + 1])) ++index;
            if (named) result.ignored.push_back(ignored_line(std::format("-{}", last), *named));
            continue;
        }
        std::string_view leftover;
        const Token* token = match_token(argument.substr(1), leftover);
        if (!token) {
            // -expand, -client, -launcher: a mode in game.exe and no switch.
            // Dropped and logged, so a game.exe command line still starts.
            if (mode_word(argument.substr(1)))
                result.ignored.push_back(std::format("game.exe mode {} ignored (not supported yet)", argument));
            else
                result.argv.emplace_back(argument);
            continue;
        }
        const bool next_is_value = index + 1 < arguments.size()
            && following_is_value(*token, leftover, arguments[index + 1]);
        // -nosave and -direct are wired (d2d's --no-save, --direct);
        // switches.md's d2d column says where each other one stands. A wired name is rewritten and its value is passed through for
        // CLI11, which checks the type. -seed stays ignored until
        // DEBUG/SEED is traced (switches.md). Anything else is logged and
        // dropped, value included, so an old command line still starts.
        // CLI11 2.6.2 keeps the last copy of a flag, so a repeated
        // --no-save is legal and this may emit it more than once.
        if (!token->long_option.empty()) {
            result.argv.emplace_back(token->long_option);
            if (token->kind == Kind::boolean) continue;
            if (!leftover.empty()) result.argv.emplace_back(leftover);
            else if (next_is_value) {
                result.argv.emplace_back(arguments[index + 1]);
                ++index;
            }
            continue;
        }
        if (next_is_value) ++index;
        result.ignored.push_back(ignored_line(argument, *token));
    }
    return result;
}

namespace {

std::string_view trimmed(std::string_view text) {
    constexpr std::string_view kBlank = " \t\r";
    text.remove_prefix(std::min(text.find_first_not_of(kBlank), text.size()));
    return text.substr(0, text.find_last_not_of(kBlank) + 1);
}

// The first `key` under `section` as Windows' profile calls read it: names in any case, `;` lines apart; none, nullopt.
std::optional<std::string_view> profile_value(std::string_view ini_text, std::string_view section, std::string_view key) {
    bool inside = false;
    while (!ini_text.empty()) {
        const auto end = ini_text.find('\n');
        const std::string_view line = trimmed(ini_text.substr(0, end));
        ini_text = end == std::string_view::npos ? std::string_view{} : ini_text.substr(end + 1);
        if (line.starts_with('[')) {
            if (inside) return std::nullopt;                     // the first such section is the one read
            inside = lower_ascii(trimmed(line.substr(1, line.find(']') - 1))) == lower_ascii(section);
            continue;
        }
        const auto equals = line.find('=');
        if (!inside || line.starts_with(';') || equals == std::string_view::npos) continue;
        if (lower_ascii(trimmed(line.substr(0, equals))) == lower_ascii(key)) return trimmed(line.substr(equals + 1));
    }
    return std::nullopt;
}

// GetPrivateProfileInt's: a sign and the digits it starts with, else 0.
long leading_integer(std::string_view text) {
    const bool negative = text.starts_with('-');
    if (negative || text.starts_with('+')) text.remove_prefix(1);
    long value = 0;
    for (const char digit : text.substr(0, 9)) {
        if (digit < '0' || digit > '9') break;
        value = value * 10 + (digit - '0');
    }
    return negative ? -value : value;
}

}  // namespace

std::vector<std::string> ini_switches(std::string_view ini_text, std::vector<std::string>& ignored) {
    std::vector<std::string> options;
    for (const Token& token : kTokens) {
        const auto value = profile_value(ini_text, token.section, token.key);
        if (!value) continue;
        const bool set = token.kind == Kind::text ? !value->empty() : token.kind == Kind::boolean ? (leading_integer(*value) != 0) != (token.ini_default != 0) : leading_integer(*value) != token.ini_default;
        if (!set) continue;
        const bool told = std::ranges::any_of(std::span(kTokens, std::size_t(&token - kTokens)), [&](const Token& other) { return other.section == token.section && other.key == token.key; });
        if (told) continue;                                      // -w, -window and -windowed are one row
        if (!token.long_option.empty()) options.emplace_back(token.long_option);
        else ignored.push_back(std::format("D2.ini [{}] {} ignored (not supported yet)", token.section, token.key));
    }
    return options;
}

}  // namespace d2d::switches
