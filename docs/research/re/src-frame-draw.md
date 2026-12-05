# SOURCE: the client frame's draw helpers — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-05, read from
the local disassembly. The addresses sit in the band the client's frame draws in:
`XrefsTo` (2026-12-05) places `FUN_0045fbc0` at 0x4601b5 inside `FUN_00460190` and
at 0x4604ba, and `FUN_0045fc60` at 0x4604bf, just after it. `FUN_00460190` is
entry 2 of the table at `0x70ef0c` that `FUN_0044c930` stores in `DAT_007a0484`,
the step the client's frame calls to draw (net-join.md). Both helpers work from
`DAT_007a2858` and `DAT_007a285c` and take their callees from the front end's own
set: `0x4f6480` (the frame draw), `0x681ef0` (the memset), `set_font`
`FUN_00502ef0`, the TBL string getter `0x524a30` (no names.tsv row, so it is cited
by address) and `centered_glyph_draw` `FUN_004a7080` (client-frontier.md). They
are not copies of one another - the first builds a 0x48-byte buffer and draws it
twice, the second keeps a font and draws two lines of text - so each has its own
oracle. Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045fbc0` | `frame_pair_draw` | One stack word `first` (argument on the stack, cleaned by the function, `ret 4`), read through `[ebp+8]`; `ECX` and `EDX` are written, not read. A 0x48-byte buffer at `ebp-0x48` is filled by `0x681ef0` (the memset, a plain `RET`: three words are pushed and the caller cleans them with `ADD ESP,0xc`) with the byte it is handed, 0. A non-zero `first` stores `DAT_007a523c` at buffer `+0x34`, a zero `first` stores `DAT_007a5244` there; buffer `+0x40` takes 0 and buffer `+0` takes 0 before the first draw and 1 before the second. Then `0x4f6480` runs twice with six stack words the callee pops (no `ADD ESP` follows either call): `(buffer, DAT_007a2858 + 0xbc, 0x148 - DAT_007a285c, 0xffffffff, 5, 0)` and the same with `+ 0x1bc` in place of `+ 0xbc`; the `0x148 - DAT_007a285c` is an unsigned subtraction. EAX is the answer of the second call, `EBP` comes back from `MOV ESP,EBP; POP EBP`, and the call leaves the entry ESP + 8. XrefsTo: 2 (0x4601b5 in `FUN_00460190`, 0x4604ba, 2026-12-05). Run: `cd tools/emu && .venv/bin/python frame_pair_draw.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |

`FUN_0045fbc0` (0x45fbc0..0x45fc5b, 155 bytes, 44 instructions, read 2026-12-05)
is run by `tools/emu/frame_pair_draw.py`, which hooks `0x681ef0` with 0 stack
words and `0x4f6480` with the 6 the callee pops, records the return address each
call comes from together with the words it is entered with, answers one word per
draw call, fills the memset's count bytes with its own byte, and compares that
call log, the 0xb0 bytes from entry ESP - 0x70 to entry ESP + 0x40 (planted as a
sentinel pattern, so the memset's fill, the three buffer stores, the saved `EBP`,
the last draw's return address and its six words and the argument word above the
entry ESP are each watched), EAX, the four globals as they stand after the call
and the ESP the `ret 4` leaves. The fixed cases pass `first` as 0 and as 1 and as
the ends of the dword on the nonzero side, run `DAT_007a2858`, `DAT_007a285c` and
the two picked globals over 0, 1 and the ends of the dword, and answer 0 to the
stack word half of the random cases so both arms of the `CMP` are reached.
`--mutation-check` plants one defect at a time in the model - a dropped memset or
a sibling's count, the other picked global, a dropped buffer store, a sign or a
global read the wrong way in `y`, the sibling's `+0x1bc` on both draws, a wrong
alpha, draw type or palette word, the wrong call's answer, a dropped stack word,
a wrong ESP - and prints one `caught` line per defect it plants.
