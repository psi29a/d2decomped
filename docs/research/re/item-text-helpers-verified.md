# Item text helpers run against their oracles

Date: 2027-01-01

Stock 1.14d's own code (Unicorn, `tools/emu/item_text_helpers.py`) run unhooked
with no MPQ files for seven `item_text` helpers (`0x004834a0`, `0x004834e0`,
`0x00484ff0`, `0x004850a0`, `0x00485170`, `0x004861d0`, `0x0048be00`) and six
real UTF-16 helpers they call (`0x00526700`, `0x00526790`, `0x005267e0`,
`0x00526800`, `0x00526940`, `0x00526f20`).

Only UI and item-lookup sinks are hooked: `snprintf` (`0x413a40`), `string_id`
(`0x524a30`), `colour_prefix` (`0x4521c0`), `client_player` (`0x463de0`),
`attack_frames` (`0x62a710`), `unit_stat` (`0x625560`), and `item_is_type`
(`0x629bb0`).

## Covered functions

| Address | Name (`names.tsv`) | Role |
| --- | --- | --- |
| `0x004834a0` | `item_name_after_tag` | Returns text after the last `[xx]` gender tag (`after_gender_tag`) |
| `0x004834e0` | `hire_name_compose` | Substitutes `%N` placeholder and collapses a duplicate space right after it (`item_format`) |
| `0x00484ff0` | `FUN_00484ff0` | Formats required-level line with string ID `0x0d8d` |
| `0x004850a0` | `FUN_004850a0` | Formats required-strength line with string ID `0x0d82` when `base + bonus > 0` |
| `0x00485170` | `FUN_00485170` | Formats required-dexterity line with string ID `0x0d83` when `base + bonus > 0` |
| `0x004861d0` | `FUN_004861d0` | Formats weapon class and attack-speed band (`kSpeedColumn`, `kSpeedBand`, `0x0ff8..0x0ffd`) |
| `0x0048be00` | `FUN_0048be00` | Extracts matching gender form from an adjective string (`adjective_form` via `item_format`) |
| `0x00526700` | `wcs_cat` | UTF-16LE string concatenation (unhooked) |
| `0x00526790` | `FUN_00526790` | UTF-16LE bounded copy (unhooked) |
| `0x005267e0` | `wide_copy` | UTF-16LE NUL-terminated copy (unhooked) |
| `0x00526800` | `wide_length` | UTF-16LE string length (unhooked) |
| `0x00526940` | `wcs_str` | UTF-16LE substring search (unhooked) |
| `0x00526f20` | `narrow_to_wide` | ASCII-to-UTF-16LE widening (unhooked) |

## Discrepancy fixed

- `components/game/items/item_text.cpp` (`item_format`, matching `hire_name_compose`
  at `0x483566..0x483585`): after replacing `%N` with an argument, `game.exe`
  skips one space immediately following `%N` when the text before it (the
  substituted value, or the preceding character when empty) ends with `' '`
  and the next character is `' '`. `item_format` previously kept both spaces.

## Verification

- Oracle: `tools/emu/item_text_helpers.py --exe /game/Game.exe --mutation-check`
  - `ok: 2000 cases, 179 different answers`
  - 7/7 mutants caught (one per `item_text` entry):
    - `after_tag min len 3`: 114 cases (`0x4834c5`)
    - `hire_compose dbl space`: 30 cases (`0x483585`)
    - `req_level label 0xd8d`: 282 cases (`0x485038`)
    - `req_str label 0xd82`: 149 cases (`0x485108`)
    - `req_dex label 0xd83`: 177 cases (`0x4851d8`)
    - `weapon_speed cap 28`: 9 cases (`0x48622b`)
    - `gender_form skip 4`: 88 cases (`0x48be36`)
- Replay test: `tests/game/test_item_text_helpers.cpp` with frozen
  `tests/item_text_helpers_cases.inc` (`inc 720 1`):
  - `720 cases, 0 differ`
  - Live diff against `/tmp/ith_game.txt` (2,000 cases, seed 1): `0` differences
  - `ctest -R 'hover_codes|item_name_colours|item_name_tags|item_text_helpers'`: 4/4 passed
- `uvx ruff check tools/emu/item_text_helpers.py`: passed
- `clang-tidy` on `components/game/items/item_text.cpp` and
  `tests/game/test_item_text_helpers.cpp`: 0 errors

## Not covered

- `tests/game/test_item_text_helpers.cpp` calls `after_gender_tag`,
  `item_format` (including the `FUN_0048be00` adjective-form path via
  `"a0n1:%0"`), `kSpeedColumn`, and `kSpeedBand` directly; `req_level`,
  `req_str`, `req_dex`, and `weapon_speed`'s class-label / band-label string
  formatting are checked against local mirrors of the IDs and rules in the test
  harness rather than through full `item_hover_lines` / `GameData` setup.
- The 6 UTF-16 helpers (`0x00526700..0x00526f20`) are exercised transitively
  through the 7 `item_text` entry points rather than directly with standalone
  edge-case suites or dedicated mutants.
- Real TBL string resolution (`0x524a30`), colour-prefix rendering (`0x4521c0`),
  `snprintf` formatting edge cases (`0x413a40`), `attack_frames` calculation
  (`0x62a710`), and `item_is_type` table traversal (`0x629bb0`) are hooked out.
- Weapon speed `wclass` inputs outside `{-1, 0, 1, 2, 7, 8, 9}` and `req_str` /
  `req_dex` / `req_level` integer overflow bounds are not exercised.
- `item_format` (`components/game/items/item_text.cpp:304`) checks
  `starts_with('[')` before calling `adjective_form`, whereas `FUN_0048be00`
  searches anywhere via `wcs_str`; `ADJ_SAMPLES` only exercises strings that
  begin with `'['` or contain no tags.
