# SRC: D2Win control unlink (`FUN_004f9310`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004f9310` (172 bytes, `SRC/Src/D2WinMain.cpp`;
cited in `docs/research/re/d2win-messages.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004f9310` | `d2win_control_remove` | 172 bytes (`0x004f9310..0x004f93bb`), stdcall (`ctrl`), `RET 0x4`, one callee (`d2win_list_append`). Clears any matching global pointer among `DAT_007d55cc`, `DAT_007d55c8`, `DAT_007d55d4` (which also clears `DAT_007d55e8`), and `DAT_007d55d0`. Returns 0 if the active control list head `DAT_007d55bc` is null. Otherwise unlinks `ctrl` from the `+0x3c` singly linked list, calls `d2win_list_append(ECX=ctrl)` when found, and returns 1. Verified by `tools/emu/d2win_control_remove.py --mutation-check` | not ported |

## `FUN_004f9310` (`d2win_control_remove`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004f9310..0x004f9356` | compare `ctrl` against `0x7d55cc`, `0x7d55c8`, `0x7d55d4` (+`0x7d55e8`), `0x7d55d0` and zero matches | clear stale focus/hover globals |
| `0x004f9357..0x004f9382` | if `DAT_007d55bc == 0` return 0; if head matches, unlink head and `CALL d2win_list_append`, return 1 | handle empty list and head removal |
| `0x004f9383..0x004f93bb` | walk `[node+0x3c]`; on match unlink and `CALL d2win_list_append`; return 1; `RET 0x4` | unlink interior/tail control |

## Verification

```sh
cd tools/emu
.venv/bin/python d2win_control_remove.py --exe /path/to/game.exe --mutation-check
```
