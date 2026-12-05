# SOURCE: the SHA-1 wrapper `FUN_0041d370`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x41d370..0x41d3ae` (22 instructions, Ghidra
`Disasm` script, 2026-12-04).  The oracle is
`tools/emu/sha1_buffer_hash.py`; it runs game.exe's own code with the four
callees hooked and compares the result with a model written from this
disassembly:

```sh
cd tools/emu && .venv/bin/python sha1_buffer_hash.py --exe /path/to/game.exe --mutation-check
```

In the image `FUN_0041d370` has the one caller `FUN_0041d590` (XrefsTo: 1,
`0x41d5e1`, 2026-12-04).  That caller sets `ESI` = `[EBP-0xc]` at `0x41d5d8` and
holds `EDI` = `ESP` (from `0x41d5c7`) across the call, and the wrapper pushes
both registers as its callees' stack words without ever setting them: the two
buffer words arrive in registers, not on the stack.  The name is descriptive,
chosen by the agent that traced it; game.exe has no symbol for it.  d2d has no
counterpart.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d370` | `sha1_buffer_hash` | One stack word (a count), removed by the callee (`ret 0x4`): a `0x64`-byte frame, the cookie `DAT_00749de0 ^ EBP` at `[EBP-0x4]`, the context at `EBP-0x64`; `sha1_init(EBP-0x64)`; then `sha1_update(EBP-0x64, ESI, the word)` (the word pushed first, `ESI` on top) and `sha1_final(EBP-0x64, EDI)`; then `__security_check_cookie` (`FUN_00681a48`, crt.md) with `ECX` = the cookie xorred back with `EBP`; returns that call's `EAX`. `MOV ESP,EBP` discards the pushes, so the callees clean their own words. | no counterpart |

The callees, by what their own disassembly shows:

- `sha1_init` (`FUN_00425d90`, names.tsv): thiscall, ends `RET` at `0x425dc0`.
- `sha1_update` (`FUN_00425dd0`, names.tsv): thiscall, ends `RET 0x8` at
  `0x425e72`, so it pops its two words.
- `sha1_final` (`FUN_00425f00`, names.tsv): thiscall, ends `RET 0x4` at
  `0x425fd0`, so it pops the one word.
- `FUN_00681a48` is `__security_check_cookie` ([crt.md](crt.md)); its word comes
  in `ECX`, not on the stack.

## The disassembly

```text
0041d370  PUSH EBP                       ; PUSH
0041d371  MOV EBP,ESP                    ; MOV
0041d373  SUB ESP,0x64                   ; SUB
0041d376  MOV EAX,[0x00749de0]           ; MOV
0041d37b  XOR EAX,EBP                    ; XOR
0041d37d  MOV dword ptr [EBP + -0x4],EAX ; MOV
0041d380  LEA ECX,[EBP + -0x64]          ; LEA
0041d383  CALL 0x00425d90                ; CALL
0041d388  MOV EAX,dword ptr [EBP + 0x8]  ; MOV
0041d38b  PUSH EAX                       ; PUSH
0041d38c  PUSH ESI                       ; PUSH
0041d38d  LEA ECX,[EBP + -0x64]          ; LEA
0041d390  CALL 0x00425dd0                ; CALL
0041d395  PUSH EDI                       ; PUSH
0041d396  LEA ECX,[EBP + -0x64]          ; LEA
0041d399  CALL 0x00425f00                ; CALL
0041d39e  MOV ECX,dword ptr [EBP + -0x4] ; MOV
0041d3a1  XOR ECX,EBP                    ; XOR
0041d3a3  CALL 0x00681a48                ; CALL
0041d3a8  MOV ESP,EBP                    ; MOV
0041d3aa  POP EBP                        ; POP
0041d3ab  RET 0x4                        ; RET
```

The context is the frame's `0x60` bytes below the cookie dword
(`EBP-0x64`..`EBP-0x5`).  Below it the three calls leave their return addresses:
`0x41d395` at `[EBP-0x70]` (the `sha1_update` call), `0x41d39e` at `[EBP-0x6c]`
(the `sha1_final` call) and `0x41d3a8` at `[EBP-0x68]` (the cookie check); the
words the wrapper pushed (`ESI`, the count, `EDI`) are overwritten by those.

## The oracle

`tools/emu/sha1_buffer_hash.py` hooks `0x425d90` (no stack popped), `0x425dd0`
(2), `0x425f00` (1) and `0x681a48` (none), each answering a fresh random value
per case; the value the cookie check answers is what the function returns.  The
function has no branch, so the cases take the stack word's extremes (0, 1, 2,
0x7fffffff, 0x80000000, 0xffffffff) and then each register word's extremes before
the random ones.  A case checks the four hook events (the `this` pointer and the
stack words each callee receives), the returned `EAX`, `EIP == RET_MAGIC`, the
`ESP` the `RET 0x4` leaves (the entry `ESP + 8`), the restored `EBP`, `ESI`,
`EDI`, `EBX` and `EDX`, the `0x60` context bytes (they keep their pattern: the
callees are hooked), the three return addresses below the context and the
untouched dword under them, the saved-`EBP` slot, the cookie dword at
`[EBP-0x4]`, the caller's word and `DAT_00749de0`.  `--mutation-check` plants 25
defects (a context four bytes off, four word orders or zeroed words for the two
callees, the two hash calls exchanged, the cookie not xorred back, three returned
values, two `ESP` claims, four clobbered registers, a written context, a zeroed
cookie slot, a written `[entry ESP - 4]`, four leftover-word claims and a written
caller word) and requires each of them caught.
