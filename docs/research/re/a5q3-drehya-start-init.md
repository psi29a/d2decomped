# QUESTS: Act 5 Quest 3 Drehya Start Outside Town InitFn 67 — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0058a5b0` (89 bytes, `QUESTS/Quests/a5q3.cpp`; cited in
`quests-act5.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0058a5b0` | `a5q3_drehya_start_init` | 89 bytes (`0x0058a5b0..0x0058a608`), fastcall (`ECX=init_ctx`), plain `RET`, two callees (`FUN_00543640`, `FUN_005417d0`). Queries `quest = FUN_00543640([ctx+0], 0x21)` and returns early when null or `byte [quest+9] == 0`. Stores `[obj+0xc]` (or `0xffffffff` when `obj == 0`) into `dword [qdata+0xf8]` (`qdata = [quest+0x18]`). When `byte [qdata+0xa4] == 0`, schedules event `7` at `[qgame+0xa8] + 0x19` (`qgame = [quest+4]`) via `FUN_005417d0(ECX=qgame, EDX=obj, 7, tick+0x19, 0, 0)`. Verified by `tools/emu/a5q3_drehya_start_init.py --mutation-check` | not ported |

## `FUN_0058a5b0` (`a5q3_drehya_start_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0058a5b0..0x0058a5c8` | `MOV ECX,[ESI]` / `MOV EDX,0x21` / `CALL 0x543640` / `TEST EAX,EAX` / `CMP byte [EAX+9],0` / `JE` | look up active Act 5 Quest 3 record |
| `0x0058a5c9..0x0058a5e9` | load `[ESI+4]` GUID or `-1` / `CMP byte [EDX+0xa4],0` / `MOV [EDX+0xf8],ECX` / `JNE` | record object GUID and check spawn flag |
| `0x0058a5ea..0x0058a608` | load `qgame=[EAX+4]`, `tick=[qgame+0xa8]` / push `0, 0, tick+0x19, 7` / `CALL 0x5417d0` / `RET` | schedule event 7 after 25 ticks |

## Verification

```sh
cd tools/emu
.venv/bin/python a5q3_drehya_start_init.py --exe /path/to/game.exe --mutation-check
```
