# Bit-array helpers around `FUN_00410B10`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x410b70..0x410b8d` (12 instructions), `0x410b90..0x410c3a`
(68 instructions), `0x410c40..0x410cea` (68 instructions) and
`0x410cf0..0x410d80` (60 instructions) with the Ghidra
`Disasm` script, 2026-12-04.  `FUN_00410B10`'s own reading, its call sites and
its oracle were added on 2026-12-21 (the same `Disasm` script over
`0x410b10..0x410b2d`, 12 instructions, and `XrefsTo`).  These are the small
single-bit and byte-run helpers of the
`Disasm` script, 2026-12-04.  `FUN_00410B50`'s own reading, its call sites and
its oracle were added on 2026-12-21 (the same `Disasm` script over
`0x410b50..0x410b6d`, 12 instructions, and `XrefsTo`).  These are the small single-bit and byte-run helpers of the
`0x410b10..0x410cf0` block, next to the bit reader/writer documented in
`bit-buffer.md` (`0x410e40` upwards).  No source-file assert names the module
and game.exe has no symbol for any of them, so the names below are the ones the
tracing agent chose; `bits_set` and `bits_clear` are the rows already in
`names.tsv`.

```sh
cd tools/emu
.venv/bin/python bits_set.py --exe /path/to/game.exe --mutation-check
.venv/bin/python bits_clear.py --exe /path/to/game.exe --mutation-check
.venv/bin/python bits_toggle.py --exe /path/to/game.exe --mutation-check
.venv/bin/python bits_and_or.py --exe /path/to/game.exe --mutation-check
.venv/bin/python bits_not.py --exe /path/to/game.exe --mutation-check
```

