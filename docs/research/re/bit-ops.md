# Bit-array helpers around `FUN_00410B10`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x410b70..0x410b8d` (12 instructions, Ghidra `Disasm`
script, 2026-12-04).  These are the small single-bit and byte-run helpers of the
`0x410b10..0x410cf0` block, next to the bit reader/writer documented in
`bit-buffer.md` (`0x410e40` upwards).  No source-file assert names the module
and game.exe has no symbol for any of them, so the names below are the ones the
tracing agent chose; `bits_set` and `bits_clear` are the rows already in
`names.tsv`.

```sh
cd tools/emu && .venv/bin/python bits_toggle.py --exe /path/to/game.exe --mutation-check
```

d2d has no counterpart of the rows below (its bit stream port is
`d2d::net::d2gs::BitReader` / `BitWriter`, which is the `bit-buffer.md` family).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00410B10` | `bits_set` | ORs byte `arg1[n >> 3]` with `0x6ce268[n & 7]` (`names.tsv`).  Callers `FUN_00572360`, `FUN_00572420`, `FUN_0065C360`, `FUN_0065C4D0`, `FUN_006BD780` (`game-calls.tsv`, 2026-12-04) | no counterpart |
| `FUN_00410B50` | `bits_clear` | ANDs byte `arg1[n >> 3]` with `0x6ce2e8[n & 7]`, the complement table (`names.tsv`).  Callers `FUN_005724C0`, `FUN_0065C3A0`, `FUN_0065C3E0`, `FUN_0065C4D0`, `FUN_006BD780` (`game-calls.tsv`, 2026-12-04) | no counterpart |
| `FUN_00410B70` | `bits_toggle` | cdecl, two stack arguments (byte address, index): XORs byte `address + (index >> 3)` with the table byte `0x6ce268[index & 7]`, returns that mask, `ret 8`.  XrefsTo: 0 (2026-12-04) | no counterpart |

## The disassembly of `FUN_00410B70`

```text
00410b70  PUSH EBP
00410b71  MOV EBP,ESP
00410b73  MOV EAX,dword ptr [EBP + 0xc]
00410b76  MOV EDX,dword ptr [EBP + 0x8]
00410b79  MOV ECX,EAX
00410b7b  SAR ECX,0x3
00410b7e  AND EAX,0x7
00410b81  MOV AL,byte ptr [EAX*0x4 + 0x6ce268]
00410b88  ADD ECX,EDX
00410b8a  XOR byte ptr [ECX],AL
00410b8c  POP EBP
00410b8d  RET 0x8
```

`[EBP+0x8]` is the byte address and `[EBP+0xc]` the index.  The index is split
in two: `SAR ECX,3` gives the byte offset (an arithmetic shift, so a negative
index walks below the address: `-1` names byte `-1` with mask `0x80`) and
`AND EAX,7` gives the bit.  `MOV AL,byte ptr [EAX*4 + 0x6ce268]` reads the low
byte of the dword `0x6ce268 + 4 * (index & 7)`; that table holds the dwords
`1, 2, 4, 8, 0x10, 0x20, 0x40, 0x80` (`docs/research/re/runtime-support.md`:
the init self-check of `FUN_00408ce0` requires `0x6ce268[i]` to be `1 << i`,
line `0x576`), so the mask is `1 << (index & 7)`.  `ADD ECX,EDX` then
`XOR byte ptr [ECX],AL` toggles that bit in place — unlike `bits_set` (OR) and
`bits_clear` (AND with the complement table at `0x6ce2e8`), which leave the
other bits of the byte alone as well; a toggle flips the bit it names.

EAX at the `ret` is the mask byte that was XORed (`AND EAX,7` cleared its upper
bits and `MOV AL,..` replaced the low one), so the function does return a value
even though no caller was found.  `POP EBP; RET 8` drops the two arguments and
leaves ESP 12 bytes above the entry ESP.

## The oracle

`tools/emu/bits_toggle.py` runs game.exe's own code (the function calls nothing,
so no hook is installed) and compares it with a Python model written from the
disassembly above.  Each case writes a 96-byte buffer with a 16-byte guard block
on either side, and calls the function with junk in ECX, EAX, EBX, ESI and EDI:

* `nat` cases pass the buffer itself as the address, so the byte touched is
  `buffer + (index >> 3)`; such a case keeps that offset inside the span the two
  guards cover (`[-0x10, 0x70)`), which makes the signed shift and the mask
  index observable.  The fixed cases list indices `0..7`, `8`, `0x10`, `0x20`,
  `0xc0`, `-1`, `-8`, `-9`, `-127`, `-128` and `0x370`.
* `mid` cases move the address so the write lands in a chosen buffer slot for
  any index, which lets the extremes `0x7fffffff`, `0x80000000` and
  `0xffffffff` run with the write inside the buffer.

Compared per case: the three memory blocks, the returned EAX, the ESP after the
`ret`, and EIP == `emu.RET_MAGIC`.  `--mutation-check` plants 20 defects in the
model (the mask taken from `bits_clear`'s table or from the offset, the offset
shifted by 2, taken unsigned, moved by one, folded with the incoming ECX or EBX,
OR/AND/store/add instead of XOR, the write dropped, a second byte written, a
guard block touched, three wrong return values, the frame not popped, a plain
`ret`) and each of them is caught.
