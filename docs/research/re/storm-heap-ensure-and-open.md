# Storm heap init guard and block-stream open (`FUN_00412710`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00412710` (69 bytes; cited in `docs/research/re/archive-mem-dump.md`, `docs/research/re/chat-ignorelist.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00412710` | `storm_heap_ensure_and_open` | 69 bytes (`0x00412710..0x00412752`), `__stdcall` (`filename`, `line`), `RET 8`. If `DAT_007788d0 == 0`, calls `FUN_00411cd0` and re-checks; if still `0`, reports error `0x8510007d` via `FUN_004117a0(0x6ced38, -1)` and returns `0`. Otherwise invokes `FUN_00411670(ESI=filename, EBX=line)` and returns `EAX`. Verified by `tools/emu/storm_heap_ensure_and_open.py --mutation-check` | not ported |

## `FUN_00412710` (`storm_heap_ensure_and_open`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00412710..0x0041272a` | if `[0x7788d0] == 0`: `call 0x411cd0`; re-check `[0x7788d0]` | lazily initialize Storm heap |
| `0x0041272b..0x00412742` | `esi = 0x8510007d`; `call 0x4117a0(0x6ced38, -1)`; return `0` | report initialization failure |
| `0x00412743..0x00412752` | `esi = [ebp+8]`; `ebx = [ebp+0xc]`; `call 0x411670`; `ret 8` | open block stream and return handle |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_heap_ensure_and_open.py --exe /path/to/game.exe --mutation-check
```