d2d has no counterpart of the rows below (its bit stream port is
`d2d::net::d2gs::BitReader` / `BitWriter`, which is the `bit-buffer.md` family).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00410B10` | `bits_set` | ORs byte `arg1[n >> 3]` with `0x6ce268[n & 7]` (`names.tsv`).  Seven call sites in `FUN_00572360`, `FUN_00572420`, `FUN_0065C360`, `FUN_0065C4D0`, `FUN_006BD780` (`XrefsTo`, 2026-12-21, below) | no counterpart |
| `FUN_00410B50` | `bits_clear` | ANDs byte `arg1[n >> 3]` with `0x6ce2e8[n & 7]`, the complement table (`names.tsv`).  Callers `FUN_005724C0`, `FUN_0065C3A0`, `FUN_0065C3E0`, `FUN_0065C4D0`, `FUN_006BD780` (`game-calls.tsv`, 2026-12-04) | no counterpart |
| `FUN_00410B10` | `bits_set` | ORs byte `arg1[n >> 3]` with `0x6ce268[n & 7]` (`names.tsv`).  Callers `FUN_00572360`, `FUN_00572420`, `FUN_0065C360`, `FUN_0065C4D0`, `FUN_006BD780` (`game-calls.tsv`, 2026-12-04) | no counterpart |
| `FUN_00410B50` | `bits_clear` | ANDs byte `arg1[n >> 3]` with `0x6ce2e8[n & 7]`, the complement table (`names.tsv`).  Seven call sites in `FUN_005724C0`, `FUN_0065C3A0`, `FUN_0065C3E0`, `FUN_0065C4D0`, `FUN_006BD780` (`XrefsTo`, 2026-12-21, below) | no counterpart |
| `FUN_00410B70` | `bits_toggle` | Two stack arguments (byte address, index), removed by the callee (`ret 8`): XORs byte `address + (index >> 3)` with the table byte `0x6ce268[index & 7]`, returns that mask.  XrefsTo: 0 (2026-12-04) | no counterpart |
| `FUN_00410B90` | `bits_and` | Four stack arguments (first source, second source, destination, count), removed by the callee (`ret 0x10`): `dst[i] = a[i] AND b[i]` for `i < ceil(count / 8)`, the first `4 * trunc(ceil(count / 8) / 4)` bytes as dwords and the left bytes one by one; the fourth argument slot is overwritten with `trunc((count + 7) / 8)`.  XrefsTo: 0 (2026-12-04) | no counterpart |
| `FUN_00410C40` | `bits_or` | The twin of `bits_and` with OR for AND: the same 68 instructions at the same relative offsets, `dst[i] = a[i] OR b[i]` for `i < ceil(count / 8)`, the count slot overwritten with `trunc((count + 7) / 8)`; `ret 0x10`.  XrefsTo: 0 (2026-12-04) | no counterpart |
| `FUN_00410CF0` | `bits_not` | Three stack arguments (source, destination, count), removed by the callee (`ret 0xc`): `dst[i] = NOT src[i]` for `i < ceil(count / 8)`, the first `4 * trunc(ceil(count / 8) / 4)` bytes as dwords and the left bytes one by one; the count slot is overwritten with `4 * trunc(qw / 4)` only when the dword loop runs.  XrefsTo: 0 (2026-12-04) | no counterpart |

## The disassembly of `FUN_00410B10`

```text
00410b10  PUSH EBP
00410b11  MOV EBP,ESP
00410b13  MOV EAX,dword ptr [EBP + 0xc]
00410b16  MOV EDX,dword ptr [EBP + 0x8]
00410b19  MOV ECX,EAX
00410b1b  SAR ECX,0x3
00410b1e  AND EAX,0x7
00410b21  MOV AL,byte ptr [EAX*0x4 + 0x6ce268]
00410b28  ADD ECX,EDX
00410b2a  OR byte ptr [ECX],AL
00410b2c  POP EBP
00410b2d  RET 0x8
```

Two stack arguments, the same pair `bits_toggle` takes: `[EBP+0x8]` is the byte
address and `[EBP+0xc]` the index.  The index splits the same way — `SAR ECX,3`
gives the signed byte offset, which walks below the address for a negative index,
and `AND EAX,7` gives the bit — and the mask comes from the same dword table at
`0x6ce268` (`docs/research/re/runtime-support.md`: `FUN_00408ce0`'s init
self-check, line 0x576, requires `0x6ce268[i]` to be `1 << i`).  The one
difference from `bits_toggle` is the operation: `OR byte ptr [ECX],AL` at
`0x410b2a`, where `0x410b8a` XORs.  Against `bits_clear` (`0x410b50`) the
difference is that table plus AND, the complement bytes at `0x6ce2e8`.

So the bit is set and left set: a second call with the same index changes nothing,
which is what the callers below want.  EAX at the `ret` is the mask byte (the
upper bits came from `AND EAX,7` and `MOV AL,..` replaced the low one), and
`POP EBP; RET 8` leaves ESP 12 bytes above the entry ESP.  There is no guard on
the address: a null one writes at `[index >> 3]` and faults.

### Its call sites

`XrefsTo 00410B10`, 2026-12-21, lists seven sites in five functions:

| Caller | Sites | What it sets |
|---|---|---|
| `FUN_00572360` | `0x57239b`, `0x5723b2` | the player's NPC-introduction bit, `pcdata + 0x60 + difficulty * 4`, from the `{class, bit}` table at `0x732738` (count at `0x732734`) — the row's bit when the class is in it (`0x5723a5`), else bit 0 (`0x572393`).  `quests-act5.md:52` |
| `FUN_00572420` | `0x572449`, `0x57245e` | the same table, for a player's congratulations bit (`unit-sounds.md:640`); the row's bit at `0x572450`, else bit 0 at `0x572440` |
| `FUN_0065C360` | `0x65c393` | a quest flag, bit `q * 16 + b` of the difficulty's block (`quests.md:11`) |
| `FUN_0065C4D0` | `0x65c53f` | inside the loop that copies a difficulty's quest words on load (`rep movsd` at `0x65c50a`, `esi` from `0xe` to `0x2ae`): the word's own bit after two `bits_clear` calls and one `0x410b30` test (`quests.md:15`) |
| `FUN_006BD780` | `0x6bde88` | a `.txt` column's flag: the bit is set when the parsed value is nonzero, and cleared by `bits_clear` at `0x6bde9a` when it is zero (`components/txtbin/bin_table.cpp`) |

The two callers that take the table each have a site for the row's own bit and
one for the fallback bit 0, which is why five functions hold seven sites.

## The oracle of `FUN_00410B10`

`tools/emu/bits_set.py` runs game.exe's own code (a leaf: no hook) and compares
the runs with a Python model written from the disassembly above.  Each case
writes a 96-byte buffer with a 16-byte guard on either side, calls the function
with junk in ECX, EAX, EBX, ESI and EDI, and compares the three blocks, the
returned EAX, the ESP after the `ret` and EIP == `emu.RET_MAGIC`.  `nat` cases
pass the buffer itself so the byte touched is `buffer + (index >> 3)`, which
keeps the signed shift observable; `mid` cases move the pointer so a chosen slot
is written for any index, which lets `0x7fffffff`, `0x80000000` and
`0xffffffff` run inside the buffer.

The fixed cases list each of the eight bits once, the same index with its bit
already set and with it clear (what tells an OR from the XOR, the AND and the add
it could be read for), other bits of the target byte set (`0x55`, `0xaa`,
`0x7f`, `0xff`), the indices `-1`, `-8`, `-9`, `-127`, `-128` and `0x370`, the
first and last buffer slot, and both sides of each test.  `--mutation-check`
plants one defect at a time in the model — an XOR, AND, store or add for the OR,
the mask from `bits_clear`'s table or from the offset, the offset shifted by 2,
taken unsigned or moved by one or folded with the incoming ECX or EBX, the write
dropped, a second byte written, a guard block touched, three wrong return values,
the frame not popped, a plain `ret` — and each of them must be caught.

```sh
cd tools/emu && .venv/bin/python bits_set.py --mutation-check | grep -c '^caught'
## The disassembly of `FUN_00410B50`

