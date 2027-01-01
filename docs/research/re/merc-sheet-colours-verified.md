# Hireling screen value colours (`FUN_0048a990`) verified against game.exe

Verified 2027-01-01 against stock `game.exe` 1.14d (issue #1271).

`tools/emu/merc_sheet_colours.py` runs `FUN_0048a990` and its stat/state-set
helpers unhooked against a mock unit, `D2StatList`, `States.txt` bitmasks,
`ItemStatCost.txt` buffer, and `DifficultyLevels.txt` penalties, capturing the
12 colour arguments passed to `0x00502320` (`arg(1)`) in screen order:
experience, level, next, strength, dexterity, damage, defense, fire, cold,
lightning, poison, life.

`tests/test_merc_sheet_colours.cpp` replays the 720 frozen cases from
`tests/merc_sheet_colours_cases.inc` (plus live case-file mode) against
`d2d::rules::merc_sheet_colours` with no game data.

Result: 3,000 generated cases (2,093 distinct answers, seed 5), 0 differences
across all 720 frozen cases and 3,000 live cases (seed 1); 30/30 byte-level
mutants caught.

## Fixes

1. **`merc_sheet_colours` (`FUN_0048a990`, `0x48af0f..0x48af1d`):** clamp the
   displayed resistance to `-100` (`std::max(unit.res[index], -100)`) before
   comparing it to `min(75 + stat(res_stat + 1), 95)` for the gold (`4`) cap
   colour. Previously `components/rules/ui/merc_sheet.cpp` compared the
   unclamped value, differing on 12/720 frozen and 50/3,000 live cases when
   `res = -150` and `max_res = -200` (clamped `-100 >= -125` is gold `4`, not
   red `1`). Note that `game.exe` duplicates the `-100` clamp at
   `0x48af1f..0x48af29` before testing `< 0` for red (`1`).

## Hooked sinks

Font, formatting, text measurement, and draw sinks (`0x502ef0`, `0x413a40`,
`0x526320`, `0x525fb0`, `0x502520`, `0x501820`, `0x502320`), defense getter
(`0x6223f0`), and HP/class/expansion/difficulty getters (`0x451f50`,
`0x479080`, `0x464820`, `0x451f60`, `0x44dcc0`, `0x44dcd0`).

## Verified functions

| Address | Name (`names.tsv` / entry) | Role |
| --- | --- | --- |
| `0x0048a990` | `FUN_0048a990` | Draws the 12 Hireling screen values and computes each colour |
| `0x004a7080` | `centered_glyph_draw` | Measures text, centers it, and forwards colour to `0x00502320` |
| `0x00611d30` | `FUN_00611d30` | Bounds-checks a table row index against count |
| `0x00624b90` | `stat_list_exact_index` | Exact stat key lookup in a sorted stat array |
| `0x00624ed0` | `FUN_00624ed0` | Looks up a stat value in the base stat array (`list + 0x24`) |
| `0x00624f60` | `FUN_00624f60` | Looks up a stat value in the full/queued stat array (`list + 0x48`) |
| `0x006253b0` | `FUN_006253b0` | Reads a unit's base stat value |
| `0x00625480` | `unit_stat_value` | Reads a unit's current stat value |
| `0x00625bb0` | `FUN_00625bb0` | Returns the unit's state bitset pointer (`list + 0x58`) |
| `0x00625d10` | `unit_max_life` | Reads a unit's max life stat (`7`) |
| `0x0063a130` | `state_words_intersect` | Tests whether a unit's active states intersect a state bitset |
| `0x0063a550` | `FUN_0063a550` | `armblue` state-set check (`sgptDataTables + 0x118`) |
| `0x0063a570` | `state_set_test_b` | `rfblue` state-set check (`sgptDataTables + 0x11c`) |
| `0x0063a590` | `state_set_test_c` | `rcblue` state-set check (`sgptDataTables + 0x120`) |
| `0x0063a5b0` | `state_set_test_d` | `rlblue` state-set check (`sgptDataTables + 0x124`) |
| `0x0063a5d0` | `state_set_test_e` | `rpblue` state-set check (`sgptDataTables + 0x128`) |
| `0x0063a610` | `state_set_test_g` | `rfred` state-set check (`sgptDataTables + 0x134`) |
| `0x0063a630` | `state_set_test_h` | `rcred` state-set check (`sgptDataTables + 0x138`) |
| `0x0063a650` | `state_set_test_i` | `rlred` state-set check (`sgptDataTables + 0x13c`) |
| `0x0063a670` | `state_set_test_j` | `rpred` state-set check (`sgptDataTables + 0x140`) |

## Not covered

- Formatted text strings, coordinates, font selection, and numeric defense
  computation (`0x6223f0` is hooked to return `armor_def + stat 31`).
- Non-zero poison length (`stat 0x3b`) and poison count (`stat 0x146`) are
  fixed to `0`; the oracle only checks poison element colour (`2`) when stats
  `57`/`58` are non-zero.
- Non-expansion / Classic resistance penalty path (`0x44dcc0` is hooked to `1`).
- `max_life < base_life` is not exercised in the generated cases (both paths
  give colour `0`).
- `stat_list.flags` is fixed to `0x80000000` (the bit 31 = 0 stat-list path is
  not covered).
- The `"res floor -100"` mutant patches `0x48af16` from `-100` to `127` to
  confirm the clamp branch executes (because `0x48af1f..0x48af29` repeats the
  `-100` clamp before checking `< 0`), rather than pinning `-100` vs `-99`.
