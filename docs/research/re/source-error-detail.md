# SOURCE: the error report whose detail is the frame buffer

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x41cfb0..0x41d00a` (35 instructions, Ghidra
`Disasm` script, 2026-12-04).  The oracle is
`tools/emu/error_detail_report.py`; it runs game.exe's own code with the three
callees hooked and compares the result with a model written from this
disassembly:

```sh
cd tools/emu && .venv/bin/python error_detail_report.py --exe /path/to/game.exe --mutation-check
```

In the image `FUN_0041cfb0` has no caller (XrefsTo: 0, 2026-12-04).  The name is
descriptive, chosen by the agent that traced it; game.exe has no symbol for it.
d2d has no counterpart.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041cfb0` | `error_detail_report` | cdecl, seven stack words (a1..a7 at `[EBP+0x8]`..`[EBP+0x20]`): a `0x404`-byte frame, the cookie `DAT_00749de0 ^ EBP` at `[EBP-0x4]`; `FUN_00682da1` (`0x682da1`, no names.tsv name) with the buffer `EBP-0x404`, a6 and the *address* `EBP+0x20`; then the error reporter `FUN_0041caf0` (source-module.md, "Stack 6: error code, source, line/kind, detail, allow-continue, exit code", `ret 0x18`) with (a1, a2, a3, the buffer, a4, a5); `__security_check_cookie` (`FUN_00681a48`, crt.md) with `ECX` = the cookie xorred back with `EBP`; returns that call's `EAX`. | no counterpart |

The callees, by what their own disassembly shows:

- `FUN_00682da1` (23 bytes, `0x682da1`, cited by address; no names.tsv name) is a
  forwarder: it pushes its third word, a zero, its first word and its second word
  and calls `FUN_00682d25` with (`a1`, `a2`, `0`, `a3`), then `ADD ESP,0x10` and
  a plain `RET` (`0x682db7`), so the caller cleans its three words.
- `FUN_0041caf0` is the error reporter of
  [source-module.md](source-module.md); its two exits are `RET 0x18` (`0x41cb2f`,
  `0x41cf9b`), which is why the `POP ESI` at `0x41d000` lands back on the saved
  `ESI`.
- `FUN_00681a48` is `__security_check_cookie`
  ([crt.md](crt.md)); its argument comes in `ECX`, not on the stack.

## The disassembly

```text
0041cfb0  PUSH EBP                       ; PUSH
0041cfb1  MOV EBP,ESP                    ; MOV
0041cfb3  SUB ESP,0x404                  ; SUB
0041cfb9  MOV EAX,[0x00749de0]           ; MOV
0041cfbe  XOR EAX,EBP                    ; XOR
0041cfc0  MOV dword ptr [EBP + -0x4],EAX ; MOV
0041cfc3  MOV ECX,dword ptr [EBP + 0x1c] ; MOV
0041cfc6  PUSH ESI                       ; PUSH
0041cfc7  MOV ESI,dword ptr [EBP + 0xc]  ; MOV
0041cfca  LEA EAX,[EBP + 0x20]           ; LEA
0041cfcd  PUSH EAX                       ; PUSH
0041cfce  PUSH ECX                       ; PUSH
0041cfcf  LEA EDX,[EBP + 0xfffffbfc]     ; LEA
0041cfd5  PUSH EDX                       ; PUSH
0041cfd6  CALL 0x00682da1                ; CALL
0041cfdb  MOV EAX,dword ptr [EBP + 0x18] ; MOV
0041cfde  MOV ECX,dword ptr [EBP + 0x14] ; MOV
0041cfe1  ADD ESP,0xc                    ; ADD
0041cfe4  PUSH EAX                       ; PUSH
0041cfe5  MOV EAX,dword ptr [EBP + 0x10] ; MOV
0041cfe8  PUSH ECX                       ; PUSH
0041cfe9  MOV ECX,dword ptr [EBP + 0x8]  ; MOV
0041cfec  LEA EDX,[EBP + 0xfffffbfc]     ; LEA
0041cff2  PUSH EDX                       ; PUSH
0041cff3  PUSH EAX                       ; PUSH
0041cff4  PUSH ESI                       ; PUSH
0041cff5  PUSH ECX                       ; PUSH
0041cff6  CALL 0x0041caf0                ; CALL
0041cffb  MOV ECX,dword ptr [EBP + -0x4] ; MOV
0041cffe  XOR ECX,EBP                    ; XOR
0041d000  POP ESI                        ; POP
0041d001  CALL 0x00681a48                ; CALL
0041d006  MOV ESP,EBP                    ; MOV
0041d008  POP EBP                        ; POP
0041d009  RET                            ; RET
```

The buffer is the frame's own `0x400` bytes below the cookie dword
(`EBP-0x404`..`EBP-0x5`); the pushes of the two calls go below it, from
`EBP-0x408` down.  The word at `[EBP-0x408]` ends up holding `0x41d006`, the
return address the `CALL FUN_00681a48` at `0x41d001` writes there.

## The oracle

`tools/emu/error_detail_report.py` hooks `0x682da1` (no stack popped),
`0x41caf0` (6 words popped) and `0x681a48` (none).  Each answers a fresh random
value per case; the value the cookie check answers is what the function returns.
A case checks the three hook events (the words, `ECX`, `EDX` and the first dword
of the buffer each callee receives), the returned `EAX`, `EIP == RET_MAGIC`, the
`ESP` the plain `RET` at `0x41d009` leaves (the entry `ESP + 4`: the seven words
stay for the caller), the restored `ESI`, and the memory: the `0x400` buffer
bytes keep their
pattern, `[EBP-0x408]` holds `0x41d006`, `[EBP]` holds the incoming `EBP`, the
cookie dword at `[EBP-0x4]` and the seven caller words are as they went in, and
`DAT_00749de0` itself is untouched.  `--mutation-check` plants defects, one `caught` line each (a
swapped formatter pair, the reporter's first word dropped, a detail pointer at
`EBP`, the address `EBP+0x20` taken as a value, the two calls exchanged, the
cookie not xorred back, three returned values, two `ESP` claims, a clobbered
`ESI`, two `[EBP-0x408]` claims, a written `[EBP]`, a zeroed cookie slot, a
written buffer and a written caller word) and requires each of them caught.