```text
00410b50  PUSH EBP
00410b51  MOV EBP,ESP
00410b53  MOV EAX,dword ptr [EBP + 0xc]
00410b56  MOV EDX,dword ptr [EBP + 0x8]
00410b59  MOV ECX,EAX
00410b5b  SAR ECX,0x3
00410b5e  AND EAX,0x7
00410b61  MOV AL,byte ptr [EAX*0x4 + 0x6ce2e8]
00410b68  ADD ECX,EDX
00410b6a  AND byte ptr [ECX],AL
00410b6c  POP EBP
00410b6d  RET 0x8
```

The same pair of stack arguments as `bits_set` and `bits_toggle`, the same split
of the index (`SAR ECX,3` for the signed byte offset, `AND EAX,7` for the bit) and
the same `RET 8` frame.  Two things differ: the table at `0x6ce2e8` instead of
`0x6ce268`, whose low bytes are `0xFE, 0xFD, 0xFB, 0xF7, 0xEF, 0xDF, 0xBF` and
`0x7F` — the complements of `1 << i`, read out of the mapped exe by
`bits_clear.py` — and the operation, `AND byte ptr [ECX],AL` at `0x410b6a`.

So the bit is cleared and stays clear: a second call with the same index changes
nothing.  EAX at the `ret` is that mask byte, and the frame leaves ESP 12 bytes
above the entry ESP.  As in its twin there is no guard on the address; a null one
writes at `[index >> 3]` and faults.

### Its call sites

`XrefsTo 00410B50`, 2026-12-21, lists seven sites in five functions:

