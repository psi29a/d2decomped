# The view row tables

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly with the Ghidra `Disasm` script on 2026-12-05. The oracle is
`tools/emu/view_row_ramps.py`; it runs game.exe's own code with the allocator
hooked and compares the table the function writes with a model of that
disassembly:

```sh
cd tools/emu && .venv/bin/python view_row_ramps.py --exe /path/to/game.exe --mutation-check
```

The names are descriptive, chosen by the agent that traced them; game.exe has no
symbol for these functions.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00475b80` | `view_ramp_bytes` | Two arguments on the stack, cleaned by the callee (`RET 0x8`): the row count `[EBP+0x8]` and the column count `[EBP+0xc]`. It asks `0x517993` for `rows * rows * columns + 3` bytes, the size in `ECX` (`0x517993` is the VirtualAlloc wrapper: `PUSH 0x40`, `PUSH 0x3000`, `PUSH ECX`, `PUSH 0`, `CALL`, `RET`, so it pops nothing), and returns that pointer in `EAX`. A zero row count returns it without writing (`CMP ESI,0; JBE`). Otherwise the pointer receives `rows * rows * columns` bytes, the allocation less the 3: row `0..rows-1`, block `0..rows-1`, and in each block `columns` bytes taken from an accumulator that starts at `row << 16` and adds `(block - row) * 0x10000 / columns` — truncated towards zero — per byte, the byte being `(accumulator + (accumulator < 0 ? 0xffff : 0)) >> 16` as a byte. XrefsTo on 2026-12-05: three call sites, in `0x475df0`, which passes the row count `0x20` with the column counts `0x10`, `0x20` and `0x28` and stores the pointers in `DAT_007b9540`, `DAT_007b9544` and the slot after `DAT_007b954c`; `view_create` asserts `DAT_007b953c`, `DAT_007b9540` and `DAT_007b9544` (frontier-ring.md). The rows and the columns the oracle runs stay at 16 or below, so the accumulator stays non-negative for those arguments | no counterpart |
| `FUN_00475c40` | `view_ramp_dwords` | Two arguments on the stack, cleaned by the callee (`RET 0x8`): the row count `[EBP+0x8]` and the column count `[EBP+0xc]`. It asks `0x517993` for `rows * rows * (columns + 1) * 4` bytes, the size in `ECX`, and returns that pointer in `EAX`. A zero row count returns it without writing (`CMP EBX,0; JBE 0x475d13`, the epilogue that skips the `POP EDI` of the `PUSH EDI` at `0x475c78`). Otherwise the pointer receives `rows * rows * (columns + 1)` dwords, the allocation exactly: row `0..rows-1`, block `0..rows-1`, `columns` dwords of `0x7b5c10 + (byte << 8)` and then one more dword of the same block carrying that block's last byte. The accumulator starts at `row << 16` and adds `(block - row) * 0x10000 / columns`, truncated towards zero, once per step, the byte being `(accumulator + (accumulator < 0 ? 0xffff : 0)) >> 16` as a byte. The `MOV CL,[EBP+0xf]` at `0x475c75` reads the high byte of the column count and the first step of the block overwrites `CL` before the dword after the block reads it. XrefsTo on 2026-12-05: one call site, in `0x475df0`, which passes the row count `0x20` and the column count `8` and stores the pointer in `DAT_007b953c`, the slot `view_create` asserts | no counterpart |
| `FUN_00475df0` | `view_ramp_tables_init` | No argument and no register read: the five image dwords `DAT_007b953c`, `DAT_007b9540`, `DAT_007b9544`, `DAT_007b954c` and `DAT_007b9550` are each tested for 0 in that order, and the first one that is not 0 takes the internal-error path (`PUSH` the line `0xca`, `0xcb`, `0xcc`, `0xcd` or `0xce`, `CALL 0x408090`, `PUSH EAX`, `PUSH 0x6cc837`, `CALL 0x408a60`, `ADD ESP,0xc`, `PUSH -1`, `CALL 0x681e09`, which does not return). With the five at 0 the function copies the `0x3100` bytes of `0x81ea68` over `0x7b5c10` through `0x4fb1c0` (ECX the target), then calls `view_ramp_dwords(0x20, 8)`, `view_ramp_bytes(0x20, 0x10)`, `view_ramp_bytes(0x20, 0x20)`, `block_ptr_grid_build(0x20, 0x20)` and `view_ramp_bytes(0x20, 0x28)`, storing each pointer in the slot of the same position; `EAX` at the `RET` is the last pointer and the word at `0x7b9548` keeps its value. The one call site is `0x44f3dc` in `FUN_0044f360`, which frontier-ring.md ties to leaving the game. Verified view_ramp_tables_init.py | no counterpart |
| `FUN_004fb1c0` | `fixed_memcpy_3100` | Twenty bytes, no stack word of its own: `PUSH 0x3100`, `PUSH 0x81ea68`, `PUSH ECX`, `CALL 0x006829c0`, `ADD ESP,0xc` and `RET`. The callee is `memcpy` (game-functions.tsv), a cdecl function of three stack words, so the three pushes hand it the destination in `ECX`, the fixed source `0x81ea68` and the fixed length `0x3100`, and `ADD ESP,0xc` takes them back, leaving the bare `RET` to put `ESP` 4 bytes above the entry `ESP`. The destination is the only argument that varies. `XrefsTo 0x4fb1c0` on 2026-12-09 lists one `UNCONDITIONAL_CALL`, at `0x475e5d` in `FUN_00475df0`, which sets `MOV ECX,0x7b5c10` first: the copy lays the `0x3100` bytes of `0x81ea68` over `0x7b5c10`; `view_ramp_dwords` does not read that table, it stores `0x7b5c10 + (byte << 8)` in its rows, pointers into the table the copy fills. item-names.md reads `0x81ea68` as the table `FUN_004fb1e0` fills with 49 shift tables of 256 bytes, and `0x3100` is 49 * `0x100`. | no counterpart |

## The disassembly of `FUN_00475b80`

```text
00475b80  PUSH EBP                       ; PUSH
00475b81  MOV EBP,ESP                    ; MOV
00475b83  SUB ESP,0x18                   ; SUB
00475b86  PUSH EBX                       ; PUSH
00475b87  MOV EBX,dword ptr [EBP + 0xc]  ; MOV
00475b8a  PUSH ESI                       ; PUSH
00475b8b  MOV ESI,dword ptr [EBP + 0x8]  ; MOV
00475b8e  MOV ECX,ESI                    ; MOV
00475b90  IMUL ECX,ESI                   ; IMUL
00475b93  IMUL ECX,EBX                   ; IMUL
00475b96  PUSH EDI                       ; PUSH
00475b97  ADD ECX,0x3                    ; ADD
00475b9a  CALL 0x00517993                ; CALL
00475b9f  XOR ECX,ECX                    ; XOR
00475ba1  CMP ESI,ECX                    ; CMP
00475ba3  MOV dword ptr [EBP + -0x18],EAX ; MOV
00475ba6  MOV EDI,EAX                    ; MOV
00475ba8  MOV dword ptr [EBP + -0x8],ECX ; MOV
00475bab  JBE 0x00475c18                 ; JBE
00475bad  MOV dword ptr [EBP + -0xc],ECX ; MOV
00475bb0  JMP 0x00475bb5                 ; JMP
00475bb2  MOV ESI,dword ptr [EBP + 0x8]  ; MOV
00475bb5  MOV ECX,dword ptr [EBP + -0x8] ; MOV
00475bb8  MOV EAX,dword ptr [EBP + -0xc] ; MOV
00475bbb  SHL ECX,0x10                   ; SHL
00475bbe  MOV dword ptr [EBP + -0x14],ECX ; MOV
00475bc1  MOV dword ptr [EBP + -0x4],EAX ; MOV
00475bc4  MOV dword ptr [EBP + -0x10],ESI ; MOV
00475bc7  MOV EAX,dword ptr [EBP + -0x4] ; MOV
00475bca  CDQ                            ; CDQ
00475bcb  IDIV EBX                       ; IDIV
00475bcd  TEST EBX,EBX                   ; TEST
00475bcf  MOV ESI,EAX                    ; MOV
00475bd1  JBE 0x00475bf3                 ; JBE
00475bd3  MOV EAX,ECX                    ; MOV
00475bd5  CDQ                            ; CDQ
00475bd6  AND EDX,0xffff                 ; AND
00475bdc  ADD EAX,EDX                    ; ADD
00475bde  SAR EAX,0x10                   ; SAR
00475be1  MOV byte ptr [EDI],AL          ; MOV
00475be3  ADD EDI,0x1                    ; ADD
00475be6  ADD ECX,ESI                    ; ADD
00475be8  SUB EBX,0x1                    ; SUB
00475beb  JNZ 0x00475bd3                 ; JNZ
00475bed  MOV EBX,dword ptr [EBP + 0xc]  ; MOV
00475bf0  MOV ECX,dword ptr [EBP + -0x14] ; MOV
00475bf3  ADD dword ptr [EBP + -0x4],0x10000 ; ADD
00475bfa  SUB dword ptr [EBP + -0x10],0x1 ; SUB
00475bfe  JNZ 0x00475bc7                 ; JNZ
00475c00  MOV EAX,dword ptr [EBP + -0x8] ; MOV
00475c03  SUB dword ptr [EBP + -0xc],0x10000 ; SUB
00475c0a  ADD EAX,0x1                    ; ADD
00475c0d  CMP EAX,dword ptr [EBP + 0x8]  ; CMP
00475c10  MOV dword ptr [EBP + -0x8],EAX ; MOV
00475c13  JC 0x00475bb2                  ; JC
00475c15  MOV EAX,dword ptr [EBP + -0x18] ; MOV
00475c18  POP EDI                        ; POP
00475c19  POP ESI                        ; POP
00475c1a  POP EBX                        ; POP
00475c1b  MOV ESP,EBP                    ; MOV
00475c1d  POP EBP                        ; POP
00475c1e  RET 0x8                        ; RET
```

## The disassembly of `FUN_00475c40`, from the same run

```text
00475c40  PUSH EBP                       ; PUSH
00475c41  MOV EBP,ESP                    ; MOV
00475c43  SUB ESP,0x1c                   ; SUB
00475c46  MOV ECX,dword ptr [EBP + 0xc]  ; MOV
00475c49  ADD ECX,0x1                    ; ADD
00475c4c  PUSH EBX                       ; PUSH
00475c4d  MOV EBX,dword ptr [EBP + 0x8]  ; MOV
00475c50  IMUL ECX,EBX                   ; IMUL
00475c53  IMUL ECX,EBX                   ; IMUL
00475c56  ADD ECX,ECX                    ; ADD
00475c58  PUSH ESI                       ; PUSH
00475c59  ADD ECX,ECX                    ; ADD
00475c5b  CALL 0x00517993                ; CALL
00475c60  XOR ECX,ECX                    ; XOR
00475c62  CMP EBX,ECX                    ; CMP
00475c64  MOV dword ptr [EBP + -0x1c],EAX ; MOV
00475c67  MOV ESI,EAX                    ; MOV
00475c69  MOV dword ptr [EBP + -0x8],ECX ; MOV
00475c6c  JBE 0x00475d13                 ; JBE
00475c72  MOV dword ptr [EBP + -0xc],ECX ; MOV
00475c75  MOV CL,byte ptr [EBP + 0xf]    ; MOV
00475c78  PUSH EDI                       ; PUSH
00475c79  JMP 0x00475c83                 ; JMP
00475c80  MOV EBX,dword ptr [EBP + 0x8]  ; MOV
00475c83  MOV EDI,dword ptr [EBP + -0x8] ; MOV
00475c86  MOV EAX,dword ptr [EBP + -0xc] ; MOV
00475c89  SHL EDI,0x10                   ; SHL
00475c8c  MOV dword ptr [EBP + -0x18],EDI ; MOV
00475c8f  MOV dword ptr [EBP + -0x4],EAX ; MOV
00475c92  MOV dword ptr [EBP + -0x14],EBX ; MOV
00475c95  JMP 0x00475c9a                 ; JMP
00475c97  MOV EDI,dword ptr [EBP + -0x18] ; MOV
00475c9a  MOV EAX,dword ptr [EBP + -0x4] ; MOV
00475c9d  CDQ                            ; CDQ
00475c9e  IDIV dword ptr [EBP + 0xc]     ; IDIV
00475ca1  MOV EBX,EAX                    ; MOV
00475ca3  MOV EAX,dword ptr [EBP + 0xc]  ; MOV
00475ca6  TEST EAX,EAX                   ; TEST
00475ca8  JBE 0x00475cd9                 ; JBE
00475caa  MOV dword ptr [EBP + -0x10],EAX ; MOV
00475cad  LEA ECX,[ECX]                  ; LEA
00475cb0  MOV EAX,EDI                    ; MOV
00475cb2  CDQ                            ; CDQ
00475cb3  AND EDX,0xffff                 ; AND
00475cb9  ADD EAX,EDX                    ; ADD
00475cbb  MOV ECX,EAX                    ; MOV
00475cbd  SAR ECX,0x10                   ; SAR
00475cc0  MOVZX EDX,CL                   ; MOVZX
00475cc3  SHL EDX,0x8                    ; SHL
00475cc6  ADD EDX,0x7b5c10               ; ADD
00475ccc  MOV dword ptr [ESI],EDX        ; MOV
00475cce  ADD ESI,0x4                    ; ADD
00475cd1  ADD EDI,EBX                    ; ADD
00475cd3  SUB dword ptr [EBP + -0x10],0x1 ; SUB
00475cd7  JNZ 0x00475cb0                 ; JNZ
00475cd9  ADD dword ptr [EBP + -0x4],0x10000 ; ADD
00475ce0  MOVZX EAX,CL                   ; MOVZX
00475ce3  SHL EAX,0x8                    ; SHL
00475ce6  ADD EAX,0x7b5c10               ; ADD
00475ceb  MOV dword ptr [ESI],EAX        ; MOV
00475ced  ADD ESI,0x4                    ; ADD
00475cf0  SUB dword ptr [EBP + -0x14],0x1 ; SUB
00475cf4  JNZ 0x00475c97                 ; JNZ
00475cf6  MOV EAX,dword ptr [EBP + -0x8] ; MOV
00475cf9  SUB dword ptr [EBP + -0xc],0x10000 ; SUB
00475d00  ADD EAX,0x1                    ; ADD
00475d03  CMP EAX,dword ptr [EBP + 0x8]  ; CMP
00475d06  MOV dword ptr [EBP + -0x8],EAX ; MOV
00475d09  JC 0x00475c80                  ; JC
00475d0f  MOV EAX,dword ptr [EBP + -0x1c] ; MOV
00475d12  POP EDI                        ; POP
00475d13  POP ESI                        ; POP
00475d14  POP EBX                        ; POP
00475d15  MOV ESP,EBP                    ; MOV
00475d17  POP EBP                        ; POP
00475d18  RET 0x8                        ; RET
```

`0x517993` has no `names.tsv` row; it is cited by address. `0x475df0`, the
caller, is read below.


## The fixed copy at `FUN_004fb1c0`

20 bytes, `68003100006868ea810051e8f077180083c40cc3` (`DumpBytes 0x4fb1c0
0x4fb1e0 16`), then twelve `cc` bytes up to `0x4fb1e0`:

```text
004fb1c0  PUSH 0x3100                    ; 68 00 31 00 00
004fb1c5  PUSH 0x81ea68                  ; 68 68 ea 81 00
004fb1ca  PUSH ECX                       ; 51
004fb1cb  CALL 0x006829c0                ; e8 f0 77 18 00   (memcpy)
004fb1d0  ADD ESP,0xc                    ; 83 c4 0c
004fb1d3  RET                            ; c3
```

The oracle is `tools/emu/fixed_memcpy_3100.py`; it hooks `0x6829c0`, so it
claims the call the thunk makes rather than the copy itself:

```sh
cd tools/emu && .venv/bin/python fixed_memcpy_3100.py --exe /path/to/game.exe --mutation-check
```

It checks the executable hash, requires `EIP` at the return sentinel and the
`ESP` the `ADD ESP,0xc` and the `RET` leave, and compares the words and
registers `memcpy` is entered with, the return word and the three pushed words
under the entry `ESP`, the destination bytes the thunk leaves alone and the
seven registers with the model of the reading. `--mutation-check` plants one
defect at a time and the run names the count.

## The caller `FUN_00475df0`

`00475df0`..`00475ea8`, 185 bytes, read with `Disasm 0x475df0 0x475eb0` on
2026-12-15. It takes no stack word and no register: the plain `RET` leaves
`ESP` at the entry `ESP` + 4.

```text
00475df0  CMP dword ptr [0x007b953c],0x0        ; the first guard
00475df7  JZ 0x00475e18
00475df9  PUSH 0xca
00475dfe  CALL 0x00408090                       ; shared by the five guards
00475e03  PUSH EAX
00475e04  PUSH 0x6cc837
00475e09  CALL 0x00408a60
00475e0e  ADD ESP,0xc
00475e11  PUSH -0x1
00475e13  CALL 0x00681e09
00475e18  CMP dword ptr [0x007b9540],0x0        ; the second guard
00475e1f  JZ 0x00475e28
00475e21  PUSH 0xcb
00475e26  JMP 0x00475dfe
00475e28  CMP dword ptr [0x007b9544],0x0        ; the third guard
00475e2f  JZ 0x00475e38
00475e31  PUSH 0xcc
00475e36  JMP 0x00475dfe
00475e38  CMP dword ptr [0x007b954c],0x0        ; the fourth guard
00475e3f  JZ 0x00475e48
00475e41  PUSH 0xcd
00475e46  JMP 0x00475dfe
00475e48  CMP dword ptr [0x007b9550],0x0        ; the fifth guard
00475e4f  JZ 0x00475e58
00475e51  PUSH 0xce
00475e56  JMP 0x00475dfe
00475e58  MOV ECX,0x7b5c10
00475e5d  CALL 0x004fb1c0                       ; the 0x3100-byte copy
00475e62  PUSH 0x8
00475e64  PUSH 0x20
00475e66  CALL 0x00475c40                       ; view_ramp_dwords(0x20, 8)
00475e6b  PUSH 0x10
00475e6d  PUSH 0x20
00475e6f  MOV [0x007b953c],EAX
00475e74  CALL 0x00475b80                       ; view_ramp_bytes(0x20, 0x10)
00475e79  PUSH 0x20
00475e7b  PUSH 0x20
00475e7d  MOV [0x007b9540],EAX
00475e82  CALL 0x00475b80                       ; view_ramp_bytes(0x20, 0x20)
00475e87  PUSH 0x20
00475e89  PUSH 0x20
00475e8b  MOV [0x007b9544],EAX
00475e90  CALL 0x00475d30                       ; block_ptr_grid_build(0x20, 0x20)
00475e95  PUSH 0x28
00475e97  PUSH 0x20
00475e99  MOV [0x007b954c],EAX
00475e9e  CALL 0x00475b80                       ; view_ramp_bytes(0x20, 0x28)
00475ea3  MOV [0x007b9550],EAX
00475ea8  RET
```

The guards run in address order and the first non-zero one wins, so a run that
takes the internal-error path leaves the five slots as it found them. The word
at `0x7b9548` sits between the third and the fourth slot and the function
leaves it alone.

The oracle is `tools/emu/view_ramp_tables_init.py`; it hooks the copy and the
builders `view_ramp_dwords`, `view_ramp_bytes` and `block_ptr_grid_build` (the
caller invokes them five times), so it claims the calls the function makes
rather than the tables they build, and the internal-error trio, so a guard case ends where game.exe
ends it:

```sh
cd tools/emu && .venv/bin/python view_ramp_tables_init.py --exe /path/to/game.exe --mutation-check
```

It checks the executable hash, the call log with the arguments each callee is
entered with, the five slot words, the four image words around the slots, the
word at `0x7b9548`, the return value in `EAX`, the six registers and the `ESP`
the `RET` leaves. `--mutation-check` plants one defect at a time and the run
names the count.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00475ef0` | tables of rows*cols interpolation bytes/dwords for the software light blitters (0x7b953c..0x7b9550) and their free | draws through its own renderer (docs/design/rendering.md) |
