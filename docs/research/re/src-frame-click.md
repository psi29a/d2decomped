# SOURCE: the client frame's click test — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-05, read from
the local disassembly. The helpers below sit right after the frame draw helpers of
[src-frame-draw.md](src-frame-draw.md): their two rectangles start at the same
`DAT_007a2858` offsets those helpers draw at (`+ 0xce` and `+ 0x152`) and its band
is measured from the same `0x136 - DAT_007a285c` colour. Their callees have no
names.tsv row, so they are cited by address: `0x468730` and `0x468740` (the
cursor x and y, the pair `minipanel_row_hit` `FUN_0047f210` reads too),
`0x4b9a00` (the sound start, `ECX` the id, three stack words the callee pops,
which only `FUN_004601f0` runs),
`0x44da70` (the clear clicks, which `tools/emu/d2common_inventory_ui.py` calls by
that name) and `0x420290` (the record's thunk, one stack word the callee pops).
Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004601f0` | `frame_click_hit` | One stack word `record` (argument on the stack, cleaned by the function, `ret 4`), read through `[ebp+8]`; `ECX` and `EDX` carry nothing in, and `EBP`, `EBX`, `ESI` and `EDI` are pushed and popped again. `EDI` takes `DAT_007a2858 + 0xce` and `ESI` takes `0x136 - DAT_007a285c`, both unsigned; the cursor x comes from `0x468730` (a plain `RET`) and the y from `0x468740`. The first rectangle is hit when the signed x runs from `DAT_007a2858 + 0xce` to that plus `0x60` and the signed y from `0x136 - DAT_007a285c - 0x20` to `0x136 - DAT_007a285c`, both bounds included (`CMP` with `JL` and `JG`), and a hit stores 1 at `DAT_007a524c`. When the first misses, the same four tests run on `DAT_007a2858 + 0x152` and a hit stores 1 at `DAT_007a5250` instead. On either hit 1 goes to `DAT_007a5248`, then `0x4b9a00` runs with `ECX` 4 taken by `LEA ECX,[EDX+4]` with `EDX` cleared, and the three stack words 0 that the callee pops, then `record + 0x18` takes 1 and `record + 0x1c` takes 0 and `0x420290` runs with the record as its one stack word. A miss of both runs `0x44da70` (the clear clicks, a plain `RET`) instead of that block and the same two stores follow with the constant 1 at `record + 0x18`. EAX is the answer of `0x420290`, the four registers come back from the `POP`s and the call leaves the entry ESP + 8. XrefsTo: 0 (2026-12-05). Run: `cd tools/emu && .venv/bin/python frame_click_hit.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |
| `FUN_004602e0` | `frame_click_gate` | One stack word `record` (argument on the stack, cleaned by the function, `ret 4`), read through `[ebp+8]`; `ECX` and `EDX` carry nothing in. The word at `DAT_007a5248` is read against 0 first, and `DAT_007a524c` and `DAT_007a5250` take that 0 whatever the gate holds. On a 0 gate `EBX` and `EDI` are not pushed and `0x44da70` (the clear clicks, a plain `RET`) runs instead of the tests, and `ESI` still holds 0 where the record's second word is stored; on a non-zero gate the two rectangles of `FUN_004601f0` are tested in the same order - the second whether or not the first hit - with the cursor x from `0x468730` (a plain `RET`) and the y from `0x468740`, `DAT_007a2858 + 0xce` and `DAT_007a2858 + 0x152` on the left, `0x60` wide with the upper bound reached, and `0x136 - DAT_007a285c - 0x20` to `0x136 - DAT_007a285c` on top, the four tests signed (`CMP` with `JL` and `JG`). A hit of the first stores 1 at `DAT_007a5258` and a hit of the second 1 at `DAT_007a525c`, and each of those two stores is followed by 0 at `DAT_007a5248`; when neither hits, that word keeps the value it came in with. Both paths then store the constant 1 at `record + 0x18` and 0 at `record + 0x1c` and run `0x420290` with the record as its one stack word, so EAX is its answer and the call leaves the entry ESP + 8. `EBP`, `EBX`, `ESI` and `EDI` come back as they went in: the `POP`s restore them on the gate path, and on the clear path nothing writes them. XrefsTo: 0 (2026-12-05). Run: `cd tools/emu && .venv/bin/python frame_click_hit.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |
| `FUN_004603e0` | `frame_click_reset` | One stack word `record` (argument on the stack, cleaned by the function, `ret 4`), read through `[ebp+8]`; `ECX` and `EDX` carry nothing in, and only `EBP` is pushed. No test runs: the constant 1 goes to `DAT_007a5258` and the constant 0 to `DAT_007a5248`, then `0x44da70` (the clear clicks, a plain `RET`) runs, then `record + 0x18` takes 1 and `record + 0x1c` takes 0 and `0x420290` runs with the record as its one stack word, so EAX is its answer and the call leaves the entry ESP + 8. This is the clear path of `FUN_004602e0` with the two stores of its gate path taken as on a hit of the first rectangle. `EBX`, `ESI` and `EDI` are not touched, and the clear clicks' return address at entry ESP - 0x08 is overwritten by the record push. XrefsTo: no code call, one data word at 0x711d9c (2026-12-05). Run: `cd tools/emu && .venv/bin/python frame_click_hit.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |

`FUN_004601f0` (0x4601f0..0x4602d2, 227 bytes, 72 instructions, read 2026-12-05)
is run by `tools/emu/frame_click_hit.py`, which hooks `0x468730` and `0x468740`
with 0 stack words, `0x4b9a00` with the 3 it pops, `0x44da70` with 0 and
`0x420290` with the 1 it pops, records the return address each call is entered
with together with the words it takes, and answers a distinct word per call: the
four cursor words drive the tests, and the model expects the one of the right call.
It compares those call logs, the 0x80 bytes from entry ESP - 0x40 to entry ESP +
0x40 planted as a sentinel pattern (on a hit the sound call's return address at
entry ESP - 0x20, the three words it is entered with at -0x1c..-0x14, the
`0x420290` return address at -0x18, the record word at -0x14, the four saved
registers at -0x10..-0x04 and the return address and the argument word at and
above the entry ESP; on a miss only the site, the record word, the saved
registers and those two, so -0x20 and -0x1c keep the sentinel), the 0x40 bytes of
the record with 0x10 sentinel bytes on each side, of which a hit and a miss alike
write `+0x18` and `+0x1c`, the five globals (`DAT_007a524c`, `DAT_007a5248` and
`DAT_007a5250` planted with the sentinel and read after the call, `DAT_007a2858`
and `DAT_007a285c` read only), EAX, EBP, EBX, ESI, EDI, EIP and the ESP the
`ret 4` leaves. The fixed cases put the cursor on both sides of each of the four
tests, inclusive, over nine pairs of globals that reach the ends of the dword and
wrap the second rectangle's right edge, and cover the hit of the first, the hit of
the second and the miss of both; the random cases put the cursor inside a
rectangle three quarters of the time. `--mutation-check` plants one defect at a
time in the model - a test dropped or read the wrong way, the sibling's width or
band, the two offsets swapped, the second rectangle skipped or tested with the
first's bounds, a colour taken without the global, from `DAT_007a2858` or the
sibling's `0x13e`, a flag dropped, zeroed, sent to the other global or written on
a miss, a sound or a clear-clicks call dropped or predicted, the wrong sound id or
stack words, the record's two stores dropped, zeroed or moved, a returned 0 or
another callee's word, a register not pushed or not restored, a wrong ESP - and
prints one `caught` line per defect it plants.
`FUN_004602e0` (0x4602e0..0x4603d4, 245 bytes, 67 instructions, read
2026-12-05) is the second row of `tools/emu/frame_click_hit.py`, which holds one
`SPECS` row per helper and answers a distinct word per hooked call: `0x468730`
and `0x468740` with 0 stack words, `0x4b9a00` with the 3 it pops, `0x44da70` with
0 and `0x420290` with the 1 it pops, and the slots of the row say which answer
word belongs to which callee, so a call moved to another site is another event.
It compares those call logs, the 0x40 bytes from entry ESP - 0x30 to entry ESP +
0x10 planted as a sentinel pattern (on the gate path the `0x420290` return address
at entry ESP - 0x18, the record word at -0x14, `EDI`, `EBX`, `ESI` and `EBP` at
-0x10..-0x04; on the clear path the return address at -0x10, the record word at
-0x0c and `ESI`, `EBP` at -0x08 and -0x04, so -0x14 keeps the sentinel), plus the
return address and the argument word at and above the entry ESP; the 0x40 bytes of
the record with 0x10 sentinel bytes on each side, of which both paths write `+0x18`
and `+0x1c`; the seven globals `DAT_007a2858` and `DAT_007a285c` (read only) and
`DAT_007a5248` (planted with the case's gate word), `DAT_007a524c`,
`DAT_007a5250`, `DAT_007a5258` and `DAT_007a525c` (planted with the sentinel and
read after the call, before they are restored); EAX, EBP, EBX, ESI, EDI, EIP and
the ESP the `ret 4` leaves. The fixed cases run the same nine pairs of rectangle
globals as the row above, on both sides of each of the four tests inclusive, with
the gate at 0 and at 1, and three pairs of their own - a hit of the first alone, a
hit of the second alone and both on their right bounds - since the second
rectangle is tested whatever the first did; the random cases put the cursor inside
a rectangle three quarters of the time and the gate non-zero seven eighths.
`--mutation-check` prints one `caught` line per defect it plants: the gate read
the other way or from the wrong global, the two zeroed words dropped or taken from
the gate, a flag dropped, zeroed or sent to the other global or written on a miss,
the gate word kept on a hit, one zeroed or written on a miss, the second
rectangle skipped, tested with the first's bounds or tested only on a miss of the
first, the sibling's width or band, the two offsets swapped, a cursor or a clear
or a thunk call dropped or predicted at another site, the record's two stores
dropped, zeroed or moved, a returned 0 or another callee's word, a register not
stored or not restored, and a wrong ESP.

`FUN_004603e0` (0x4603e0..0x460416, 55 bytes, 11 instructions, read 2026-12-05)
is the third row of `tools/emu/frame_click_hit.py`. It answers the clear clicks
with one word and the thunk with another, and compares those two call logs, the
0x30 bytes from entry ESP - 0x20 to entry ESP + 0x10 planted as a sentinel
pattern (the `0x420290` return address at entry ESP - 0x0c, the record word at
-0x08, `EBP` at -0x04, the return address and the argument word at and above the
entry ESP, and the sentinel kept below -0x0c, where the clear clicks' return
address is written and then overwritten), the 0x40 bytes of the record with 0x10
sentinel bytes on each side, the seven globals (`DAT_007a2858` and
`DAT_007a285c` planted with the case's words and read back unchanged, since this
helper reads neither; `DAT_007a5248` and `DAT_007a5258` planted with the sentinel
and read after the call, before they are restored; `DAT_007a524c`,
`DAT_007a5250` and `DAT_007a525c` planted with the sentinel and read back
unchanged), EAX, EBP, EBX, ESI, EDI, EIP and the ESP the `ret 4` leaves. The
helper holds no test, so the fixed cases enumerate the two globals over 0, 1,
0x7fffffff, 0x80000000 and 0xffffffff against three pairs of answer words, and the
random cases run over the whole dword; `--mutation-check` prints one `caught` line
per defect it plants: a flag dropped, zeroed, sent to the other global or taken
from it, a sibling's word stored at `DAT_007a524c`, a clear or a thunk call
dropped or predicted at another site, the record's two stores dropped, zeroed or
moved, a returned 0 or the clear clicks' word, `EBP` not stored or not restored,
a register the helper does not touch expected from a call, and a wrong ESP.
