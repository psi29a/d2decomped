# The debug-memory flag splitter `FUN_00411D40`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x411d40..0x411d8f` (28 instructions) with the Ghidra
`Disasm` script, 2026-12-04.  The function writes four dwords that the
`SMemAlloc` side reads as its debug switches (`chat-ignorelist.md`:
`DAT_007784c4` "Debug Memory", `DAT_00776cbc` "Protect Memory",
`DAT_007788cc` the 0xee fill switch, `DAT_007784c0`); the one-time init
`FUN_00411CD0` reads the first two names from the registry defaults.
XrefsTo: 0 callers (2026-12-04), so no caller in the binary is known for it.

```sh
cd tools/emu && .venv/bin/python debug_mem_flags.py --exe /path/to/game.exe --mutation-check
```

d2d has no counterpart of the row below.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00411D40` | `debug_mem_flags` | Two stack arguments (value, flags), removed by the callee (`ret 8`): for each of the four low flag bits that is set, stores `(value >> shift) & 1` — shift 0, 3, 2, 1 for flags 1, 8, 4, 2 — into `DAT_007784c4`, `DAT_007788cc`, `DAT_00776cbc` and `DAT_007784c0`; only the low byte of the flags argument is read.  XrefsTo: 0 (2026-12-04) | no counterpart |

## The disassembly

```text
00411d40  PUSH EBP
00411d41  MOV EBP,ESP
00411d43  MOV CL,byte ptr [EBP + 0xc]
00411d46  TEST CL,0x1
00411d49  MOV EAX,dword ptr [EBP + 0x8]
00411d4c  JZ 0x00411d59
00411d4e  MOV EDX,EAX
00411d50  AND EDX,0x1
00411d53  MOV dword ptr [0x007784c4],EDX
00411d59  TEST CL,0x8
00411d5c  JZ 0x00411d6c
00411d5e  MOV EDX,EAX
00411d60  SHR EDX,0x3
00411d63  AND EDX,0x1
00411d66  MOV dword ptr [0x007788cc],EDX
00411d6c  TEST CL,0x4
00411d6f  JZ 0x00411d7f
00411d71  MOV EDX,EAX
00411d73  SHR EDX,0x2
00411d76  AND EDX,0x1
00411d79  MOV dword ptr [0x00776cbc],EDX
00411d7f  TEST CL,0x2
00411d82  JZ 0x00411d8e
00411d84  SHR EAX,0x1
00411d86  AND EAX,0x1
00411d89  MOV [0x007784c0],EAX
00411d8e  POP EBP
00411d8f  RET 0x8
```

The first argument is the value (`[EBP+8]`, into EAX), the second the flags
(`[EBP+0xc]`); `MOV CL` reads its low byte, so the upper three bytes of the
second argument play no part.  Each `TEST CL`/`JZ` pair guards one store of one
bit of the value into the global named by the flag bit: flag 1 stores bit 0
into `DAT_007784c4`, flag 8 stores bit 3 into `DAT_007788cc`, flag 4 stores
bit 2 into `DAT_00776cbc` and flag 2 stores bit 1 into `DAT_007784c0` (the
branches run in that order, not in flag order).  With the flag bit clear the
global keeps its content.

EAX at the `ret` is `(value >> 1) & 1` when the flag-2 branch ran — that is the
only branch that overwrites EAX — and the value itself otherwise; `POP EBP;
RET 8` leaves ESP 12 bytes above the entry ESP.

## The oracle

`tools/emu/debug_mem_flags.py` runs game.exe's own code (a leaf: no hook) and
compares the runs with a Python model written from the disassembly above.  Each
case rewrites the four globals and seven neighbouring dwords
(`0x7784b8/0xbc/0xc8`, `0x776cb8/0xc0`, `0x7788c8/0xd0`) with sentinels, calls
the function with junk in EBX, ESI and EDI, and compares the eleven dwords (the
stores, and the sentinels that must survive), the two argument slots (which must
still hold the arguments), the returned EAX, the junk values EBX/ESI/EDI leave
with, the ESP after the `ret` and EIP == `emu.RET_MAGIC`.

The four flag bits are a small domain, so the fixed cases enumerate flags 1..15
with the value `0xffffffff`, plus flags 0 with the values `0` and
`0xffffffff`,
each single value bit (`1, 2, 4, 8, 0x38`) with flags `0xf` (which separates
the four shifts and shows the `AND 1` after the shift-3), the value extremes
`0x7fffffff` / `0x80000000` / `0xffffffff`, and the flags words whose upper
bits must be ignored (`0xf0`, `0x10`, `0x101`, `0x12340001`).  `--mutation-check`
plants 14 defects in the model (the sibling's `0x10` test constant, a store
that runs with the flag clear and one that runs in no case, the shift-3 branch taking shift 2 and the
shift-1 branch taking shift 0, the first branch writing the sibling's global,
the bit mask left at a byte, three wrong return values, a claim that an
argument slot or a neighbour changed, the frame not popped, a plain `ret`) and
each of them is caught.