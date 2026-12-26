# FUN_00411910 — `storm_live_block`

Traced 2026-12-17 with tools/emu/storm_live_block.py. 132 bytes
(`0x411910..0x411994`), fastcall: EAX a candidate block pointer, ECX forwarded
unchanged to the error report, EDX the report switch, plain RET with no stack
arguments. The build/gaps data for this address (functions.tsv, 2026-12-17) lists
8 call sites, 1 callee and 3 ported callers; chat-ignorelist.md names five of the
callers there (`004122f0`, `00412650` SMemFree, `00412760`, `004127e0`,
`00412a60`) — the check runs before a free is acted on. Returns 0 when the block
is refused and 1 when it passes; the report's own answer is read nowhere (the
report call sites overwrite or discard it).

## Disassembly (0x411910..0x411993)

| Address | Instruction | Meaning |
| --- | --- | --- |
| 00411910..15 | `TEST EAX,EAX` / `PUSH ESI` / `MOV ESI,ECX` / `JZ path` | the caller's ESI is saved; the ECX input moves to ESI as a forwarded value; a null pointer takes the first refusal |
| 00411917..2a | `TEST EDX` / two pushes (`ESI`, `EDI`) / `MOV ESI,0x85100081` / `CALL 0x4117a0` / `XOR EAX,EAX` / pops / `RET` | null + report on: the error report runs with code `0x85100081` in ESI and two stack words (the ECX input, then the caller's EDI pass-through); returns 0 |
| 0041192b..31 | `CMP word ptr [EAX-0x2],0x6f6d` / `JZ continue` | the tag word below the pointer must read `0x6f6d` (`'mo'`, the low half of block header dword 3, chat-ignorelist.md) |
| 00411933..46 | report on code `0x8510007c` with the same two stack words / `XOR EAX,EAX` / pops / `RET` | wrong tag: refused, returns 0; silent when EDX is clear |
| 00411947..4d | `MOV CL,byte ptr [EAX-0x5]` / `TEST CL,0x2` / `JZ tail path` | bit 1 of the block's flag byte refuses outright |
| 0041194f..62 | report on code `0x8510007a` / return 0 | same shape as the tag refusal |
| 00411963..7b | `TEST CL,0x1` / `MOVZX ECX,byte [EAX-0x6]` / `PUSH EBX` / `MOVZX EBX,word [EAX-0x8]` / `SUB` / `CMP word ptr [EBX+EAX-0xa],0x12b1` / `POP EBX` | bit 0 arms a trailing-word check: the address `p + u16[p-8] - byte[p-6] - 10` must hold `0x12b1`, the end marker chat-ignorelist.md attributes to the allocator side when bit 0 is set |
| 0041197d..93 | report on code `0x8510007b` (report switch only) / `MOV EAX,0x1` / pops / `RET` | a wrong trailing word reports but does not refuse: the function returns 1 either way |
| exit paths | the four `RET`s are bare; the saved ESI is popped on each | no stack arguments, ESP balanced |

## Reading

The four codes arrive as immediates loaded into ESI. They are passed by value —
`0x8510007a`..`0x85100081` sit beyond the mapped image (6 MB from base 0x400000,
measured 2026-12-17), so they are message codes for `FUN_004117a0` (the Storm
memory error report cited in chat-ignorelist.md; it takes its inputs in registers
and two stack words with `RET 8`). What the two forwarded words mean is not traced
here: ECX's input value and the caller's EDI travel through untouched, and each of
the four call sites discards the report's return.

The refusal semantics match the chat-ignorelist.md section this trace confirms
instruction for instruction: a bad tag or bit 1 refuse the free (with a report
when asked); bit 0 plus a wrong trailing word only reports. Bit meanings beyond
that ("already free", end marker) stay as that section states them, read from
the code alone; the allocator side that writes the fields was not traced here.

## Oracle

    cd tools/emu && .venv/bin/python storm_live_block.py --exe /path/to/game.exe --mutation-check

The single callee is a hook (`ret 8`) recording which site fired from the ESI
code plus the two forwarded stack words, and answering a random value read
nowhere. Each case plants a zeroed block region below a pointer (tag word, flag
byte, the `u16`/`byte` pair of the trailing address, the trailing word itself)
so the real bound arithmetic runs game.exe's own code over it. The model
computes the report events — codes and both forwarded words — and the final EAX
from the planted inputs before the call runs; fixed cases cover each exit path
(null reported and silent, bad tag reported and silent, bit 1 beating bit 0,
matching trailing word, wrong trailing word reported and silent, no flag bits)
plus random ones. Twelve planted defects — `tag_offset_wrong`,
`tag_word_swapped`, `bit2_bit0_swapped`, `reject_bit_missing`, `tail_ignore_byte`,
`tail_keep_minus10_lost`, `tail_compare_inverted`, `codes_swapped`,
`report_always`, `eax_from_report`, `tail_fail_returns_0` and
`args_not_forwarded` — diverge on a fixed case, so each is caught at the default
count and at `--count 1`. The harness also checks EBX/ESI/EDI return as planted
sentinels and ESP ends balanced.