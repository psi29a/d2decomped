# SOURCE: the cursor span pair test — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-08, read from
the local disassembly. The helper below reads the cursor through the two front end
getters the frame's click test ([src-frame-click.md](src-frame-click.md)) and
`minipanel_row_hit` `FUN_0047f210` (frontier-ring.md) read too, but it takes its
two spans from its own arguments instead of from `DAT_007a2858`. Neither getter
has a names.tsv row, so both are cited by address: `0x468730` (`MOV EAX,
[0x7a6ab0]` on a plain `RET`, the cursor x) and `0x468740` (`MOV EAX, [0x7a6aac]`
on a plain `RET`, the cursor y). Re-check with `tools/ghidra/fn.py <address>`. The
**d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045fb80` | `cursor_span_pair_hit` | `EAX` the low bound `a` and `EBX` the high bound `base`, with two stack words `b` at the entry ESP + 4 and `c` at the entry ESP + 8 (arguments on the stack, cleaned by the callee, `ret 8`), read as `[ebp+8]` and `[ebp+0xc]`; `EBP`, `ESI` and `EDI` are pushed and popped again and `EBX` is only read. `EDI` takes `a`, then `0x468730` gives the cursor x into `ESI` and `0x468740` the cursor y, which stays in `EAX`. The answer is 1 when the signed x runs from `a` to `a + b` and the signed y from `base - c` to `base`, both bounds included (`CMP` with `JL` and `JG`), and 0 otherwise. `a + b` and `base - c` are the dwords the `ADD EDI,ECX` and the `SUB EDX,[ebp+0xc]` leave, so each one wraps through the signed range; a span is empty when its signed lower bound is above its signed upper bound, and that answers 0, while a wrapped endpoint can still leave a span that holds a word. XrefsTo: 0 (2026-12-08). Run: `cd tools/emu && .venv/bin/python cursor_span_pair_hit.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_0045fb80` (0x45fb80..0x45fbc0, 64 bytes, 30 instructions, read 2026-12-08
with `Disasm`) is

    PUSH EBP; MOV EBP,ESP; PUSH ESI; PUSH EDI
    MOV EDI,EAX                                    EDI takes a
    CALL 0x468730; MOV ESI,EAX                     the cursor x, then ESI takes it
    CALL 0x468740                                  the cursor y, in EAX
    CMP ESI,EDI; JL out                            x against a
    MOV ECX,[EBP+0x8]; ADD EDI,ECX                 b, then a + b
    CMP ESI,EDI; JG out                            x against a + b
    MOV EDX,EBX; SUB EDX,[EBP+0xc]                 base, then base - c
    CMP EAX,EDX; JL out                            y against base - c
    CMP EAX,EBX; JG out                            y against base
    POP EDI; MOV EAX,0x1; POP ESI; POP EBP; RET 0x8
    out: POP EDI; XOR EAX,EAX; POP ESI; POP EBP; RET 0x8

The two `JL` and the two `JG` compare dwords as signed words, so both bounds of
each span are reached: `x == a` and `x == a + b` pass, `x == a - 1` and
`x == a + b + 1` do not, and the same for `y` against `base - c` and `base`.

`DumpBytes 0x45fb80 0x45fbc0` (2026-12-08) gives the 64 bytes

    55 8b ec 56 57 8b f8 e8 a4 8b 00 00 8b f0 e8 ad 8b 00 00
    3b f7 7c 21 8b 4d 08 03 f9 3b f7 7f 18 8b d3 2b 55 0c 3b
    c2 7c 0f 3b c3 7f 0b 5f b8 01 00 00 00 5e 5d c2 08 00 5f
    33 c0 5e 5d c2 08 00

`XrefsTo 0x45fb80` (2026-12-08) lists no reference to it. The same 64 bytes run
at `FUN_0044d320`, the mouse-in-box test net-join.md lists as an orphan
(stubs.md), but for the displacement of the two `CALL`s, which reach the same two
getters there (`Disasm 0x44d320 0x44d360` and `DumpBytes 0x44d320 0x44d360`,
2026-12-08).

`tools/emu/cursor_span_pair_hit.py` runs it:

    cd tools/emu && .venv/bin/python cursor_span_pair_hit.py --exe /path/to/game.exe --mutation-check

It hooks `0x468730` and `0x468740` with no stack word, answers each with one word
of the case, and records for each call the ESP it is entered at, the return
address it reads from the stack and `EAX` where it is entered (`a` for the first
and the x word for the second, which the first hook wrote). It compares those two
events, `EAX`, `EBX`, `ESI`, `EDI` and `EBP`, the ESP the `ret 8` leaves,
`EIP == emu.RET_MAGIC`, the 28 bytes from the entry ESP - 0x10 (the second call's
return site 0x45fb93, the three saved registers, `RET_MAGIC` and the two argument
words the callee pops), a 0x20-byte band under that frame and a 0x40-byte heap
block, which keep the pattern the case planted. The expected values come from the
case inputs before the run. Its fixed cases put `x` and `y` strictly inside the
two spans, one below and one above each of the four bounds with three of them
reached on the bound itself, the two sums where they wrap the signed range, and
one case per answer of the wrong call and per swapped stack word; the random cases
draw both answers inside their spans four times in five. `--mutation-check` plants
one defect at a time in the model - the four tests, the two bounds, the two calls,
the answer, the registers, the frame and the two sentinels - and the run prints
one `caught` line per mutant it catches.