# Server: Allocate SGAMEDATA record (`FUN_00450390`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00450390` (85 bytes; cited in
`docs/research/re/net-join.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00450390` | `server_game_data_alloc` | 85 bytes (`0x00450390..0x004503e4`), thiscall `ECX` list, stack `(mode, extra, flags)` (`RET 0xc`): calls `storm_mem_alloc(extra + 0x1df4, ".?AUSGAMEDATA@@", -2, flags \| 8)`; if non-null zeroes link fields `[rec+4..+0x10]`; if `mode != 0` calls `FUN_004502a0(list, rec, mode, 0)`; returns `rec`. Verified by `tools/emu/server_game_data_alloc.py --mutation-check` | not ported |

## `FUN_00450390` (`server_game_data_alloc`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00450390..0x004503b3` | `storm_mem_alloc(extra + 0x1df4, 0x70f56c, -2, flags \| 8)` | allocate `SGAMEDATA` record |
| `0x004503b4..0x004503cb` | if non-null, zero `[eax+4..+0x10]` | initialize dual intrusive links |
| `0x004503cc..0x004503e4` | if `mode != 0`, `call 0x4502a0(edi, esi, mode, 0)`; return `esi` (`ret 0xc`) | optional list insertion |

## Verification

```sh
cd tools/emu
.venv/bin/python server_game_data_alloc.py --exe /path/to/game.exe --mutation-check
```
