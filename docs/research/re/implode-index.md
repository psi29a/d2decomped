# FUN_006b1290 — `implode_index`

Traced 2026-12-24 with tools/emu/implode_index.py. 179 bytes, three call sites.

## Disassembly (0x6b1290..0x6b1342)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 006b1290 | `MOV EDX,[ESP+4]` | the first stack word, the work record W, read before the pushes |
| 006b1294..129f | `PUSH EBX` / `PUSH ESI` / `PUSH EDI` / `PUSH EBP` | frame, saved registers follow |
| 006b1296..12ab | `MOV ECX,EDX` / `LEA EBX,[EDX+0xdc8]` / `SUB ECX,EBX` / `ADD ECX,0x1fcb` / `SHR ECX,2` | the dword count of the region past the count array: 0x1203 >> 2 |
| 006b12ae..12b3 | `CMP ECX,1` / `JA` / `MOV ECX,1` | floored at one dword |
| 006b12b8..12bc | `MOV EDI,EBX` / `XOR EAX,EAX` / `STOSD.REP` | clears 0x480 dwords, W+0xdc8 up to W+0x1fc8 |
| 006b12be..12c2 | `MOV EAX,[ESP+0x18]` / `MOV ESI,[ESP+0x1c]` | the second stack word is the start pointer, the third the end argument |
| 006b12c6..12d8 | `MOV AL,[EAX]` / `MOVZX EDI,[ECX]` / `LEA EDI,[EDI+EDI*4]` / `ADD EDI,EDI` / `LEA EAX,[EDI+EAX*8]` | the pair hash 8*b0 + 10*b1 = 2*(4*b0 + 5*b1), so EAX is twice the word index |
| 006b12db | `INC word ptr [EAX+EDX+0xdc8]` | counts the pair (i, i+1) |
| 006b12e3..12e7 | `MOV EAX,ECX` / `CMP ESI,ECX` / `JA` | do-while: an empty or inverted range still counts the pair at start |
| 006b12e9..12fb | `ADD BP,[EBX]` / `ADD EBX,2` / `MOV [EBX-2],BP` / `LEA EAX,[EDX+0x1fc8]` / `CMP EAX,EBX` / `JA` | inclusive running totals over the cleared region, in place; BP starts at zero |
| 006b12fd..1300 | `DEC ESI` / `XOR EAX,EAX` / `XOR ECX,ECX` | the position pass starts one below end |
| 006b1302..1314 | `MOV AL,[ESI+1]` / `MOV CL,[ESI]` / `SHL ECX,3` / `LEA EBX,[EAX+EAX*4]` / `SUB EDI,EDX` / `LEA EAX,[ECX+EBX*2]` / `SUB DI,0x27cc` | the same hash again; EDI becomes i - W - 0x27cc, the position relative to the window base |
| 006b131a..1326 | `LEA EAX,[EAX+EDX+0xdc8]` / `MOV CX,[EAX]` / `DEC CX` / `MOV [EAX],CX` | takes the running total of that hash and puts back one less |
| 006b1329..132b | `MOV EAX,ECX` / `AND EAX,0xffff` | ECX now holds the decremented total, so this is the slot index |
| 006b1334 | `MOV word ptr [EDX+EAX*2+0x49d0],DI` | stores it in the position list |
| 006b133c | `CMP [ESP+0x18],ESI` / `JBE` | do-while: walks down to and including start |
| 006b133e..1342 | `POP EBP` / `POP EDI` / `POP ESI` / `POP EBX` / `RET` | the saved registers come back; EAX leaves as the last slot index |

## Reading

Three stack words and a plain RET, each call site cleaning them with `ADD ESP,0xc`.
It calls nothing and reaches no import. Over the work record it indexes one range of
the window: clear the count array at W+0xdc8, count each byte pair (i, i+1) for
i = start .. end-1 under the pair hash 4*b0 + 5*b1, turn those counts into inclusive
running totals in place, then walk the same pairs from end-1 down to start, taking
one from the running total of that pair's hash and storing `i - W - 0x27cc` at
`positions[total-1]`. Filling downwards is what makes each hash's position list come
out ascending, which is the order `FUN_006b0d90` (storm-file.md) walks it in.

The `MOV CX,[EAX]` at 0x6b1321 reloads ECX with the running total, so the slot index
is that total less one while the count bucket stays 4*b0 + 5*b1. The two indexes are
different calculations — one is the pair's count bucket, the other the running
total — and the oracle pins both as observed rather than reading either as a bug. Both loops are do-while, so an empty or
inverted range still processes exactly one pair: the count pass at start and the
position pass at end-1.

The three call sites sit in `implode_main_loop` (0x6b0ae8, 0x6b0afa, 0x6b0b1e) and
differ in which pointer they pass as start: the window base, that base plus
0x204 - D, or that base minus D, with the end argument one past a cursor. The
`+0x27cc` bias in the stored value is the same window base the longest match reads
candidates from (`LEA ESI,[ECX+EBX+0x27cc]` at 0x6b0e16), so a stored position is
already relative to it.

## Oracle

    cd tools/emu && .venv/bin/python implode_index.py --exe /path/to/game.exe --mutation-check

The oracle runs game.exe's own function against a Python model that replays the same
passes over one mutable image of the record, so the order of the stores is pinned
too. The image carries no zero word, which makes a stale count or slot visible.
Eleven planted defects — the clear skipped or one dword long, the hash factors
changed or swapped, exclusive instead of inclusive running totals, the running-total
pass stopping a word early, the position pass run upwards, the slot index left
un-decremented or taken from the hash, the stored value left un-biased, and the last
counted pair dropped — diverge on the fixed cases, which include a repeated pair, a
zero pair over a stale count, an empty range, an inverted range, a single pair and
distinct first bytes. ESP stays where the three stack words left it, EAX comes back
holding the slot index of the last position store, and EBX/ESI/EDI/EBP are restored.
60 cases pass with the mutants caught at both the default count and `--count 1`.