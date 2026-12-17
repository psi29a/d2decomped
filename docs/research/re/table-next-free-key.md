# The table's next free key: FUN_0052e6d0

`FUN_0052e6d0` (name `table_next_free_key`) takes a table record in ECX and
hands back the next key candidate for it. net-join.md's family table already
describes the shape; this document names it, gives the oracle and lists the
callers.

## Disassembly (0x52e6d0..0x52e708, measured 2026-12-16)

```asm
0052e6d0  PUSH ESI
0052e6d1  PUSH EDI
0052e6d2  MOV ESI,ECX              ; the record
0052e6d4  MOV EDI,0x1
0052e6d9  LEA ESP,[ESP]            ; no-op
loop:
0052e6e0  ADD dword ptr [ESI + 0x48],EDI   ; counter += 1
0052e6e3  MOV EAX,dword ptr [ESI + 0x48]
0052e6e6  JNZ 0x52e6ed
0052e6e8  MOV dword ptr [ESI + 0x4c],EDI   ; wrapped to 0: the check flag := 1
0052e6eb  JMP 0x52e6e0                         ; and bump again
0052e6ed  CMP dword ptr [ESI + 0x4c],0x0
0052e6f1  JZ 0x52e706                ; flag 0: no lookup, return the counter
0052e6f3  LEA ECX,[ESI + 0x44]
0052e6f6  PUSH ECX                   ; &record+0x44
0052e6f7  PUSH EAX                   ; the candidate key
0052e6f8  MOV ECX,ESI
0052e6fa  CALL FUN_0052e650          ; the table's key lookup (ret 8)
0052e6ff  TEST EAX,EAX
0052e701  JNZ 0x52e6e0               ; taken: next candidate
0052e703  MOV EAX,dword ptr [ESI + 0x48]   ; free: the counter
0x52e706  POP EDI
0x52e707  POP ESI
0x52e708  RET
```

Record fields: +0x48 the counter (dword, wraps), +0x4c the check flag (a
wrap sets it to 1; nothing in this function clears it), +0x44 a word passed
by pointer to the lookup, which does not read it. With the flag 0 the pass
returns the bumped counter without a lookup — the fast path — so the flag is
the record's "check each candidate" state, armed by a counter wrap.

## The lookup callee

`FUN_0052e650` (0x52e650..0x52e6a2, `ret 8`: ECX the record, on the stack
the key and &record+0x44) hashes the key against the record's mask at +0x24
and walks the bucket chain over the node base at +0x1c, comparing candidate
dwords with the key; it answers the matching node's address or 0 — the same
table shape `FUN_00530820` inserts through (net-join.md).

## Callers

XrefsTo/net-join.md list four: `FUN_005308c0` and `FUN_005308f0` store the
answer at their stack argument's first dword and then insert the record
through `FUN_00530820` with the answer as the key (0x5308c6, 0x53090b);
`FUN_00530930` and `FUN_00530bf0` use it the same way. Measured 2026-12-16.

## Oracle

`tools/emu/table_next_free_key.py` runs the entry under unicorn with
`FUN_0052e650` hooked (nstack 2): its handler answers from a fixed script of
results (the last entry 0 so the real pass stops) and records each
(key, word-at-pointer) pair. Each case presets the record's counter, flag and
word, calls the entry and compares the returned counter, the three record
dwords afterwards, the call trace against the model, the kept
EDX/EBX/ESI/EDI sentinels, EIP and the stack pointer. Fixed cases cover the
flag-0 fast path, single and chained lookups, the wrap from 0xFFFFFFFF with
and without the flag preset and the last pre-wrap value. The mutation check
plants seven model faults (`no_wrap_flag`, `wrap_skips_increment`,
`no_increment`, `zero_result_keeps_going`, `flag_zero_calls_anyway`,
`word_not_passed`, `return_not_counter`); each is caught at the default count
and at `--count 1` (measured 2026-12-16).