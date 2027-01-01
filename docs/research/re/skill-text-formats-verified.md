# SkillDesc text-formatting helpers (`0x004e6f60..0x004e83e0`, `0x004edb30`) verified against game.exe

Verified 2027-01-01 against stock `game.exe` 1.14d (issue #1271).

`tools/emu/skill_text_formats.py` runs 18 SkillDesc text-formatting helpers
unhooked (no MPQ files required) with `wsprintfA` (`0x6cc468`) and the three UI
string sinks (`0x526320`, `0x524a30`, `0x526700`) hooked to emit exact
concatenated token strings (with `<ID:hex>` placeholders for string-table
lookups, or `-` when nothing is emitted).

`tests/game/test_skill_text_formats.cpp` builds an in-memory `.tbl` buffer
with matching `<ID:hex>` entries and replays the 720 frozen cases from
`tests/skill_text_formats_cases.inc` (plus live case-file mode) against
`d2d::game::skill_text::*` and `desc_line` with no game data.

Result: 2,000 generated cases (389 distinct answers, seed 5), 0 differences
across all 720 frozen cases and 2,000 live cases (seed 1); 19/19 byte-level
mutants caught (at least one mutant per `# gaps-runs:` function).

## Hooked sinks

`wsprintfA` (via IAT slot `0x6cc468`), UTF-8-to-UTF-16 copy (`0x526320`),
string-table ID lookup (`0x524a30`), and UTF-16 append (`0x526700`).

## Verified functions

| Address | Name (`names.tsv` / entry) | Role |
| --- | --- | --- |
| `0x004e6f60` | `FUN_004e6f60` | EType (`1..6`) to damage label string ID |
| `0x004e73e0` | `skilldesc_signed_text` | Signed integer formatting (`+%d` / `%d`) |
| `0x004e7430` | `FUN_004e7430` | Tenths formatting (`+%d.%d` / `%d.%d`) |
| `0x004e7650` | `FUN_004e7650` | `Duration: a-b seconds` (`desc_line` case 16) |
| `0x004e77a0` | `FUN_004e77a0` | 256ths range formatting (`desc_line` case 43, scale 10) |
| `0x004e79e0` | `FUN_004e79e0` | Number after label (`desc_line` cases 4, 5) |
| `0x004e7a90` | `FUN_004e7a90` | 256ths single-value formatting (`desc_line` cases 60, 61) |
| `0x004e7b90` | `FUN_004e7b90` | Whole/part line with label |
| `0x004e7c30` | `FUN_004e7c30` | Number before label (`desc_line` cases 6, 7) |
| `0x004e7db0` | `FUN_004e7db0` | Count with singular/plural labels (`desc_line` case 36) |
| `0x004e7e70` | `FUN_004e7e70` | Number between labels (`desc_line` cases 2, 3) |
| `0x004e7f40` | `FUN_004e7f40` | Range between labels (`desc_line` cases 38, 52) |
| `0x004e8020` | `FUN_004e8020` | Labels followed by range (`desc_line` cases 58, 62) |
| `0x004e80f0` | `FUN_004e80f0` | Damage range with optional space (`desc_line` case 47) |
| `0x004e81c0` | `FUN_004e81c0` | Value followed by `percent` (`desc_line` cases 20, 21) |
| `0x004e82a0` | `FUN_004e82a0` | Yards formatting (`value * 20 / 3`, `desc_line` case 19) |
| `0x004e83e0` | `FUN_004e83e0` | Yards formatting (`value * 10 / 3`, `desc_line` case 37) |
| `0x004edb30` | `FUN_004edb30` | Frames formatted as seconds (`Builder::seconds`) |

## Not covered

- `FUN_004e7430` always formats `"%d.%d"`/`"+%d.%d"` (including `.0`);
  `skill_text::tenths` omits `.0` to combine `FUN_004e73e0` and `FUN_004e7430`,
  so the test appends `.0` when `part == 0` in the raw `tenths` sub-case.
- `FUN_004e77a0` is tested at `scale = 10` (matching `desc_line` case 43,
  which hardcodes `scale = 10`).
- `FUN_004e7b90` (`tenths_line`), `FUN_004e7db0` with `plus = 1` (case 36
  passes `plus = 0` at `0x4ee68c`), and `FUN_004e80f0` with `plus = 1` or
  `space = 1` and `low != high` (case 49 uses `skill_phys` rather than
  `calc_a`/`calc_b`) are replayed via `skill_text::Builder` / inline range
  formatting rather than `desc_line`.
- Non-ASCII UTF-8 strings, buffer truncation at `0x20` bytes, `FUN_004e7930`
  (`%s`/`%d` via `0x5269d0`), and `desc_line` cases requiring full `GameData`
  missile/monster/skill tables (`skill_tree_tip`, `skill_button_tip`).
