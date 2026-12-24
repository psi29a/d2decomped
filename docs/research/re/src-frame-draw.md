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
by address) and `centered_glyph_draw` `FUN_004a7080` (client-frontier.md). A third
helper, `FUN_0045fd20`, sits at 0x4604ca in the same block and belongs to
`FUN_0045fbc0`'s family: it memsets a 0x48-byte buffer and draws it once, where
`FUN_0045fbc0` draws that buffer twice and `FUN_0045fc60` keeps a font and draws
two lines of text. `FUN_0045fbc0` and `FUN_0045fd20` are run by
`tools/emu/frame_pair_draw.py`, one row of its `SHAPES` table each;
A fifth helper, `FUN_0045ffc0`, is called from inside `FUN_00460190` at
0x4601ba. `FUN_0045fc60`, `FUN_0045fd80` (0x4604cf) and `FUN_0045ffc0` are run by
`tools/emu/centred_text_pair.py`, one row of its `SPECS` table each: `FUN_0045fd80`
is the one-draw shape of the family, with no halved width and no call to
`0x408f20`, and `FUN_0045ffc0` reads its pick from `DAT_007a5238` with a `CMP`
instead of calling `0x408f20`. Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0045fbc0` | `frame_pair_draw` | One stack word `first` (argument on the stack, cleaned by the function, `ret 4`), read through `[ebp+8]`; `ECX` and `EDX` are written, not read. A 0x48-byte buffer at `ebp-0x48` is filled by `0x681ef0` (the memset, a plain `RET`: three words are pushed and the caller cleans them with `ADD ESP,0xc`) with the byte it is handed, 0. A non-zero `first` stores `DAT_007a523c` at buffer `+0x34`, a zero `first` stores `DAT_007a5244` there; buffer `+0x40` takes 0 and buffer `+0` takes 0 before the first draw and 1 before the second. Then `0x4f6480` runs twice with six stack words the callee pops (no `ADD ESP` follows either call): `(buffer, DAT_007a2858 + 0xbc, 0x148 - DAT_007a285c, 0xffffffff, 5, 0)` and the same with `+ 0x1bc` in place of `+ 0xbc`; the `0x148 - DAT_007a285c` is an unsigned subtraction. EAX is the answer of the second call, `EBP` comes back from `MOV ESP,EBP; POP EBP`, and the call leaves the entry ESP + 8. XrefsTo: 2 (0x4601b5 in `FUN_00460190`, 0x4604ba, 2026-12-05). Run: `cd tools/emu && .venv/bin/python frame_pair_draw.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |
| `FUN_0045fc60` | `centred_text_pair` | No argument, and it ends on the tail `JMP` to `set_font` `FUN_00502ef0` (a plain `RET`) with `ESI`, the id that `set_font(1)` answered at 0x45fc67, so the font goes back and the ESP it leaves is the entry ESP + 4. `ECX`/`EDX` are written, not read. The TBL string `0x524a30` `0x1430` is drawn first, then a second one whose id is `0x5578` when `0x408f20` answers non-zero and `0x1431` when it answers 0 (`PUSH 0` at 0x45fcb1 runs on both arms). Both draws go to `centered_glyph_draw` `FUN_004a7080` (`RET 0xc`, three stack words the callee pops): `ECX` = the signed half of `DAT_0071146c` less 0x84, that half being `(w + 1) >> 1` when `w` is negative as a signed word and `w >> 1` otherwise, `EDX` = `0xbe` then `0xcd` less `DAT_007a285c`, and the words `DAT_007a2858 + 0x1c4`, the string and 0 (client-frontier.md). XrefsTo: 1 (0x4604bf, right after the call to `FUN_0045fbc0`, 2026-12-05). Run: `cd tools/emu && .venv/bin/python centred_text_pair.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |
| `FUN_0045fd20` | `frame_single_draw` | One stack word `first` (argument on the stack, cleaned by the function, `ret 4`), read through `[ebp+8]`; `ECX` and `EDX` are written, not read. A 0x48-byte buffer at `ebp-0x48` is filled by `0x681ef0` (the memset, a plain `RET`: three words are pushed and the caller cleans them with `ADD ESP,0xc`) with the byte 0. `DAT_007a5240` is stored at buffer `+0x34` whatever `first` is, buffer `+0` takes `first` itself and buffer `+0x40` takes 0, and then `0x4f6480` runs once with six stack words the callee pops (no `ADD ESP` follows): `(buffer, DAT_007a2858 + 0x110, 0x13e - DAT_007a285c, 0xffffffff, 5, 0)`, the `0x13e - DAT_007a285c` being an unsigned subtraction. EAX is the answer of that call, `EBP` comes back from `MOV ESP,EBP; POP EBP`, and the call leaves the entry ESP + 8. XrefsTo: 1 (0x4604ca, 2026-12-05). Run: `cd tools/emu && .venv/bin/python frame_pair_draw.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |
| `FUN_0045fd80` | `centred_text_single` | No argument, and it ends on the tail `JMP` to `set_font` `FUN_00502ef0` (a plain `RET`) with `ESI`, the id that `set_font(1)` answered at 0x45fd86, so the font goes back and the ESP it leaves is the entry ESP + 4. `ECX` and `EDX` are written, not read. The TBL string `0x524a30` `0x13ee` is drawn once, through `centered_glyph_draw` `FUN_004a7080` (`RET 0xc`, three stack words the callee pops): `ECX` = `DAT_007a2858 + 0x110` taken by `LEA ECX,[EAX + 0x110]` with no halving, so `DAT_0071146c` is not read, `EDX` = `0x136 - DAT_007a285c`, an unsigned subtraction, and the words `DAT_007a2858 + 0x170`, the string and 0. There is no call to `0x408f20` and one `PUSH 0`, at 0x45fd8b. XrefsTo: 1 (0x4604cf, 2026-12-05). Run: `cd tools/emu && .venv/bin/python centred_text_pair.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |
| `FUN_0045ffc0` | `centred_text_flag_pair` | No argument, and it ends on the tail `JMP` to `set_font` `FUN_00502ef0` (a plain `RET`) with `ESI`, the id that `set_font(1)` answered at 0x45ffc7, so the font goes back and the ESP it leaves is the entry ESP + 4. `ECX` and `EDX` are written, not read. The TBL string `0x524a30` `0x1430` is drawn first, then one whose id is `0x5578` when `DAT_007a5238` is non-zero and `0x1432` when it is 0: the `CMP dword ptr [0x7a5238],0` at 0x46000a stands in for the call to `0x408f20` that `FUN_0045fc60` makes, and the `JZ` and the fall-through both reach the `PUSH 0` at 0x46001d, so the second string has one call site. Both draws go to `centered_glyph_draw` `FUN_004a7080` (`RET 0xc`, three stack words the callee pops): `ECX` = the signed half of `DAT_0071146c` less 0x84, that half being `(w + 1) >> 1` when `w` is negative as a signed word and `w >> 1` otherwise, `EDX` = `0xbe` then `0xcd` less `DAT_007a285c`, and the words `DAT_007a2858 + 0x1c4`, the string and 0. The stack depth the two draws build is the one `FUN_0045fc60` reaches. XrefsTo: 1 (0x4601ba, inside `FUN_00460190`, 2026-12-05). Run: `cd tools/emu && .venv/bin/python centred_text_pair.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |
| `FUN_00460060` | `frame_single_pair_draw` | Two stack words `a0` and `a1` (arguments on the stack, cleaned by the function, `ret 8`), read through `[ebp+8]` and `[ebp+0xc]`; `ECX` and `EDX` are written, not read. A 0x48-byte buffer at `ebp-0x48` is filled by `0x681ef0` (the memset, a plain `RET`: three words are pushed and the caller cleans them with `ADD ESP,0xc`) with the byte 0. `DAT_007a5240` is stored at buffer `+0x34` and buffer `+0x40` takes 0, each of them once before the first draw; buffer `+0` takes `a0` before the first draw and `a1` before the second, and then `0x4f6480` runs twice with six stack words the callee pops (no `ADD ESP` follows either call): `(buffer, DAT_007a2858 + 0xce, 0x13e - DAT_007a285c, 0xffffffff, 5, 0)` and the same with `+ 0x152` in place of `+ 0xce`; the `0x13e - DAT_007a285c` is an unsigned subtraction and is recomputed for the second call. EAX is the answer of the second call, `EBP` comes back from `MOV ESP,EBP; POP EBP`, and the call leaves the entry ESP + 12 (`POP EBP` and `ret 8` pop the frame and the two argument words). XrefsTo: 1 (0x4601cc in 0x460190, 2026-12-05). Run: `cd tools/emu && .venv/bin/python frame_pair_draw.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |
| `FUN_004600f0` | `centred_text_frame_pair` | No argument, and it ends on the tail `JMP` to `set_font` `FUN_00502ef0` (a plain `RET`) with `ESI`, the id that `set_font(1)` answered at 0x4600fb, so the font goes back and the ESP it leaves is the entry ESP + 4. `ECX` and `EDX` are written, not read. The TBL strings `0x13ee` then `0x13ef` are drawn, each through `centered_glyph_draw` `FUN_004a7080` (`RET 0xc`, three stack words the callee pops): `ECX` = `DAT_007a2858 + 0xce` then `+ 0x152`, taken by `LEA` with no halving so `DAT_0071146c` is not read, `EDX` = `0x136 - DAT_007a285c` on both draws, an unsigned subtraction, and the words `DAT_007a2858 + 0x12e`, the string and 0 for the first draw and `DAT_007a2858 + 0x1b2`, the string and 0 for the second. There is no call to `0x408f20`; the two `PUSH 0`, at 0x4600fb and 0x46012c, both land at entry ESP - 8 because each glyph draw pops its three words, and the second draw's words overwrite the first draw's slots. XrefsTo: 1 (0x4601d1 in 0x460190, 2026-12-05). Run: `cd tools/emu && .venv/bin/python centred_text_pair.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |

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

