# SOURCE clamped buffer reads — two cursor layouts

Trace date: 2026-12-04. Two `SOURCE/?` helpers (`build/gaps/functions.tsv`) that
copy bytes out of an internal buffer into a caller-supplied destination and
advance a cursor, clamped to the buffer's limit. Read from the local Ghidra
disassembly (`tools/ghidra/scripts/Disasm`, 0x41dec0..0x41def3, 26
instructions) and checked against game.exe 1.14d, SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`. The
persistent oracle is `tools/emu/buffer_consume_clamped.py`:

```sh
cd tools/emu && .venv/bin/python buffer_consume_clamped.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041dec0` | `buffer_consume_cursor_0x10` | a1 = destination, a2 = pointer to the requested count, a3 = the buffer object with base at `+0xc`, cursor at `+0x10` and limit at `+0x14` (`RET`, no stack cleanup): `EDI = *a2`, `remaining = limit - cursor` (u32 wrap), `copied = min(EDI, remaining)` by the unsigned `CMP EDI, EAX` / `JC keep` / `MOV EDI, EAX`; `storm_mem_copy_memcpy` `FUN_0041d2a0` (`RET 0xc`) is called with `dst = a1`, `src = base + cursor`, `size = copied`; then `[a3+0x10] += copied` and the function returns `copied` in EAX. XrefsTo: no direct call, two DATA references (2026-12-04) | no counterpart |

The disassembly is `PUSH EBP; MOV EBP,ESP; MOV EDX,[EBP+0xc]; PUSH ESI;
MOV ESI,[EBP+0x10]; MOV ECX,[ESI+0x10]; MOV EAX,[ESI+0x14]; PUSH EDI;
MOV EDI,[EDX]; SUB EAX,ECX; CMP EDI,EAX; JC keep; MOV EDI,EAX; keep: MOV
EAX,[ESI+0xc]; PUSH EDI; ADD EAX,ECX; MOV ECX,[EBP+0x8]; PUSH EAX; PUSH ECX;
CALL FUN_0041d2a0; ADD [ESI+0x10],EDI; MOV EAX,EDI; POP EDI; POP ESI; POP EBP;
RET`. The clamp is the unsigned minimum of the requested count and the remaining
space, so the two arms meet at equality: a request equal to `remaining` takes
the `MOV EDI, EAX` arm and stores the same value. The copy call is made on both
arms, including when `copied` is 0. The value `FUN_0041d2a0` returns in EAX is
dropped by `MOV EAX,EDI`, so the returned count is the clamped request and not
the copy result. A cursor above the limit wraps `remaining` to a large unsigned
value, and `[a3+0x10] += copied` wraps as well.

`FUN_0041dec0` has no direct caller in the image: XrefsTo lists the DATA
reference at `0x41dfc7` in `FUN_0041df40` and the one at `0x41e03f` in
`FUN_0041e000` (2026-12-04). In `FUN_0041df40` the address is pushed as a dword
together with `0x41df00` and three `LEA` frame pointers, and the six words go to
`FUN_006b0870` at `0x41dfcc`, so both addresses travel as function pointers
rather than being called here.

The oracle hooks `storm_mem_copy_memcpy` (`nstack` 3 for its `RET 0xc`) and
does not simulate it: the hook answers a fresh random value per case and copies
nothing, so the model propagates only the words the caller passes. Observables:
the copy event (`dst`, `src`, `size`, ESP), the returned EAX, the ESP after the
`ret`, the eight dwords of the object block (only `+0x10` changes), the
requested-count word, and two sentinels — the destination buffer (the hooked
callee copies nothing) and the source buffer. `EIP` must be at the return
sentinel. The fixed cases put a request on both sides of `remaining`, equal to
it, zero against a zero `remaining`, and three cursor/limit pairs where
`limit - cursor` wraps.
## FUN_0041df00 — the fill side of the pair

Same oracle, same `storm_mem_copy_memcpy` hook. The second function reads the
same three words a1..a3 but different object offsets and pushes the copy words
the other way round.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041df00` | `buffer_fill_cursor_0x04` | a1 = the caller's buffer, a2 = a pointer to the requested count, a3 = the buffer object with base at `+0x0`, cursor at `+0x4` and limit at `+0x8` (`RET`, no stack cleanup): `EDI = *a2`, `remaining = limit - cursor` (u32 wrap), `copied = min(EDI, remaining)` by the same unsigned `CMP EDI, EAX` / `JC keep` / `MOV EDI, EAX`; `storm_mem_copy_memcpy` `FUN_0041d2a0` (`RET 0xc`) is called with `dst = base + cursor`, `src = a1`, `size = copied` — into the buffer, the reverse of `FUN_0041dec0`; then `[a3+0x4] += copied` and the function returns the EAX that `FUN_0041d2a0` left, since no `MOV` follows the call. XrefsTo: no direct call, two DATA references (2026-12-04) | no counterpart |

The disassembly is `PUSH EBP; MOV EBP,ESP; MOV EDX,[EBP+0xc]; PUSH ESI;
MOV ESI,[EBP+0x10]; MOV ECX,[ESI+0x4]; MOV EAX,[ESI+0x8]; PUSH EDI; MOV
EDI,[EDX]; SUB EAX,ECX; CMP EDI,EAX; JC keep; MOV EDI,EAX; keep: MOV
EAX,[EBP+0x8]; MOV EDX,[ESI]; PUSH EDI; PUSH EAX; ADD EDX,ECX; PUSH EDX;
CALL FUN_0041d2a0; ADD [ESI+0x4],EDI; POP EDI; POP ESI; POP EBP; RET`. The
clamp is the same unsigned minimum, and the copy call happens on both arms,
including with a zero count. The return differs from the twin: `FUN_0041dec0`
ends with `MOV EAX,EDI` and returns the count it copied, while here EAX keeps
the value `FUN_0041d2a0` returns (the `memcpy` result inside it).

`FUN_0041df00` has no direct caller in the image either: XrefsTo lists the DATA
reference at `0x41dfc2` in `FUN_0041df40` and the one at `0x41e03a` in
`FUN_0041e000` (2026-12-04). In `FUN_0041df40` it is pushed as a dword right
after `0x41dec0` (at `0x41dfc7`), together with three `LEA` frame pointers, and
the six words go to `FUN_006b0870` at `0x41dfcc`.

The oracle runs both functions over the same cases and the same mutants: the
model takes the word order and the returned EAX from each function's own
disassembly, and the fixed cases put a request on both sides of `remaining`,
equal to it, zero against a zero `remaining`, and three cursor/limit pairs where
`limit - cursor` wraps. `return_copied` is the decoy that assumes the twin's
`MOV EAX,EDI`.
