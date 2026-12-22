# GAME: S->C 0x99 skill-effect-on-unit packet handler — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045de80` (63 bytes, `GAME/GAME/SCmd.cpp`; cited in
`net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045de80` | `scmd_99_skill_effect` | 63 bytes (`0x0045de80..0x0045debe`), fastcall (`ECX=pkt`), plain `RET`, two callees (`FUN_00463990`, `FUN_004ca200`). Resolves `caster = client_unit_find(u32 [pkt+2], u8 [pkt+1])` and `target = client_unit_find(u32 [pkt+0xa], u8 [pkt+9])`, returning early if either lookup yields null; otherwise calls `FUN_004ca200(ECX=caster, EDX=u16 [pkt+6], u8 [pkt+8], target, u16 [pkt+0xe])`. Verified by `tools/emu/scmd_99_skill_effect.py --mutation-check` | not ported |

## `FUN_0045de80` (`scmd_99_skill_effect`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045de80..0x0045de95` | `MOVZX EDX,[ESI+1]` / `MOV ECX,[ESI+2]` / `CALL 0x463990` / `JE` | resolve caster unit; bail if null |
| `0x0045de96..0x0045dea5` | `MOVZX EDX,[ESI+9]` / `MOV ECX,[ESI+0xa]` / `CALL 0x463990` / `JE` | resolve target unit; bail if null |
| `0x0045dea6..0x0045debe` | push `u16 [ESI+0xe]`, `target`, `u8 [ESI+8]` / `EDX=u16 [ESI+6]` / `ECX=caster` / `CALL 0x4ca200` / `RET` | dispatch skill effect on target |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_99_skill_effect.py --exe /path/to/game.exe --mutation-check
```