| Caller | Sites | What it clears |
|---|---|---|
| `FUN_005724C0` | `0x5724fc`, `0x572514` | the player's congratulations bit for a class, from the `{class, bit}` table at `0x732738` (count at `0x732734`): the row's bit at `0x572506`, else bit 0 at `0x5724f3`.  Reached from the C→S 0x4d handler (`unit-sounds.md:648`) |
| `FUN_0065C3A0` | `0x65c3d3` | one quest flag, at `(quest << 4) + the block argument`, after a null test that asserts line 0x34 (`quests.md:11`) |
| `FUN_0065C3E0` | `0x65c41b` | quest bits 2 to 11 of one word, in the loop `ESI = 2 .. 0xb` over `(quest << 4) + ESI`; the null test asserts line 0x3e (`quests.md:11`) |
| `FUN_0065C4D0` | `0x65c51a`, `0x65c523` | inside the load loop over the quest words (`ESI = 0xe`, by `0x10` while below `0x2ae`, after a `rep movsd` at `0x65c50a`): each pass clears bit `ESI - 1` then `ESI`, tests bit `ESI - 0xd` through `FUN_00410B30` and sets bit `ESI + 1` when it is nonzero (`quests.md:15`, `rules::quest_bits_loaded`) |
| `FUN_006BD780` | `0x6bde9a` | a `.txt` column's flag when the parsed value is zero; the nonzero branch sets it with `bits_set` at `0x6bde88` (`components/txtbin/bin_table.cpp`) |

## The oracle of `FUN_00410B50`

`tools/emu/bits_clear.py` runs game.exe's own code (a leaf: no hook) and compares
the runs with a Python model written from the disassembly above.  Each case
writes a 96-byte buffer with a 16-byte guard on either side, calls the function
with junk in ECX, EAX, EBX, ESI and EDI, and compares the three blocks, the
returned EAX, the ESP after the `ret` and EIP == `emu.RET_MAGIC`.  The two pointer
modes are the ones `bits_set.py` describes: `nat` keeps the index's own byte
offset so the signed shift stays observable, `mid` moves the pointer so a chosen
slot is written for any index.

The fixed cases list each of the eight bits once, with the bit the mask names set
and with it already clear (what tells an AND from the OR, the XOR and the store it
could be read for), other bits of that byte set (`0xff`, `0x55`, `0xaa`, `0xef`),
the indices `-1`, `-8`, `-9`, `-127`, `-128` and `0x370`, the first and last
buffer slot, and both sides of each test.  `--mutation-check` plants one defect at
a time in the model — an OR, XOR, store or add for the AND, `bits_set`'s mask
table, the mask from the offset, the table by word, the table read unscaled so it
gives `0xff` on odd bits, the offset shifted by 2, taken unsigned or moved by one
or folded with the incoming ECX or EBX, the write dropped, a second byte written,
a guard block touched, three wrong return values, the frame not popped, a plain
`ret` — and each of them must be caught.

```sh
cd tools/emu && .venv/bin/python bits_clear.py --mutation-check | grep -c '^caught'
```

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
`ret`, and EIP == `emu.RET_MAGIC`.  `--mutation-check` plants defects in the
model (the mask taken from `bits_clear`'s table or from the offset, the offset
shifted by 2, taken unsigned, moved by one, folded with the incoming ECX or EBX,
OR/AND/store/add instead of XOR, the write dropped, a second byte written, a
guard block touched, three wrong return values, the frame not popped, a plain
`ret`) and each of them must be caught. The number of defects is not kept
here: run `.venv/bin/python bits_toggle.py --exe /path/to/game.exe --mutation-check | grep -c '^caught'`.

## The disassembly of `FUN_00410B90`

