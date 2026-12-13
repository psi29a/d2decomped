# SOURCE: the detail query dispatch

Trace date: 2026-12-13. `FUN_004e5a20`, a detail query dispatcher over one
object, read from the local Ghidra disassembly
(`tools/ghidra/scripts/Disasm`, 0x4e5a20..0x4e5e38, 1032 bytes) and checked
against game.exe 1.14d, SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`. The
persistent oracle is `tools/emu/detail_query_dispatch.py`:

```sh
cd tools/emu && .venv/bin/python detail_query_dispatch.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004e5a20` | `detail_query_dispatch` | EAX an object, `[EBP+0x8]` a selector, `[EBP+0xc]` a wide output buffer (`RET 0x8`): zeroes a 0x200-byte local buffer, maps `selector - 0x11` through the 43-byte table at `0x4e5e64` into the 15-entry jump table at `0x4e5e28`, then answers with one field, a formatted pair, a scaled triple from a divisor, a flag, a counter, or a built text. A selector outside 0x11..0x3b, a table value of 0x0e, or a zero guard returns 0 with the output untouched. The tail appends the local buffer to the output and returns 1 | no counterpart: d2d assembles panel text in C++ |

## The frame and the selector table

`PUSH EBP; MOV EBP,ESP; SUB ESP,0x220;` reserves the frame, then EBX, ESI and
EDI are saved and `CALL 0x681ef0(&[EBP-0x220], 0, 0x200)` zeroes the local
buffer. `EAX = [EBP+0x8] - 0x11; CMP EAX,0x2a; JA 0x4e5e1d` leaves the
selector unsigned, so a selector below 0x11 wraps and takes the same exit.
Inside the range `MOVZX ECX,byte ptr [EAX + 0x4e5e64]; JMP dword ptr
[ECX*4 + 0x4e5e28]` picks the entry.

The 43 bytes at `0x4e5e64`, for selectors 0x11..0x3b, read
`00 01 0e 0e 02 02 02 03` then 0x0e up to 0x2f, then
`04 05 06 07 08 09 0a 0b 0e 0c 0d 0d`. The jump table at `0x4e5e28` holds
fifteen dwords: `0x4e5aa4, 0x4e5d58, 0x4e5d03, 0x4e5ce4, 0x4e5ab0, 0x4e5a62,
0x4e5b6a, 0x4e5a7a, 0x4e5bc7, 0x4e5a86, 0x4e5b0d, 0x4e5a6e, 0x4e5c2d,
0x4e5a95, 0x4e5e1d`. Entry 14 is the out-of-range exit at `0x4e5e1d`, which
returns the EDI the prologue zeroed.

Six entries return one field and nothing else: 0x11 gives `+0x28`, 0x31 gives
`+0x70`, 0x33 gives `+0x58`, 0x35 gives `+0xa0`, 0x37 gives `+0x40`, and 0x3a
with 0x3b give `+0x88`.

## The four pair formats

Selector 0x30 guards on `+0x70` and formats `+0x60`/`+0x64`, 0x32 guards on
`+0x58` and formats `+0x48`/`+0x4c`, 0x34 guards on `+0xa0` and formats
`+0x90`/`+0x94`, 0x36 guards on `+0x40` and formats `+0x30`/`+0x34`. A zero
guard jumps to the exit that returns 0. Otherwise the two words are compared
signed and pushed: the first below the second takes `CMP; PUSH second; JL`,
which resolves the format 0x1d, 0x21, 0x23 or 0x1f and calls
`FUN_005269d0(0x100, buffer, format, first, second)`; the other comparison
resolves 0x1c, 0x20, 0x22 or 0x1e and calls the same helper with the second
word alone. The word count comes from the `ADD ESP` after each call site
(0x10 for the single-argument form, 0x14 for the two-argument form), which is
how the oracle tells the two apart, since a cdecl callee cannot see how many
words the caller passed.

## The divisor at 0x39

`+0x88` zero returns 0. A divisor at `+0x84` that is not above zero becomes 1.
`+0x80` is then divided by it with `CDQ; IDIV`, truncating toward zero, and
the quotient is stored back. The pair at `+0x78`/`+0x7c` is scaled by that
quotient with two `IMUL`s. A third number comes from `MOV EAX,0x51eb851f;
IMUL EDX; SAR EDX,3; MOV EAX,EDX; SHR EAX,0x1f; ADD EAX,EDX`: the high dword
of the signed product, an arithmetic `>> 3`, and the sign bit added back. Both
pair members gain 0x80 and shift right by 8 arithmetically, and the two are
stored back. `CMP` signed then picks `FUN_005269d0(0x100, buffer, 0x24,
second, value)` for `second >= first` or `(0x100, buffer, 0x25, first,
second, value)` below it.

## The flag, the counter and the built text

Selector 0x18 returns 1 while `+0x14` is set and the counter at `+0x10`
otherwise, with the output untouched. Selectors 0x15..0x17 take the tail while
`+0x14` is set; with the flag clear a zero `+0x10` returns 0, `+0x00 >= +0x04`
clears both words and returns 0, and otherwise `+0x14` becomes 1 and the format
0x27 takes `+0x00` and `+0x04`.

Selector 0x12 resolves 0xfa1 into EBX, 0xf9b into EDI and 0xfa2 over the
selector word at `[EBP+0x8]`, so the caller's first stack word carries that
text pointer after the call. `FUN_00403040(&[EBP-0x20], 2, 0xa, 0x42f530)`
(stdcall, `RET 0x10`) walks a 2-byte-strided range of ten words calling the
functor at `0x42f530`, `FUN_00413a40(&[EBP-0xc], 0xa, 0x6d6454, [ESI+0x18])`
builds a list from the object's `+0x18`, and `FUN_00526320` (ECX the array,
EDX the list, 9 on the stack, `RET 0x4`) converts the list into wide units at
the array. A zero `+0x28` then returns 0. Otherwise `FUN_005267e0` (a wide copy) puts the 0xfa2 text in
the buffer and `FUN_00526700` (a wide append at the end of the destination)
adds the array, then 0xfa1, then 0xf9b, then the text 0x2727, which is
resolved just before its append.

## The tail

`0x4e5e0a` sets EDI to 1 and calls `FUN_00526700([EBP+0xc], buffer)`, so the
output buffer receives the local buffer at its own end and keeps whatever it
held before. `0x4e5e1d` returns EDI, which is 1 on this path and 0 on the
early exits.

## Callers

`XrefsTo 0x4e5a20` on 2026-12-13 reports one caller, `FUN_004e60a0` at
`0x4e62a6`. That site pushes the caller's `[EBP-0x4]` and EBX as the two stack
words and loads EAX with its own `[EBP-0x1c0]` frame, then tests the answer and
branches on it. `label_row_build` (`FUN_004e4670`, label-row-build.md) resolves
the same string ids 0xfa1, 0xf9b and 0xfa2 and uses the same wide copy and
append helpers.