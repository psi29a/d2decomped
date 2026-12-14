# FUN_00450950 — `gamedata_record_copy`

One stack word and ECX as the destination, `RET 0x4`, EAX the destination back.
XrefsTo on `0x450950` on 2026-12-14 returns one call and nothing else: `FUN_00450d90`
at `00450e28`, the record-array grow. That caller keeps `{+0 count, +4 array}`-style
state in its own ECX record, calls `FUN_0044f820` on the entries past the new count,
allocates `count * 0x1df4` bytes under the Storm tag `.?AUSGAMEDATA@@` (`0x70f56c`),
copies the surviving records one by one with this function and then unlinks and frees
the old array. net-join.md:516 lists the function among the orphans of that family;
this section is its reading.

## The disassembly (0x450950..0x450d1d)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x450950..0x450961 | `PUSH EBP` / `MOV EBP,ESP` / `XOR EAX,EAX` / `PUSH EBX` / `MOV EBX,ECX` / `MOV [EBX+4],EAX` / `MOV [EBX+8],EAX` / `MOV [EBX+0xc],EAX` / `MOV [EBX+0x10],EAX` | the frame and the link clear: one zeroed EAX serves four stores at `+0x4`, `+0x8`, `+0xc` and `+0x10`. The dwords at `+0x0` and `+0x14` keep whatever the destination held |
| 0x450964..0x4509b4 | `MOV EAX,[EBP+0x8]` then the store pairs | the source pointer is reloaded from the stack word at the head of each group; `+0x18`..`+0x24` are dwords and `+0x28` is a word (`MOVZX ECX,word ptr [EAX+0x28]` / `MOV word ptr [EBX+0x28],CX`) |
| 0x4509b7..0x4509c4 | `PUSH ESI` / `PUSH EDI` / `LEA ESI,[EAX+0x4a]` / `LEA EDI,[EBX+0x4a]` / `MOV ECX,8` / `MOVSD.REP ES:EDI,ESI` | the eight-dword run at `+0x4a`, the first of the string moves |
| 0x4509c6..0x4509e8 | `MOVZX EDX,byte ptr [EAX+0x6a]` / `MOV byte ptr [EBX+0x6a],DL` and the same for `+0x6b`..`+0x6e` | the five single bytes; the byte at `+0x6f` is skipped and keeps the destination's value |
| 0x4509e9..0x450b47 | the store pairs from `+0x70` to `+0xec` | dwords, with the word at `+0x78` (`MOVZX ECX,word ptr [EAX+0x78]`); the two bytes at `+0x7a`/`+0x7b` are skipped as well |
| 0x450b4d..0x450b65 | `ADD EAX,0xf0` / `PUSH 0x1000` / `PUSH EAX` / `LEA EAX,[EBX+0xf0]` / `PUSH EAX` / `MOV [EBX+0xec],EDX` / `CALL FUN_006829c0` | the 0x1000-byte block at `+0xf0` goes through the CRT `memcpy`, three pushed words with the length pushed first, so the destination is the last pushed word and `arg(0)` |
| 0x450b6a..0x450c14 | `MOV EAX,[EBP+0x8]` / the store pairs and five more `MOVSD.REP` runs of 0x80 dwords | the source pointer comes back off the stack, `+0x10f0`/`+0x10f4` are dwords, the ten-dword run sits at `+0x10f8`, then 0x200-byte runs at `+0x1120`, `+0x1320`, `+0x1520`, `+0x1720` and `+0x1920`, the dword at `+0x1b20` and the run at `+0x1b24` |
| 0x450c16..0x450c61 | the dwords at `+0x1d24`..`+0x1d2c` interleaved with `ADD ESP,0xc`, then the runs at `+0x1d30` (0x10 dwords) and `+0x1d70` (0x12 dwords) | `ADD ESP,0xc` at 0x450c34 is the memcpy cleanup, twelve bytes the three pushes left; the stores around it keep going |
| 0x450c63..0x450d1d | the fifteen dwords at `+0x1db8`..`+0x1df0` / `POP EDI` / `POP ESI` / `MOV EAX,EBX` / `POP EBX` / `POP EBP` / `RET 0x4` | the tail of the record, then the epilogue: four pops undo the four register pushes and `RET 0x4` takes the stack word, leaving EAX the destination |

Nine hundred and seventy-six bytes, one stack word. ECX arrives as the destination and
is held in EBX for the whole call, the source is re-read from `[EBP+0x8]` whenever a
group ends, and ESI/EDI carry the string moves. The record is 0x1df4 bytes and the
three bytes at `+0x6f`, `+0x7a` and `+0x7b` are the only gaps between `+0x18` and the
end.

```sh
cd tools/emu
.venv/bin/python gamedata_record_copy.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00450950` | `gamedata_record_copy` | ECX destination, one stack word source (`ret 0x4`), EAX the destination back. The four link dwords at `+0x4`, `+0x8`, `+0xc` and `+0x10` are zeroed while `+0x0` and `+0x14` keep the destination's values; from `+0x18` to `+0x1df4` the source is copied through in the record's widths (dwords, the words at `+0x28` and `+0x78`, the five bytes at `+0x6a`, six `MOVSD.REP` runs of 0x80 dwords, runs of 8, 10, 0x10 and 0x12 dwords, and a 0x1000-byte `memcpy` at `+0xf0`), leaving the bytes at `+0x6f`, `+0x7a` and `+0x7b` alone. Caller `FUN_00450d90`, the record-array grow that resizes the `.?AUSGAMEDATA@@` array and copies the surviving records across | no counterpart found in the tree |
