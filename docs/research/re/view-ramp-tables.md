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

`0x517993` has no `names.tsv` row; it is cited by address. `0x475df0`, the
caller, has none either.
