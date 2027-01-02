# Horadric Cube Recipe Input/Output Compilers (`0x00668600`, `0x00668a90`)

Date: 2027-01-01
Oracle: [cube_compile.py](../../../tools/emu/cube_compile.py) (zero MPQs required)
Test: [test_cube_compile.cpp](../../../tests/test_cube_compile.cpp) with frozen fixture [cube_compile_cases.inc](../../../tests/cube_compile_cases.inc) (720 cases)

## Verified functions

| Address | Size | Name | Scope & result |
| --- | --- | --- | --- |
| `0x00668600` | 1,157 B | `FUN_00668600` | `d2d::rules::compile_cube_input`: quote stripping, `"any"` (`0xffff`), 4-char `ItemTypes` (type-first, flag `0x02`) vs `Items` (flag `0x01`), case-insensitive `UniqueItems` (`0x41`, quality `7`) and `SetItems` (`0x41`, quality `5`), `qty=`, quality words (`low..tmp`), flags (`nos`, `sock`, `noe`, `eth`, `upg`, `bas`, `exc`, `eli`, `nru`), and stop-on-unknown-word. Matches `cube.cpp` across all frozen and live cases. |
| `0x00668a90` | 1,510 B | `FUN_00668a90` | `d2d::rules::compile_cube_output`: quote stripping, case-insensitive portals (`1..3`), case-sensitive `usetype` (`0xff`) / `useitem` (`0xfe`), 4-char `Items` (code-first, `0xfc`) vs `ItemTypes` (`0xfd`), `UniqueItems` (`0x08`, `0xfc`, quality `7`, `ilvl` from `+0x34`, continues parsing modifiers), `SetItems` (`0x08`, `0xfc`, quality `5`, `ilvl` from `+0x30`, returns `0` and stops parsing modifiers), `qty=`, `pre=`, `suf=`, quality words, `eth`, `sock=`, `mod`, `uns`, `rem`, `reg`, `exc`, `eli`, `rep`, `rch`. Matches `cube.cpp` across all frozen and live cases. |

## Unhooked callees & single hook

- **Unhooked in `game.exe`:** `item_row_by_code` (`0x00633640`), `code4_pad_c` (`0x00668510`), `cube_token_number` (`0x006685c0`), binary-search lookup `FUN_006bd130` (run against real sorted 8-byte `(u32 key, u32 idx)` synthetic tables for `0x96c824` and `0x96bcc4`), and CRT helpers `_atol` (`0x00681ebb`), `__stricmp` (`0x006841e9`), `_strcspn` (`0x00688990`).
- **Hooked:** `FUN_006bd3c0` (`ret 0xc`) only, returning synthetic `UniqueItems` (`0x96c850` sentinel) and `SetItems` (`0x96c844` sentinel) row indices case-insensitively.

## Precedence & layout details verified

- **Input vs output precedence on shared code `"dual"`:**
  - `FUN_00668600` tries `ItemTypes` before `Items` (`in|dual` → `kType`, `id = 3`).
  - `FUN_00668a90` tries `Items` before `ItemTypes` (`out|dual` → `kCode`, `id = 2`).
- **4-character boundary:** `t4ch` (type) and `i4ch` (item) resolve cleanly; `Gull` (4 chars, unique name) misses `any`/`ItemTypes`/`Items` and falls through to `UniqueItems`.
- **`reg` flag:** sets `kind = 0xff` (`usetype`) while leaving the previously resolved `+0x02` (`id`) field intact.
- **SetItem vs UniqueItem output:** `SetItems` stops parsing immediately and returns `0`; `UniqueItems` continues parsing trailing modifiers (including overwriting `quality`, e.g., `out|Gull,set` returns `1` with `quality = 5`).

## Mutation check & diff counts

- Mutation check (`cube_compile.py --exe /game/Game.exe --mutation-check`, seed `5`, 2,000 cases, 1,091 distinct answers): **14/14 mutants caught**:
  - `in any len 4` (135), `in item flag 1` (135), `in type flag 2` (275), `in uniq flag 0x41` (181), `in uniq qual 7` (96), `in set qual 5` (43), `in eli flag 0x400` (58), `in nru flag 0x800` (64), `out cow 1` (60), `out usetype ff` (27), `out code fc` (190), `out type fd` (157), `out reg ff` (53), `out rch 400` (50).
- Frozen suite (`tests/cube_compile_cases.inc`, seed `1`): `720 cases, 0 differ`.
- Live suite (`gen 2000 1` vs `test_cube_compile`): `0` diffs.
- Existing Cube tests (`D2_MPQ_DIR=/game ctest -R cube`): **6/6 passed** (`test_load_cube`, `test_cube`, `test_cube_compile`, `test_cube_empty`, `test_cube_matcher`, `test_cube_row_gate`).

## Not covered / known differences

- **Embedded quotes (truncation vs stripping):** `FUN_00668600` (`0x668609..0x668626`) and `FUN_00668a90` (`0x668a9d..0x668ac1`) skip at most one leading `"` and overwrite every subsequent `"` with `'\0'`, truncating at the first non-leading quote (e.g., `in|"rin",eth` drops `,eth`, `in|""a` becomes empty and returns `1`). `cube.cpp::trim_quotes` deletes all `"` characters instead. Generated cases only wrap whole strings in quotes.
- **`pre=` / `suf=` overflow:** `FUN_00668a90` writes `pre=` (`+0x0c`) and `suf=` (`+0x12`) sequentially with no 3-entry bounds check; `cube.cpp` caps each vector at 3 entries. Generated cases cap `pre=` and `suf=` at 3 each to avoid corrupting adjacent struct bytes in `game.exe`.
- **`qty` / `sock` without `=`:** malformed tokens lacking `=` are not generated (in `game.exe`, `FUN_00668600` / `FUN_00668a90` consume the next token or dereference a null cursor).
- **Return value (`1`/`0`):** `game.exe` returns `1` for empty input, `0` for empty/unknown/SetItem output, and `1` otherwise; `d2d::rules::compile_cube_input` / `compile_cube_output` return the structs directly (the test harness reconstructs `ret` from the parsed head and flags).
- **Property mod slots (`+0x18..+0x53`):** populated from separate `mod 1..5` columns by `FUN_00669130`, not by `FUN_00668a90`.
- **String hash internals (`FUN_006bd3c0`):** replaced by a case-insensitive map lookup hook; real hash-table construction and MPQ loading are outside this oracle.