`FUN_0045fc60` (0x45fc60..0x45fd13, 180 bytes, 53 instructions, read 2026-12-05)
is run by `tools/emu/centred_text_pair.py`, which hooks `set_font` `FUN_00502ef0`
and the string getter `0x524a30` with 0 stack words, `0x408f20` with 0 and
`centered_glyph_draw` `FUN_004a7080` with the 3 its `ret 0xc` pops, records the
return address each call comes from together with the registers and words it is
entered with, and answers a distinct word per call. It compares those four call
logs, the 0x80 bytes from entry ESP - 0x40 to entry ESP + 0x40 (planted as a
sentinel pattern, so the last glyph draw's return address, its `DAT_007a2858 +
0x1c4` word, the second string and the 0 of the `PUSH 0` at 0x45fcb1, the saved
`EDI` and `ESI` and the return address are each watched), EAX (the answer of the
tail `set_font`), ESI, EDI and EBP, the ESP the tail `JMP` leaves and the three
globals as they stand after the call. The fixed cases answer 0 and 1 to
`0x408f20` and run `DAT_0071146c`, `DAT_007a2858` and `DAT_007a285c` over 0, 1
and the ends of the dword, so the halved width takes the negative and the positive
side of the `CDQ`; the random cases answer 0 to `0x408f20` half of the time, so
both string ids are reached. `--mutation-check` plants one defect at a time in the
model - a dropped sign fix, a logical shift, the sibling's 0x80, the two colours
swapped, an inverted expansion test, the sibling's string id, the wrong call's
string, a wrong `+0x1c4` offset, a dropped restore of the font, a dropped stack
word, a wrong ESP - and prints one `caught` line per defect it plants.

`FUN_0045fd20` (0x45fd20..0x45fd7a, 90 bytes, 29 instructions, read 2026-12-05)
is run by `tools/emu/frame_pair_draw.py`, the oracle of `FUN_0045fbc0` as well,
with one row of its `SHAPES` table each. It hooks `0x681ef0` with 0 stack words
and `0x4f6480` with the 6 the callee pops, records the return address each call
comes from together with the words it is entered with, answers one word per draw
call, fills the memset's count bytes with its own byte, and compares that call
log, the same 0xb0 bytes of the frame as for `FUN_0045fbc0` (the single draw's
return address and its six words, the 18 buffer dwords, the saved `EBP`, the
return address at the entry ESP and the argument word above it), EAX, the three
globals as they stand after the call and the ESP the `ret 4` leaves. There is no
branch on `first` here: it only reaches buffer `+0`. The fixed cases pass `first`
as 0 and as 1 and as the ends of the dword, and run `DAT_007a2858`,
`DAT_007a285c` and `DAT_007a5240` over 0, 1 and the ends of the dword.
`--mutation-check` plants one defect at a time in the model - a dropped memset or
a sibling's count, the picked global read as the stack word, a dropped buffer
store at `+0x34` or at `+0x40`, buffer `+0` taken as 0 or as the sibling's 1, a
sign or a global read the wrong way in `y`, the sibling's `0x148` or `+0x1bc`, a
wrong alpha, draw type or palette word, a predicted second draw, a returned 0 -
and prints one `caught` line per defect it plants.

`FUN_0045fd80` (0x45fd80..0x45fdc4, 68 bytes, 18 instructions, read 2026-12-05)
is run by `tools/emu/centred_text_pair.py`, the oracle of `FUN_0045fc60` as well,
with one row of its `SPECS` table each. It hooks `set_font` `FUN_00502ef0` and
the string getter `0x524a30` with 0 stack words and `centered_glyph_draw`
`FUN_004a7080` with the 3 its `ret 0xc` pops, records the return address each
call comes from together with the registers and words it is entered with, and
answers a distinct word per call. It compares those three call logs, the same
0x80 bytes of the frame as for `FUN_0045fc60` (the glyph draw's return address at
`entry ESP - 0x14`, its `DAT_007a2858 + 0x170` word, the string, the 0 that the
`PUSH 0` at 0x45fd8b leaves, the saved `ESI` and the return address at the entry
ESP), EAX (the answer of the tail `set_font`), ESI, EDI and EBP, the ESP the tail
`JMP` leaves and the two globals as they stand after the call. The function has
no branch. The fixed cases run `DAT_007a2858` and `DAT_007a285c` over 0, 1 and
the ends of the dword and put `DAT_007a285c` at 0x135, 0x136 and 0x137, so the
colour `0x136 - DAT_007a285c` crosses 0. `--mutation-check` plants one defect at
a time in the model - the two words swapped, a dropped `LEA` offset, the sibling's
`+0x1c4`, a colour taken without the global or from `DAT_007a2858`, the sibling's
colour, the sibling's string ids, a dropped draw or string call, a wrong ESP -
and prints one `caught` line per defect it plants.

`FUN_0045ffc0` (0x45ffc0..0x46005f, 159 bytes, 46 instructions, read 2026-12-05)
is run by `tools/emu/centred_text_pair.py`, the oracle of `FUN_0045fc60` and
`FUN_0045fd80` as well, with one row of its `SPECS` table each. It hooks
`set_font` `FUN_00502ef0` and the string getter `0x524a30` with 0 stack words and
`centered_glyph_draw` `FUN_004a7080` with the 3 its `ret 0xc` pops, records the
return address each call comes from together with the registers and words it is
entered with, and answers a distinct word per call. It compares those call logs
and the `0x408f20` log, which stays empty here, the 0x80 bytes of the frame that
`FUN_0045fc60` watches at the same offsets, EAX (the answer of the tail
`set_font`), ESI, EDI and EBP, the ESP the tail `JMP` leaves and the four globals
as they stand after the call. The fixed cases set the pick global to 0 and to 1
and to the ends of the dword, and run `DAT_0071146c`, `DAT_007a2858` and
`DAT_007a285c` over 0, 1 and the ends of the dword, so the halved width takes the
negative and the positive side of the `CDQ`; the random cases set `DAT_007a5238`
to 0 about a quarter of the time, so both string ids are reached.
`--mutation-check` plants one defect at a time in the model - a dropped sign fix,
a logical shift, the sibling's 0x80, the two colours swapped, a pick test inverted
or ignored, the sibling's zero-arm id `0x1431`, a call to `0x408f20` that is
predicted but not made, a wrong `+0x1c4` offset, a dropped restore of the font, a
wrong ESP - and prints one `caught` line per defect it plants.

`FUN_00460060` (0x460060..0x4600e7, 136 bytes, 43 instructions, read 2026-12-05)
is run by `tools/emu/frame_pair_draw.py`, the oracle of `FUN_0045fbc0` and
`FUN_0045fd20` as well, with one row of its `SHAPES` table each. It hooks
`0x681ef0` with 0 stack words and `0x4f6480` with the 6 the callee pops, records
the return address each call comes from together with the words it is entered
with, reads the dword the buffer argument of each draw points at, answers one
word per draw call, fills the memset's count bytes with its own byte, and compares
that call log, the buffer heads, the 0xb0 bytes from entry ESP - 0x70 to entry
ESP + 0x40 (the entry ESP being the slot the return address sits in, so the two
argument words above it are watched too), EAX, the three globals as they stand
after the call and the ESP the `ret 8` leaves. The fixed cases pass `a0` and `a1`
as 0 and as 1, as the ends of the dword and mixed, and run `DAT_007a2858`,
`DAT_007a285c` and `DAT_007a5240` over 0, 1 and the ends of the dword.
`--mutation-check` plants one defect at a time in the model - a dropped memset or
a sibling's count, the picked global read as a stack word, a dropped buffer store
at `+0x34` or at `+0x40`, the two arguments swapped or the first taken twice, a
sign or a global read the wrong way in `y`, the sibling's `0x148` or `+0x110`, a
wrong alpha, draw type or palette word, the first call's words predicted twice,
the first call's answer returned - and prints one `caught` line per defect it
plants.

`FUN_004600f0` (0x4600f0..0x460162, 115 bytes, 29 instructions, read 2026-12-05)
is run by `tools/emu/centred_text_pair.py`, the oracle of the three text helpers
above as well, with one row of its `SPECS` table each. It hooks `set_font`
`FUN_00502ef0` and the string getter `0x524a30` with 0 stack words,
`centered_glyph_draw` `FUN_004a7080` with the 3 its `ret 0xc` pops, and
`0x408f20` with 0, records the return address each call comes from together with
the registers and words it is entered with, and answers a distinct word per call.
It compares those call logs, the `0x408f20` log which stays empty here, the 0x80
bytes from entry ESP - 0x40 to entry ESP + 0x40 planted as a sentinel pattern (the
second glyph draw's return address at entry ESP - 0x14 with its
`DAT_007a2858 + 0x1b2` word, the second string and the 0 of the `PUSH 0` at
0x46012c, the saved `ESI` at -0x4 and the return address at the entry ESP), EAX
(the answer of the tail `set_font`), ESI, EDI and EBP, the ESP the tail `JMP`
leaves and the two globals as they stand after the call. The function has no
branch. The fixed cases run `DAT_007a2858` and `DAT_007a285c` over 0, 1 and the
ends of the dword and put `DAT_007a285c` at 0x135, 0x136 and 0x137, so the colour
`0x136 - DAT_007a285c` crosses 0. `--mutation-check` plants one defect at a time
in the model - the two left x words or the two stack words swapped or taken
without their `LEA` offset, the sibling's offsets, a colour taken without the
global, from `DAT_007a2858`, the sibling's `0xbe` or on the second draw only, the
sibling's string ids and the second call's id, the two string answers swapped, a
dropped draw or string call, a dropped restore of the font, a wrong ESP - and
prints one `caught` line per defect it plants.

## What the screen is: "Please Insert the Diablo II ... Disc"

The band is one screen, the video player's disc prompt. `FUN_0045ffc0` reads
strings 0x1430 "Please Insert the Diablo II" and, by `DAT_007a5238`, 0x5578
"Expansion Disc" when it's set or 0x1432 "Cinematics Disc" when it's 0
(string.tbl; the ids are the immediates at 0x45ffce, 0x460018 and 0x460011). `FUN_00460480` stores that word for the
player `FUN_00482ef0`, just before it opens the video archive. The rest:

- `FUN_00460190` draws a frame (step 2 of the table at `0x70ef0c`), `FUN_00460430` frees its cels.
- Two buttons: press `FUN_004601f0`, release `FUN_004602e0`, a key `FUN_004603e0`.
- One button: press `FUN_0045fe30`, release `FUN_0045fed0`, a key `FUN_0045ff70`.

d2d plays the videos from the install's own MPQs, so it has no such screen
(the maintainer's call, 2026-12-23). Re-check:
`python3 tools/ghidra/fn.py 00482ef0 0045ffc0`.
