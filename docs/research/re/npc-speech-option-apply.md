# NPC speech option apply callback (`FUN_0047cef0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0047cef0` (89 bytes;
cited in `docs/research/re/frontier-ring.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0047cef0` | `npc_speech_option_apply` | 89 bytes (`0x0047cef0..0x0047cf48`), `__thiscall (ECX=ctrl)`, plain `RET`, three callees (`npc_speech_set`, `set_72ae24`, tail `FUN_0049d570`). Passes `[ctrl+0x124]` to `npc_speech_set`, then re-reads `[ctrl+0x124]` and switches: `0` calls `set_72ae24(1)` then tail-calls `FUN_0049d570(0)`; `1` calls `set_72ae24(0)` then tail-calls `FUN_0049d570(1)`; `2` calls `set_72ae24(1)` then tail-calls `FUN_0049d570(1)`; any other value returns `(val - 2) & 0xffffffff` without calling either helper. Verified by `tools/emu/npc_speech_option_apply.py --mutation-check` | not ported |

## `FUN_0047cef0` (`npc_speech_option_apply`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0047cef0..0x0047cefd` | `npc_speech_set([ECX+0x124])` | persist NPC speech option value |
| `0x0047cefe..0x0047cf13` | `mov eax, [esi+0x124]`, switch on `0`, `1`, `2`, else `ret` | dispatch on mode `0` (audio), `1` (text), `2` (both) |
| `0x0047cf14..0x0047cf48` | `set_72ae24(a)` + `jmp FUN_0049d570(b)` | case `0`: `(1, 0)`; case `1`: `(0, 1)`; case `2`: `(1, 1)` |

## Verification

```sh
cd tools/emu
.venv/bin/python npc_speech_option_apply.py --exe /path/to/game.exe --mutation-check
```

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_004e0690` | the NPC Speech option stored | its UI state is plain members of ClientSession and the panels' state structs (session.hpp), read and set in place |