```text
00410b90  PUSH EBP
00410b91  MOV EBP,ESP
00410b93  PUSH ECX
00410b94  MOV EAX,dword ptr [EBP + 0x14]
00410b97  ADD EAX,0x7
00410b9a  CDQ
00410b9b  AND EDX,0x7
00410b9e  ADD EAX,EDX
00410ba0  MOV ECX,EAX
00410ba2  SAR ECX,0x3
00410ba5  MOV EAX,ECX
00410ba7  CDQ
00410ba8  AND EDX,0x3
00410bab  ADD EAX,EDX
00410bad  MOV EDX,dword ptr [EBP + 0xc]
00410bb0  SAR EAX,0x2
00410bb3  PUSH EBX
00410bb4  MOV EBX,dword ptr [EBP + 0x8]
00410bb7  ADD EAX,EAX
00410bb9  PUSH ESI
00410bba  ADD EAX,EAX
00410bbc  XOR ESI,ESI
00410bbe  TEST EAX,EAX
00410bc0  PUSH EDI
00410bc1  MOV EDI,dword ptr [EBP + 0x10]
00410bc4  MOV dword ptr [EBP + 0x14],ECX
00410bc7  JLE 0x00410c02
00410bc9  LEA ECX,[EAX + -0x1]
00410bcc  SUB EBX,EDX
00410bce  SHR ECX,0x2
00410bd1  SUB EDI,EDX
00410bd3  ADD ECX,0x1
00410bd6  MOV dword ptr [EBP + -0x4],EBX
00410bd9  LEA ESI,[ECX*0x4 + 0x0]
00410be0  JMP 0x00410be5
00410be2  MOV EBX,dword ptr [EBP + -0x4]
00410be5  MOV EBX,dword ptr [EBX + EDX*0x1]
00410be8  AND EBX,dword ptr [EDX]
00410bea  ADD EDX,0x4
00410bed  SUB ECX,0x1
00410bf0  MOV dword ptr [EDI + EDX*0x1 + -0x4],EBX
00410bf4  JNZ 0x00410be2
00410bf6  MOV ECX,dword ptr [EBP + 0x14]
00410bf9  MOV EDI,dword ptr [EBP + 0x10]
00410bfc  MOV EDX,dword ptr [EBP + 0xc]
00410bff  MOV EBX,dword ptr [EBP + 0x8]
00410c02  SUB ECX,EAX
00410c04  SUB ECX,0x1
00410c07  JZ 0x00410c2b
00410c09  SUB ECX,0x1
00410c0c  JZ 0x00410c1f
00410c0e  SUB ECX,0x1
00410c11  JNZ 0x00410c34
00410c13  MOV AL,byte ptr [ESI + EBX*0x1 + 0x2]
00410c17  AND AL,byte ptr [ESI + EDX*0x1 + 0x2]
00410c1b  MOV byte ptr [ESI + EDI*0x1 + 0x2],AL
00410c1f  MOV CL,byte ptr [ESI + EBX*0x1 + 0x1]
00410c23  AND CL,byte ptr [ESI + EDX*0x1 + 0x1]
00410c27  MOV byte ptr [ESI + EDI*0x1 + 0x1],CL
00410c2b  MOV AL,byte ptr [ESI + EBX*0x1]
00410c2e  AND AL,byte ptr [ESI + EDX*0x1]
00410c31  MOV byte ptr [ESI + EDI*0x1],AL
00410c34  POP EDI
00410c35  POP ESI
00410c36  POP EBX
00410c37  MOV ESP,EBP
00410c39  POP EBP
00410c3a  RET 0x10
```

The four stack arguments are `a` (`[EBP+8]`, into EBX), `b` (`[EBP+0xc]`, into
EDX), the destination `dst` (`[EBP+0x10]`, into EDI) and the count (`[EBP+0x14]`).
`PUSH ECX` saves the incoming ECX, which is read nowhere; the slot it lands in,
`[EBP-4]`, later holds the difference `a - b`.

The count is turned into two numbers with the MSVC signed-division pattern
(`CDQ` / `AND` / `ADD` / `SAR`, which divides towards zero):

```text
qw  = trunc((count + 7) / 8)      # ADD EAX,7 then SAR ECX,3   (0x410b94..0x410ba2)
dw  = trunc(qw / 4)               # CDQ/AND 3/ADD/SAR EAX,2    (0x410ba5..0x410bb0)
4*dw = the bytes the dword loop covers                              (0x410bb7..0x410bba)
```

