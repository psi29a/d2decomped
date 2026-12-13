# SOURCE: the mask bit index — game.exe 1.14d

Rows of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over the function's own range, `objdump -d -M intel` over the same range for
the encoding, and `XrefsTo` over the function. The **d2d** column is as in
[game-frontier.md](game-frontier.md). The row below, `FUN_0060b5f0`, is in
[src-nonzero-byte-index.md](src-nonzero-byte-index.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0060b640` | `mask_bit_index` | 316 bytes, `ECX` a list, `EDX` eight mask words and one stack word a destination, `RET 0x4`: lays the 256 bits of the mask out as 256 frame bytes through the `1 << n` table at `0x6ce268`, then over 256 passes a set bit stores the running count at that index of the destination and the index at the running count of the list; `+0x100` of each takes 0x100 and the count, and the frame cookie goes to `0x681a48` before the return. `XrefsTo 0x60b640` on 2026-12-13 lists one call, `0x60c849` in `FUN_0060bff0`. `tools/emu/mask_bit_index.py` runs it | not compared |

## `FUN_0060b640` (`mask_bit_index`)

316 bytes, `0x60b640..0x60b77c`, beginning `55 8b ec 81 ec 14 01 00 00 a1 e0
9d 74 00 33 c5 89 45 fc` and ending `5f 5e 33 cd 5b e8 d0 62 07 00 8b e5 5d
c2 04 00` (`objdump -s -j .text`, 2026-12-13):

```
0060b640  PUSH EBP
0060b641  MOV EBP,ESP
0060b643  SUB ESP,0x114
0060b649  MOV EAX,dword ptr [0x00749de0]   ; the stack cookie
0060b64e  XOR EAX,EBP
0060b650  MOV dword ptr [EBP + -0x4],EAX
0060b653  MOV EAX,dword ptr [EBP + 0x8]    ; the stack word: the destination
0060b656  PUSH EBX
0060b657  PUSH ESI
0060b658  PUSH EDI
0060b659  MOV dword ptr [EBP + 0xfffffef4],EAX
0060b65f  MOV EDI,EDX                      ; the mask
0060b661  XOR EDX,EDX
0060b663  MOV EAX,0x1
0060b668  LEA EBX,[EBP + 0xfffffefc]       ; the byte table, one below its first byte
0060b66e  SUB EBX,EAX
0060b670  MOV dword ptr [EBP + 0xfffffef0],ECX   ; the list
0060b676  MOV dword ptr [EBP + 0xfffffef8],EDX   ; the bit index, 0
0060b67c  LEA ESI,[EDX + 0x3]
0060b67f  LEA ECX,[EDX + 0x2]
0060b682  MOV dword ptr [EBP + 0xfffffeec],EBX   ; the table base
0060b688  MOV EBX,EDX                     ; the bit index
0060b68a  AND EDX,0x1f                    ; the bit inside its word
0060b68d  SAR EBX,0x5
0060b690  MOV EBX,dword ptr [EDI + EBX*0x4]      ; the mask word
0060b693  TEST dword ptr [EDX*0x4 + 0x6ce268],EBX ; 1 << (bit & 31)
0060b69a  MOV EBX,dword ptr [EBP + 0xfffffeec]
0060b6a0  SETNZ DL
0060b6a3  MOV byte ptr [EBX + EAX*0x1],DL        ; the bit as a byte
0060b6a6  MOV EDX,EAX                    ; the same shape for the next three bits
0060b6a8  SAR EDX,0x5
0060b6ab  MOV EDX,dword ptr [EDI + EDX*0x4]
0060b6ae  MOV EBX,EAX
0060b6b0  AND EBX,0x1f
0060b6b3  TEST dword ptr [EBX*0x4 + 0x6ce268],EDX
0060b6ba  MOV EBX,ECX
0060b6bc  SETNZ DL
0060b6bf  MOV byte ptr [EBP + EAX*0x1 + 0xfffffefc],DL
0060b6c6  MOV EDX,ECX                    ; and for the third bit
0060b6c8  SAR EDX,0x5
0060b6cb  MOV EDX,dword ptr [EDI + EDX*0x4]
0060b6ce  AND EBX,0x1f
0060b6d1  TEST dword ptr [EBX*0x4 + 0x6ce268],EDX
0060b6d8  MOV EBX,ESI
0060b6da  SETNZ DL
0060b6dd  MOV byte ptr [EBP + ECX*0x1 + 0xfffffefc],DL
0060b6e4  MOV EDX,ESI                    ; and for the fourth
0060b6e6  SAR EDX,0x5
0060b6e9  MOV EDX,dword ptr [EDI + EDX*0x4]
0060b6ec  AND EBX,0x1f
0060b6ef  TEST dword ptr [EDX*0x4 + 0x6ce268],EBX
0060b6f6  SETNZ DL
0060b6f9  MOV byte ptr [EBP + ESI*0x1 + 0xfffffefc],DL
0060b700  MOV EDX,dword ptr [EBP + 0xfffffef8]
0060b706  ADD EDX,0x4
0060b709  ADD EAX,0x4
0060b70c  ADD ECX,0x4
0060b70f  ADD ESI,0x4
0060b712  CMP EAX,0x101
0060b717  MOV dword ptr [EBP + 0xfffffef8],EDX
0060b71d  JL 0x0060b688
0060b723  MOV EDI,dword ptr [EBP + 0xfffffef4]   ; the destination
0060b729  MOV EBX,dword ptr [EBP + 0xfffffef0]   ; the list
0060b72f  LEA ESI,[EBP + 0xfffffefc]
0060b735  XOR EAX,EAX                       ; the index
0060b737  XOR ECX,ECX                       ; the count
0060b739  SUB ESI,EDI
0060b740  LEA EDX,[EAX + EDI*0x1]           ; the destination slot
0060b743  CMP byte ptr [ESI + EDX*0x1],0x0  ; the bit byte
0060b747  JZ 0x0060b751
0060b749  MOV byte ptr [EDX],CL             ; the count at that index
0060b74b  MOV byte ptr [ECX + EBX*0x1],AL   ; the index at that count
0060b74e  ADD ECX,0x1
0060b751  ADD EAX,0x1
0060b754  CMP EAX,0x100
0060b759  JL 0x0060b740
0060b75b  MOV dword ptr [EDI + 0x100],0x100
0060b765  MOV dword ptr [EBX + 0x100],ECX   ; the count
0060b76b  MOV ECX,dword ptr [EBP + -0x4]
0060b76e  POP EDI
0060b76f  POP ESI
0060b770  XOR ECX,EBP
0060b772  POP EBX
0060b773  CALL 0x00681a48                   ; __security_check_cookie
0060b778  MOV ESP,EBP
0060b77a  POP EBP
0060b77b  RET 0x4
```

Two halves share one frame. The first half walks the bit index in steps of
four and each group of four stores writes the outcome
of one bit test as a byte of the table at `[EBP-0x104]`. `LEA EBX,[EBP-0x104]`
followed by `SUB EBX,1` leaves the base one below the table, which is why the
first store of a group lands at `[EBX + EAX]` with `EAX` starting at 1 while
the other three address `[EBP-0x104]` directly with the running `EAX`, `ECX`
and `ESI`. The test is `TEST [EDX*4 + 0x6ce268], EBX`: the dword table at
`0x6ce268` holds `1 << n` (the init self-check of `FUN_00408ce0` requires it,
see [bit-ops.md](bit-ops.md)), so a group asks whether bit `n` of the mask at
`EDX` is set, splitting `n` into `n >> 5` for the word and `n & 31` for the bit
inside it. The loop ends when the running `EAX` reaches 0x101, so the frame
table holds one byte per bit of the 256 bit mask.

The second half is the compaction of
[`nonzero_byte_index`](src-nonzero-byte-index.md), over the frame table in place
of a caller supplied source: `SUB ESI,EDI` with `EDX = EDI + index` makes
`[ESI + EDX]` land on the frame table while the store lands on the
destination. A set bit writes the running count into the destination at that
index and the index into the list at the running count, the destination takes
0x100 at `+0x100` and the list takes the count. The `POP EDI`, `POP ESI` and
`POP EBX` run before the cookie check, so the `CALL` at `0x60b773` pushes its
return address into the slot the `EBX` push had freed, and `ECX` leaves the
entry holding the cookie that `0x681a48` compares with `0x749de0`.

`XrefsTo 0x60b640` on 2026-12-13 lists one reference, the unconditional call
at `0x60c849` in `FUN_0060bff0`. That call site passes `ECX = &[EBP-0x308]` as
the list, `EDX = &[EBP-0x394]` as the eight words it builds above the call and
`&[EBP-0x108]` as the destination.

The oracle is `tools/emu/mask_bit_index.py`:

```
cd tools/emu
.venv/bin/python mask_bit_index.py --exe "$D2_GAME_EXE" --count 60 --mutation-check
.venv/bin/python mask_bit_index.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

A case picks two buffers, one as the destination and one as the list, and a
mask of eight words of any density. The observables are the seven registers,
`ESP`, the 0x20 bytes at the entry `ESP`, the 0x130 bytes below it, the
destination, the list, the mask and the cookie global. The fixed cases walk a
mask with its 256 bits set, with none set, with the first bit, with the last bit,
with an alternating pattern, one carrying bits in two words and one with bits
scattered across the words; the mutants cover the group expansion, the bit
test, the pass count, the set test, the two stores, the count, the two `+0x100`
dwords, the four frame dwords, the cookie slot, the four saved slots, the stack
word, the mask, the `RET 0x4` and the seven registers. The two commands above
print the case and mutation totals.