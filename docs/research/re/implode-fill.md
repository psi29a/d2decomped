# FUN_006b11a0 — `implode_fill`

Traced 2026-12-22 with tools/emu/implode_fill.py. 110 bytes, two call sites.

## Disassembly (0x6b11a0..0x6b120d)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 006b11a0 | `MOV EDX,[ESP+4]` | the first stack word becomes the destination |
| 006b11a4..11b1 | `PUSH EBX` / `PUSH ESI` / `PUSH EDI` / `PUSH EBP` | frame, the four saved registers |
| 006b11a6 | `XOR EBX,EBX` | BL = 0, so the upper bytes of EBX are clear |
| 006b11a8 | `MOV ESI,[ESP+0x14]` | past the two pushes (EBX, ESI) this is the third stack word: the size |
| 006b11ad | `MOV BL,[ESP+0x14]` | BL = the second stack word, the fill byte |
| 006b11b2..11b6 | `MOV EBP,ESI` / `SHR EBP,2` | EBP = the dword count |
| 006b11b9..11c5 | `MOV EAX,EBX` / `SHL ECX,0x10` / `OR EAX,ECX` / `SHL EAX,8` / `OR EAX,ECX` / `OR EAX,EBX` | EAX = the byte repeated four times, `b * 0x01010101` |
| 006b11c7..11d0 | `TEST EBP,EBP` / `JZ` / `CMP EBP,1` / `MOV EBP,1` | a zero count skips the loop; a count of one is left at one |
| 006b11d5..11d9 | `MOV EDI,EDX` / `MOV ECX,EBP` / `STOSD REP` | writes the dwords of the fill byte |
| 006b11db | `LEA EDX,[EDX+EBP*4]` | EDX moves past the dwords written |
| 006b11de..11e8 | `AND ESI,3` / `JZ` / `CMP ESI,1` / `MOV ESI,1` | the tail count; a zero tail skips to the epilogue |
| 006b11ed..11f8 | `MOV CH,BL` / `MOV CL,BL` / `MOV EAX,ECX` / `SHL EAX,0x10` / `MOV AX,CX` | rebuilds the same `b * 0x01010101` in EAX |
| 006b11fb..1200 | `MOV ECX,ESI` / `SHR ECX,2` / `STOSD REP` | a tail under four bytes shifts to zero, so this stores nothing |
| 006b1202..1207 | `MOV ECX,ESI` / `AND ECX,3` / `STOSB REP` | writes the tail bytes one at a time |
| 006b1209..120d | `POP EBP` / `POP EDI` / `POP ESI` / `POP EBX` / `RET` | the saved registers come back; a plain RET |

## Reading

Three stack words, plain RET with each caller cleaning them (`ADD ESP,0xc`): a fill
of `size` bytes at the destination (first word) with the fill byte (second word).
The dword loop stores `size >> 2` dwords of `b * 0x01010101` and the tail loop then
stores the `size & 3` leftover bytes, so the region comes out as `size` copies of
the fill byte. The `STOSD REP` at `0x6b1200` runs with ECX = `(size & 3) >> 2`,
which is zero for a tail under four bytes, and the `MOV ESI,1` clamps only feed that
empty store.

The four `POP`s restore EBX, ESI, EDI and EBP to the values the caller had, so they
read back as the caller left them. EAX holds the fill dword, ECX holds `b << 16`
only for a zero size (otherwise the dword loop's `REP STOSD` consumes it to zero),
and EDX moves over the complete dwords only: a size under four leaves it at the
destination.

Two call sites, both clearing a buffer with a fill byte of zero: `implode_main_loop`
(`FUN_006b0a10`) at `0x6b0a55` pushes a size of `0x800`, zero and the destination
`W+0x1fcc`, clearing the output buffer before the first block; `FUN_006b1210` (the
flush) at `0x6b1262` pushes `0x802`, zero and ESI, clearing the bytes it just wrote
while it keeps the byte at `W+0x27ca` in BL to put back afterwards. XrefsTo 2026-12-22:
2 sites.

## Oracle

    cd tools/emu && .venv/bin/python implode_fill.py --exe /path/to/game.exe --mutation-check

The oracle writes a poisoned region, calls game.exe's own function with the
destination, the fill byte and the size, and compares the region bytes, seven
registers, ESP and the return sentinel. The model derives the filled bytes from the
three arguments alone. Fixed cases cover a zero size, sizes one to seven, sizes that
are multiples of four, the fill byte 0 and `0xff`, and the region extremes; random
cases re-roll the size and the fill byte. Twelve planted defects — the fill dword
short a byte or short three bytes, the dword count off by one, a zero size writing a
dword, the tail taking the whole size, the tail dropped, EDX left at the destination
or moved by the size, EAX left as the byte or shifted into the top byte, ECX left as
the byte and ECX kept over the tail — are each caught by a fixed case, which is what
lets `--count 1` pass the mutation check. 300 cases pass with the mutants caught at
the default count and at `--count 1`.

d2d reads the MPQs through StormLib (`components/mpq`) and carries no counterpart of
this fill; storm-file.md:438 already lists it as "A fill with one byte, dwords then
bytes".