`MOV dword ptr [EBP+0x14],ECX` (`0x410bc4`) runs on the way out of that
prologue and overwrites the caller's count argument with `qw`.

`TEST EAX,EAX; JLE 0x410c02` skips the dword loop when `4*dw` is not positive.
The loop sets EBX to `a - b`, EDI to `dst - b` and ESI to `4*dw`, then repeats
`MOV EBX,[EBX+EDX]` / `AND EBX,[EDX]` / `ADD EDX,4` / `SUB ECX,1` /
`MOV [EDI+EDX-4],EBX`: with EDX starting at `b` that reads the dword at `a + 4i`
and the dword at `b + 4i` and stores their AND at `dst + 4i`, `i` below `dw`.

The tail then reloads `qw`, `dst`, `b` and `a` (`0x410bf6..0x410bff`) and
switches on `rem = qw - 4*dw` (`0x410c02..0x410c11`): `rem` 1 runs the triple at
`ESI+0`, `rem` 2 the triples at `ESI+1` and `ESI+0`, `rem` 3 the triples at
`ESI+2`, `ESI+1` and `ESI+0`, and any other value (`rem` 0 and the negative
remainders a negative `qw` gives) goes straight to the epilogue.  Each triple is
`MOV AL,[ESI+EBX+k]` / `AND AL,[ESI+EDX+k]` / `MOV [ESI+EDI+k],AL`, the same
AND of the two sources into the destination, one byte at a time.

So `dst[i] = a[i] AND b[i]` for `i < qw`, and `qw = ceil(count / 8)` when
`count >= 0`; a negative `qw` writes nothing (`4*dw <= 0` and `rem <= 0`).
Neither source is written.  EAX at the `ret` is `4*dw` with its low byte replaced
by the byte stored at offset `4*dw` when the tail ran, and plain `4*dw` when it
did not; `POP` the three registers, `MOV ESP,EBP`, `POP EBP`, `RET 0x10` leave
ESP 20 bytes above the entry ESP.

## The twin `FUN_00410C40`

`0x410c40..0x410cea` is the same body as `FUN_00410B90` shifted by `0xb0`.
Comparing the two listings instruction by instruction (both 68 lines, same order)
leaves ten differences: six branch targets that differ by exactly that `0xb0`
(`0x410bc7`/`0x410c77`, `0x410be0`/`0x410c90`, `0x410bf4`/`0x410ca4`,
`0x410c07`/`0x410cb7`, `0x410c0c`/`0x410cbc`, `0x410c11`/`0x410cc1`) and four
operations, AND becoming OR:

```text
00410be8  AND EBX,dword ptr [EDX]                     00410c98  OR EBX,dword ptr [EDX]
00410c17  AND AL,byte ptr [ESI + EDX*0x1 + 0x2]       00410cc7  OR AL,byte ptr [ESI + EDX*0x1 + 0x2]
00410c23  AND CL,byte ptr [ESI + EDX*0x1 + 0x1]       00410cd3  OR CL,byte ptr [ESI + EDX*0x1 + 0x1]
00410c2e  AND AL,byte ptr [ESI + EDX*0x1]             00410cde  OR AL,byte ptr [ESI + EDX*0x1]
```

Everything else in the reading above carries over: the same `qw` and `dw`, the
same store of `qw` into `[EBP+0x14]`, the same `JLE`, the same remainder switch
and the same EAX at the `ret`.  `FUN_00410C40` therefore ORs the run instead of
ANDing it: `dst[i] = a[i] OR b[i]` for `i < ceil(count / 8)`.

## The oracle

`tools/emu/bits_and_or.py` runs game.exe's own code (both are leaves: no hook),
the same cases against each of the two functions, and compares the runs with a
Python model written from the disassembly above.  Each case
fills three 512-byte buffers from a fill byte, puts a 16-byte guard after the
destination and a 32-byte block above the four arguments, calls the function with
junk in ECX, EAX, EBX, ESI and EDI, and compares the three buffers, the guard,
the three pointer slots (which must still hold the pointers), the count slot, the
block above the arguments, the returned EAX, the ESP after the `ret` and
EIP == `emu.RET_MAGIC`.

