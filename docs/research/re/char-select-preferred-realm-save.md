# FRONTEND: Save Preferred Realm and reset char-select state (`FUN_0043a950`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0043a950` (79 bytes; cited in
`docs/research/re/src-frontier.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0043a950` | `char_select_preferred_realm_save` | 79 bytes (`0x0043a950..0x0043a99e`), stdcall (1 unused arg, `ret 4`). Copies `DAT_00779c88` into `DAT_00779a40` via `FUN_004135d0(..., 0x7fffffff)`, writes `"Preferred Realm"` under `"Diablo II"` via `reg_set_string` (`FUN_00415070`), calls `FUN_0042f3f0()` and `char_select_flags_reset` (`FUN_0043a730`) when `DAT_007795ec == 1`, clears `DAT_00779c6c = 0`, and returns `1`. Verified by `tools/emu/char_select_preferred_realm_save.py --mutation-check` | not ported |

## `FUN_0043a950` (`char_select_preferred_realm_save`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0043a950..0x0043a979` | copy `0x779c88` -> `0x779a40`; `reg_set_string("Diablo II", "Preferred Realm", 0, 0x779a40)` | persist selected realm |
| `0x0043a97a..0x0043a98c` | if `[0x7795ec] == 1`: `FUN_0042f3f0()`; `char_select_flags_reset()` | refresh char-select state |
| `0x0043a98d..0x0043a99e` | `[0x779c6c] = 0`; return `1` (`ret 4`) | clear pending flag and succeed |

## Verification

```sh
cd tools/emu
.venv/bin/python char_select_preferred_realm_save.py --exe /path/to/game.exe --mutation-check
```
