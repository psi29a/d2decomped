# SRC: Character-select list teardown (`FUN_00438ea0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00438ea0` (148 bytes, `SRC/Src/CharSel.cpp`;
cited in `docs/research/re/char-select.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00438ea0` | `charsel_list_clear` | 148 bytes (`0x00438ea0..0x00438f33`), `void(void)`, plain `RET`, two callees (`composite_release`, `FUN_0040b3c0`). Walks the linked list at `DAT_00779dbc` (`+0x34c`), calling `composite_release([node+0x338], 1)` and `FUN_0040b3c0(node, 0x6d4dbc, 0x518, 0)` for each entry. Zeroes `DAT_00779dbc`, `DAT_00779dc4`, `DAT_00779dc8`, and `DAT_00779dd8`. If `DAT_00779dc0` is non-null, calls `composite_release([cur+0x338], 1)` when `[cur+0x334] == 0`, frees `cur` via `FUN_0040b3c0(cur, 0x6d4dbc, 0x2a1, 0)`, and clears `DAT_00779dc0`. Verified by `tools/emu/charsel_list_clear.py --mutation-check` | not ported |

## `FUN_00438ea0` (`charsel_list_clear`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00438ea0..0x00438edc` | walk `DAT_00779dbc` via `+0x34c`: `composite_release([node+0x338], 1)`, `FUN_0040b3c0(node, 0x6d4dbc, 0x518, 0)` | release and free list entries |
| `0x00438edd..0x00438efc` | zero `0x779dbc`, `0x779dc4`, `0x779dc8`, `0x779dd8` | reset list head, count, and scroll state |
| `0x00438efd..0x00438f33` | if `DAT_00779dc0 != 0`: optional `composite_release` when `[+0x334]==0`, `FUN_0040b3c0(..., 0x2a1, 0)`, zero `0x779dc0`; `RET` | free standalone selected entry |

## Verification

```sh
cd tools/emu
.venv/bin/python charsel_list_clear.py --exe /path/to/game.exe --mutation-check
```