The fixed cases list the counts `0, 1, 8, 9, 16, 17, 24, 25, 32, 33, 40, 41, 48,
49, 56, 57, 64, 65, 1025, 4096` — both sides of the `JLE` (24 vs 25), of each
remainder arm (32/33, 40/41, 48/49, 56/57) and the whole buffer (4096) — and the
counts whose `count + 7` is negative or wraps (`-1, -8, -9, -33, -40,
0x7ffffff9, 0x80000000, 0x7fffffff`), which write nothing.  The count stays
within 4096 bits: a bigger positive count makes `qw` run past the buffers and
past the mapped heap.  `--mutation-check` plants 23 defects in the model (the
twin's OR instead of AND, the wrong `+7`, floor instead of trunc, the wrong
shift, the count taken unsigned, the dword loop dropped or floored, the tail
dropped, moved by one or made four bytes, the first source read one byte late,
the destination replaced by the first argument, three wrong return values, the
count slot left, given `dw` or given the byte count, a guard written, a pointer
slot written, the caller's frame written, the frame not popped, a plain `ret`)
and each of them is caught in both functions (46 `caught` lines).

## The disassembly of `FUN_00410CF0`

```text
00410cf0  PUSH EBP
00410cf1  MOV EBP,ESP
00410cf3  MOV EAX,dword ptr [EBP + 0x10]
00410cf6  ADD EAX,0x7
00410cf9  CDQ
00410cfa  AND EDX,0x7
00410cfd  ADD EAX,EDX
00410cff  PUSH ESI
00410d00  MOV ESI,EAX
00410d02  SAR ESI,0x3
00410d05  MOV EAX,ESI
00410d07  CDQ
00410d08  AND EDX,0x3
00410d0b  ADD EAX,EDX
00410d0d  MOV EDX,dword ptr [EBP + 0xc]
00410d10  SAR EAX,0x2
00410d13  ADD EAX,EAX
00410d15  ADD EAX,EAX
00410d17  XOR ECX,ECX
00410d19  TEST EAX,EAX
00410d1b  PUSH EDI
00410d1c  MOV EDI,dword ptr [EBP + 0x8]
00410d1f  JLE 0x00410d50
00410d21  LEA ECX,[EAX + -0x1]
00410d24  SHR ECX,0x2
00410d27  SUB EDI,EDX
00410d29  ADD ECX,0x1
00410d2c  PUSH EBX
00410d2d  LEA EBX,[ECX*0x4 + 0x0]
00410d34  MOV dword ptr [EBP + 0x10],EBX
00410d37  MOV EBX,dword ptr [EDI + EDX*0x1]
00410d3a  NOT EBX
00410d3c  MOV dword ptr [EDX],EBX
00410d3e  ADD EDX,0x4
00410d41  SUB ECX,0x1
00410d44  JNZ 0x00410d37
00410d46  MOV EDX,dword ptr [EBP + 0xc]
00410d49  MOV EDI,dword ptr [EBP + 0x8]
00410d4c  MOV ECX,dword ptr [EBP + 0x10]
00410d4f  POP EBX
00410d50  SUB ESI,EAX
00410d52  SUB ESI,0x1
00410d55  JZ 0x00410d75
00410d57  SUB ESI,0x1
00410d5a  JZ 0x00410d6b
00410d5c  SUB ESI,0x1
00410d5f  JNZ 0x00410d7d
00410d61  MOV AL,byte ptr [ECX + EDI*0x1 + 0x2]
00410d65  NOT AL
00410d67  MOV byte ptr [ECX + EDX*0x1 + 0x2],AL
00410d6b  MOV AL,byte ptr [ECX + EDI*0x1 + 0x1]
00410d6f  NOT AL
00410d71  MOV byte ptr [ECX + EDX*0x1 + 0x1],AL
00410d75  MOV AL,byte ptr [ECX + EDI*0x1]
00410d78  NOT AL
00410d7a  MOV byte ptr [ECX + EDX*0x1],AL
00410d7d  POP EDI
00410d7e  POP ESI
00410d7f  POP EBP
00410d80  RET 0xc
```

The three stack arguments are the source `src` (`[EBP+8]`, into EDI), the
destination `dst` (`[EBP+0xc]`, into EDX) and the count (`[EBP+0x10]`).  This is
the complement of the `bits_and` family: the same `qw = trunc((count + 7) / 8)`
and `dw = trunc(qw / 4)` split with the MSVC signed-division pattern, the same
`TEST`/`JLE` on `4*dw` and the same remainder switch on `rem = qw - 4*dw`
(1 runs the byte at `+0`, 2 the bytes at `+1` and `+0`, 3 the bytes at `+2`,
`+1` and `+0`, anything else — `rem` 0 and the negative remainders a negative
`qw` gives — goes straight to the epilogue), but with `NOT` and a single source.

Two differences from `bits_and` / `bits_or` are worth noting.  `PUSH EBX`
(`0x410d2c`) and its `POP EBX` (`0x410d4f`) sit inside the dword-loop path, so
the frame is one dword shallower when `4*dw <= 0` and the `JLE` skips it; both
paths still end at `POP EDI; POP ESI; POP EBP; RET 0xc`.  And the count slot is
overwritten only by the loop path: `MOV dword ptr [EBP+0x10],EBX` (`0x410d34`)
stores `4 * dw` there, while a case that skips the loop leaves the caller's
count in `[EBP+0x10]` (`bits_and` stores `qw` unconditionally).

So `dst[i] = NOT src[i]` for `i < qw`, that is over `ceil(count / 8)` bytes when
`count >= 0`; a negative `qw` writes nothing.  The source is not written.  EAX
at the `ret` is `4*dw` with its low byte replaced by `NOT src[4*dw]` when the
tail ran (the `k = 0` byte is the last one stored, into AL), and plain `4*dw`
otherwise.  `RET 0xc` leaves ESP 16 bytes above the entry ESP.

## The oracle of `FUN_00410CF0`

`tools/emu/bits_not.py` runs game.exe's own code (a leaf: no hook), and
compares the runs with a Python model written from the disassembly above.  Each
case fills the two 512-byte buffers from fill bytes, puts a 16-byte guard after
the destination and a 32-byte block above the three arguments, calls the
function with junk in ECX, EAX, EBX, ESI and EDI, and compares the two buffers,
the guard, the two pointer slots (which must still hold the pointers), the count
slot, the block above the arguments, the returned EAX, the junk values EBX, ESI
and EDI leave with, the ESP after the `ret` and EIP == `emu.RET_MAGIC`.

The fixed cases list the counts `0, 1, 8, 9, 16, 17, 24, 25, 32, 33, 40, 41, 48,
49, 56, 57, 64, 65, 1025, 4096` — both sides of the `JLE` (24 vs 25, the first
count whose dword loop runs and overwrites the count slot), of each remainder
arm (32/33, 40/41, 48/49, 56/57) and the whole buffer (4096) — and the counts
whose `count + 7` is negative or wraps (`-1, -8, -9, -33, -40, 0x7ffffff9,
0x80000000, 0x7fffffff`), which write nothing.  `--mutation-check` plants 28
defects in the model (the wrong `+7`, floor instead of trunc, the wrong shift,
the count taken unsigned, the dword loop floored, dropped or stored one dword
off, the tail dropped, moved by one, made four bytes or missing its `k = 0`
byte, the source read one byte late, `NEG` instead of `NOT`, the `NOT` dropped,
the destination replaced by the source, four wrong return values, the count slot
left, given `qw` or given `dw`, the `bits_and` unconditional store, a guard
written, a pointer slot written, the caller's frame written, the frame not
popped, a plain `ret`) and each of them is caught.
