# SOURCE: the client frame's click test — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-05, read from
the local disassembly. The helper below sits right after the frame draw helpers of
[src-frame-draw.md](src-frame-draw.md): its two rectangles start at the same
`DAT_007a2858` offsets those helpers draw at (`+ 0xce` and `+ 0x152`) and its band
is measured from the same `0x136 - DAT_007a285c` colour. Its five callees have no
names.tsv row, so they are cited by address: `0x468730` and `0x468740` (the
cursor x and y, the pair `minipanel_row_hit` `FUN_0047f210` reads too),
`0x4b9a00` (the sound start, `ECX` the id, three stack words the callee pops),
`0x44da70` (the clear clicks, which `tools/emu/d2common_inventory_ui.py` calls by
that name) and `0x420290` (the record's thunk, one stack word the callee pops).
Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004601f0` | `frame_click_hit` | One stack word `record` (argument on the stack, cleaned by the function, `ret 4`), read through `[ebp+8]`; `ECX` and `EDX` carry nothing in, and `EBP`, `EBX`, `ESI` and `EDI` are pushed and popped again. `EDI` takes `DAT_007a2858 + 0xce` and `ESI` takes `0x136 - DAT_007a285c`, both unsigned; the cursor x comes from `0x468730` (a plain `RET`) and the y from `0x468740`. The first rectangle is hit when the signed x runs from `DAT_007a2858 + 0xce` to that plus `0x60` and the signed y from `0x136 - DAT_007a285c - 0x20` to `0x136 - DAT_007a285c`, both bounds included (`CMP` with `JL` and `JG`), and a hit stores 1 at `DAT_007a524c`. When the first misses, the same four tests run on `DAT_007a2858 + 0x152` and a hit stores 1 at `DAT_007a5250` instead. On either hit 1 goes to `DAT_007a5248`, then `0x4b9a00` runs with `ECX` 4 taken by `LEA ECX,[EDX+4]` with `EDX` cleared, and the three stack words 0 that the callee pops, then `record + 0x18` takes 1 and `record + 0x1c` takes 0 and `0x420290` runs with the record as its one stack word. A miss of both runs `0x44da70` (the clear clicks, a plain `RET`) instead of that block and the same two stores follow with the constant 1 at `record + 0x18`. EAX is the answer of `0x420290`, the four registers come back from the `POP`s and the call leaves the entry ESP + 8. XrefsTo: 0 (2026-12-05). Run: `cd tools/emu && .venv/bin/python frame_click_hit.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |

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