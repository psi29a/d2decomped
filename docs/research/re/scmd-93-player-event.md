# GAME: S->C 0x93 player-event packet handler — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0045dd10` (70 bytes, `GAME/GAME/SCmd.cpp`; cited in
`net-packets.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045dd10` | `scmd_93_player_event` | 70 bytes (`0x0045dd10..0x0045dd55`), fastcall (`ECX=pkt`), plain `RET`, two callees (`FUN_00463990`, `FUN_004c7990`). Loads `u32 [pkt+1]`, `u8 [pkt+5]` (subtracting `0x100` only when strictly greater than `0x80`, leaving `0x80` as `+128`), `u8 [pkt+6]`, and `u8 [pkt+7]` into the low byte of `[ebp-4]` (whose upper three bytes retain initial `ECX=pkt`). Resolves `unit = client_unit_find(u32 [pkt+1], 0)`; when non-null calls `FUN_004c7990(unit, edx=adj_b5, u8 [pkt+6], [ebp-4])`. Verified by `tools/emu/scmd_93_player_event.py --mutation-check` | not ported |

## `FUN_0045dd10` (`scmd_93_player_event`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0045dd10..0x0045dd2c` | `MOV EAX,ECX` / `MOV ECX,[EAX+1]` / `MOVZX ESI,byte [EAX+5]` / `CMP ESI,0x80` / `JLE` / `SUB ESI,0x100` | unpack unit id and sign-adjust byte `+5` only above `0x80` |
| `0x0045dd2d..0x0045dd40` | `MOVZX EDI,byte [EAX+6]` / `MOV AL,[EAX+7]` / `XOR EDX,EDX` / `MOV [EBP-4],AL` / `CALL 0x463990` / `JE` | look up type-0 unit; return if null |
| `0x0045dd42..0x0045dd55` | `PUSH [EBP-4]` / `PUSH EDI` / `MOV EDX,ESI` / `MOV ECX,EAX` / `CALL 0x4c7990` / `RET` | forward unpacked fields to `FUN_004c7990` |

## Verification

```sh
cd tools/emu
.venv/bin/python scmd_93_player_event.py --exe /path/to/game.exe --mutation-check
```
