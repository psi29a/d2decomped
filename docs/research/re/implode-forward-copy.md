# FUN_006b1160 — `implode_forward_copy`

Traced 2026-12-17 with tools/emu/implode_forward_copy.py. 55 bytes, two callers.

## Disassembly (0x6b1160..0x6b1196)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 006b1160 | `MOV ECX,[ESP+8]` | the second stack word becomes the source pointer |
| 006b1164 | `PUSH EBX` | frame, saved registers follow |
| 006b1165 | `MOV EDX,[ESP+8]` | past one push this is the first stack word: the destination |
| 006b116a | `MOV EAX,[ESP+0x14]` / `MOV ESI,EAX` / `SHR ESI,2` | the third stack word is the size; ESI = its dword count |
| 006b1178..1183 | `MOV EDI,[ECX]` / `[EDX],EDI` / both pointers += 4 / loop | copies size>>2 dwords forward, source into destination |
| 006b1185 | `AND EAX,0x3` / `JZ` | the remainder count; zero skips the byte loop |
| 006b118a..1191 | `MOV BL,[ECX]` / `[EDX],BL` / pointers += 1 / `DEC EAX` / loop | copies the size&3 remaining bytes one at a time |
| 006b1193 | `POP EDI` / `POP ESI` / `POP EBX` / `RET` | the saved registers come back; EAX is left at zero |

## Reading

Three stack words, plain RET with each caller cleaning them (`ADD ESP,0xc`): a raw
forward copy of size bytes from the source (second word) to the destination (first
word), dwords first and then the remainder, with no overlap handling beyond the
direction. The `DEC EAX` inside the byte loop walks the remainder count down, so EAX
leaves at zero whether or not a remainder existed; no caller reads it. Both callers
feed it real implode work: the builder entry `FUN_006b0870` copies the 0x40-byte
DISTLENS table from `0x74bab0` and the DISTCODES table from `0x74baf0` into the work
record (implode-main-loop.md "The work record"), and `implode_main_loop` slides its
output window between blocks (`+0x27cc ← +0x37cc`, D+0x204 bytes), which is this same
function run with a variable size.

## Oracle

    cd tools/emu && .venv/bin/python implode_forward_copy.py --exe /path/to/game.exe --mutation-check

The oracle runs game.exe's own function against a Python model that walks the same
order over mutable memory, so the overlapping fixed case (destination four bytes into
the source) pins the sequence: each dword write lands before later source reads. Six
planted defects — dwords rounded up, remainder bytes dropped, the byte loop run first,
a snapshot instead of live source reads, the size mask widened to seven, and source
and destination swapped — diverge on the fixed cases; the pattern carries a slow-varying
term so regions apart by a multiple of 128 do not look identical. ESP stays where the
three stack words left it (plain RET, callers clean up), EAX comes back at zero and
EBX/ESI/EDI are restored. 60 cases pass with the mutants caught at both the default
count and `--count 1`.