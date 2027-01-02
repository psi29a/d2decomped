# Pre-1.09 `.d2s` save loader primitives ported and verified

Date: 2027-01-01

Issue #1235. Ports the pre-1.09 (patch 1.00–1.08, versions `0x47..0x5b`) `.d2s`
loader primitives into the new self-contained header
`components/d2s/d2s_old.hpp` (no edits to `d2s.hpp`, `d2s_items.hpp`, or
`d2s_write.hpp`) and verifies them against stock 1.14d's own code with no MPQ
files (`tools/emu/oldsave_loader.py`). This also covers `FUN_005339a0`, the
last untouched function in the `game.exe` gap map (`python3 tools/gaps.py`:
`untouched` drops from `1` to `0`).

Only external table, item-creation, and client-store sinks are hooked:
`oldsave_items` v47 (`0x533350`), v48+ (`0x5335e0`), `corpse_item_read`
(`0x533850`), `item_make` (`0x558d90`), `item_set_page` (`0x628280`),
`item_set_owner` (`0x629df0`), `player_client_get` (`0x5531c0`),
`client_set_slot` (`0x5390a0`), `player_set_switch_skill_a` (`0x623300`),
`player_set_switch_skill_b` (`0x623350`), `hireling_row` (`0x6562f0`),
`items_index` (`0x6335a0`), `legacy_item_row` (`0x6335f0`), and
`item_code_to_class` (`0x633680`).

## Covered functions

| Address | Name (`names.tsv`) | Role |
| --- | --- | --- |
| `0x00410e40` | `bitreader_init` | Initialize LSB-first bit reader (unhooked) |
| `0x00410e90` | `bitreader_bytes_used` | Return bytes consumed rounded up (unhooked) |
| `0x00411020` | `FUN_00411020` | Read unsigned bits LSB-first (unhooked) |
| `0x00411030` | `FUN_00411030` | Read signed bits LSB-first (unhooked) |
| `0x00530f40` | `oldsave_item_make` | Build `0x84`-byte `FUN_00558d90` make spec (`build_old_item_make_spec`) |
| `0x00532f30` | `FUN_00532f30` | Pre-1.09 `JM` item bitstream parser, all 4 branches (`parse_old_item_record`) |
| `0x005337f0` | `FUN_005337f0` | Version dispatch between v`0x47` and v`0x48..0x60` (`classify_old_item_version`) |
| `0x005339a0` | `FUN_005339a0` | Pre-1.09 corpse section header and loop (`parse_old_corpse_section`) |
| `0x00533a70` | `FUN_00533a70` | Pre-1.09 merc exp-per-level factor table (`old_merc_exp_factor`) |
| `0x00533bf0` | `merc_exp_for_level` | Pre-1.09 merc level and exp floor recomputation (`recompute_old_merc_exp`) |
| `0x00533f70` | `FUN_00533f70` | Extra hotkeys (`v > 0x48`, `0x9c..0xd8` → `+0x41`, `0xff` → `-1`) and weapon-swap pair (`v > 0x51`) |
| `0x006287a0` | `FUN_006287a0` | Flag bitmask test (unhooked) |
| `0x00663790` | `FUN_00663790` | Mercenary exp floor formula `(lvl + 1) * lvl * lvl * rate` (unhooked) |

## Notable `game.exe` behaviors matched / observed

- **`grid_index` truncation (`0x533099`, `0x533252`)**: `FUN_00532f30` reads
  12 bits for `grid_index` and stores `movzx edx, al` (truncating to 8 bits,
  `& 0xFF`). `parse_old_item_record` matches this directly.
- **`FUN_00533f70` consumed count (`0x533f9a`)**: when the client pointer is
  non-null, `*out_consumed` is set to `0x30` even when `version <= 0x48` and no
  slots are parsed; `parse_old_hotkeys` matches this directly.
- **Latent bug spotted in `oldsave_items` (`0x533412..0x53346a`, not ported
  here)**: the duplicate-suppression loop skips storing item 0 (when `count == 0`)
  and, for a hypothetical `count = k >= 1`, iteration `0` writes a mismatching
  record into `seen[k]` and increments both `count` and the loop index inside
  the comparison loop — causing it to match itself on iteration `k` (the next
  iteration when `k == 1`) and jump to the skip-sockets branch at `0x53349e`.

## Verification

- Oracle: `tools/emu/oldsave_loader.py --exe /game/Game.exe --mutation-check`
  - `ok: 2000 cases, 857 different answers`
  - 11/11 mutants caught:
    - `item_make ver_28=1`: 294 cases (`0x530fd1`)
    - `item_parse compact flag`: 146 cases (`0x532f60`)
    - `item_parse legacy len 0x19`: 68 cases (`0x533224`)
    - `dispatch ver 0x47`: 61 cases (`0x5337f6`)
    - `corpse ver range 0x19`: 49 cases (`0x5339b2`)
    - `corpse JM magic`: 152 cases (`0x5339c8`)
    - `merc_factor type0 lvl 0x31`: 1 case (`0x533a8a`)
    - `merc_exp start lvl 1`: 34 cases (`0x533bf9`)
    - `hotkey remap range 0x3c`: 116 cases (`0x533fb9`)
    - `hotkey remap add 0x41`: 174 cases (`0x533fbe`)
    - `merc_exp_calc imul`: 92 cases (`0x66379f`)
- Replay test: `tests/test_d2s_old.cpp` with frozen `tests/d2s_old_cases.inc`
  (`inc 720 1`):
  - `720 cases, 0 differ`
  - Live 2,000-case diff (`gen 2000 1`): `0` differences
- `uvx ruff check tools/emu/oldsave_loader.py`: passed
- `clang-tidy` on `tests/test_d2s_old.cpp`: 0 errors

## Not covered

- Wiring `components/d2s/d2s_old.hpp` into `d2s.hpp` / `World::load` and
  regenerating pre-1.09 item stats through `FUN_00558d90` (item generator)
  remain follow-up work for issue #1235 once open PR #1427 merges.
- `oldsave_items` v47 (`0x533350`), v48+ (`0x5335e0`), `corpse_item_read`
  (`0x533850`), and the top-level `FUN_00534020` orchestration (which calls
  `FUN_00532690`, `FUN_00532be0..0x532e90`, and unit/game creation) are not
  run unhooked here.
- Real `ItemTypes` / `Items` / `Hireling` table lookups (`0x6335a0`, `0x6335f0`,
  `0x633680`, `0x6562f0`) are hooked to synthetic test mappings.
