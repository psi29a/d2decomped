# GAME: S->C 0x68 move-to-unit packet handler — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045ce30` (105 bytes, `GAME/GAME/SCmd.cpp`; cited in
`net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045ce30` | `scmd_68_move_unit` | 105 bytes (`0x0045ce30..0x0045ce98`), fastcall (`ECX=unit`, `EDX=pkt`), plain `RET`, two callees (`FUN_004804e0`, `FUN_00480c10`). Builds a 7-dword local record `{u8 [pkt+0xa], u32 [pkt+0xb], u8 [pkt+0xf], u8 [pkt+0x11], i16 [pkt+0x12], u8 [pkt+0x14], u8 [pkt+0x10]}`, corrects unit coordinates via `client_position_correction(ECX=unit, DX=u16 [pkt+6], u16 [pkt+8], 0, 0, 0)`, and calls `FUN_00480c10(ECX=u8 [pkt+5], EDX=unit, &record, 1)`. Verified by `tools/emu/scmd_68_move_unit.py --mutation-check` | not ported |

## `FUN_0045ce30` (`scmd_68_move_unit`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045ce30..0x0045ce7c` | unpack `+0xa, +0xb, +0xf, +0x11, i16 +0x12, +0x14, +0x10` into `[ebp-0x1c..ebp-4]` | build 7-dword move-to-unit parameter record |
| `0x0045ce7d..0x0045ce81` | `CALL 0x4804e0(unit, u16 [pkt+6], u16 [pkt+8], 0, 0, 0)` | apply position correction |
| `0x0045ce82..0x0045ce98` | `MOVZX ECX,byte [ESI+5]` / push `1, &record` / `CALL 0x480c10` / `RET` | dispatch move-to-unit state update |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_68_move_unit.py --exe /path/to/game.exe --mutation-check
```
