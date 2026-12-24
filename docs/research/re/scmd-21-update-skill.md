# GAME: S->C 0x21 update-skill packet handler — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045dcd0` (64 bytes, `GAME/GAME/SCmd.cpp`; cited in
`frontier-ring.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045dcd0` | `scmd_21_update_skill` | 64 bytes (`0x0045dcd0..0x0045dd0f`), fastcall (`ECX=pkt`), plain `RET`, two callees (`FUN_00463990`, `FUN_00647280`) plus tail jump to `clear_7c0c3c` (`FUN_004aa8f0`). Resolves `unit = client_unit_find(u32 [pkt+3], u8 [pkt+1])`. When null, returns without touching `[0x7c0c3c]`; otherwise calls `FUN_00647280(unit, u16 [pkt+7], u8 [pkt+9], u8 [pkt+2], 0x6d69e4, 0xa8c)` and tail-jumps to `FUN_004aa8f0` to zero `[0x7c0c3c]`. Verified by `tools/emu/scmd_21_update_skill.py --mutation-check` | not ported |

## `FUN_0045dcd0` (`scmd_21_update_skill`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045dcd0..0x0045dce7` | `MOVZX EDX,[ESI+1]` / `MOV ECX,[ESI+3]` / `MOVZX EDI,word [ESI+7]` / `CALL 0x463990` / `JE` | resolve target unit; return if null |
| `0x0045dce8..0x0045dd0f` | push `0xa8c`, `0x6d69e4`, `u8 [ESI+2]`, `u8 [ESI+9]`, `u16 [ESI+7]`, `unit` / `CALL 0x647280` / `JMP 0x4aa8f0` | apply skill level update and tail-clear `[0x7c0c3c]` |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_21_update_skill.py --exe /path/to/game.exe --mutation-check
```
