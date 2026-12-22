# GAME: S->C 0x67 move-to-(x, y) packet unpacker — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045cde0` (78 bytes, `GAME/GAME/SCmd.cpp`; cited in
`net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045cde0` | `scmd_67_move_xy` | 78 bytes (`0x0045cde0..0x0045ce2d`), fastcall plain `RET`, one callee (`FUN_00480c10`). Unpacks 7 dwords from packet `EDX` (`u16 +6`, `u16 +8`, `u8 +0xa`, `u8 +0xc`, sign-extended `s16 +0xd`, `u8 +0xf`, `u8 +0xb`) into a local array and calls `FUN_00480c10(ECX=u8 [pkt+5], EDX=unit, &array, 1)`. Verified by `tools/emu/scmd_67_move_xy.py --mutation-check` | not ported |

## `FUN_0045cde0` (`scmd_67_move_xy`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045cde0..0x0045ce1a` | `MOVZX`/`MOVSX` from `[EAX+6..0xf]` into `[EBP-0x1c..EBP-4]` | unpack 7 packet fields (note `MOVSX` at `+0xd` and swapped `+0xc`/`+0xb` order) |
| `0x0045ce1b..0x0045ce2d` | `PUSH 1` / `LEA ECX,[EBP-0x1c]` / `PUSH ECX` / `MOVZX ECX,[EAX+5]` / `CALL 0x480c10` / `RET` | dispatch move command with unit in `EDX` and opcode byte `[pkt+5]` in `ECX` |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_67_move_xy.py --exe /path/to/game.exe --mutation-check
```
