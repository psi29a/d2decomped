# SOURCE: the frame's cel release — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-05, read from
the local disassembly. The helper below releases the three image words the frame
draw helpers of [src-frame-draw.md](src-frame-draw.md) read (`DAT_007a523c` and
`DAT_007a5244` in `frame_pair_draw`, `DAT_007a5240` in `frame_single_draw`) and
ends on the tail `JMP` to `0x454740`. Its two callees have no names.tsv row, so
they are cited by address: `0x478a00` (the cel release, the pointer in `ECX`,
which [mpq-archives.md](mpq-archives.md) lists as calling `0x601a50` and
`0x40b3c0`) and `0x454740`, the function it tail jumps to, which
[ui-module-frontier.md](ui-module-frontier.md) and [palette.md](palette.md) also
name. Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00460430` | `frame_cels_release` | No stack word is read: the function takes no argument of its own and pushes nothing, so the tail `JMP` to `0x454740` finds the caller's return address at the entry ESP and the words the caller pushed above it untouched. `ECX` and `EDX` carry nothing in. The three words `DAT_007a523c`, `DAT_007a5244` and `DAT_007a5240` are taken in that order, which is not the address order, and each is tested against 0 with `TEST`/`JZ`: a non-zero word goes to `0x478a00` in `ECX` (a plain `RET`, so no stack words) and the word then takes the constant 0, while a 0 word is neither released nor written. The third block's `MOV ECX,[0x7a5240]` runs whatever that word is, so `ECX` holds it at the tail `JMP`, and `EBX`, `ESI`, `EDI` and `EBP` are untouched. EAX is the answer of the tail `0x454740`. XrefsTo: 3 unconditional calls, from 0x46058c, 0x46062c and 0x460725, all in (no func) (2026-12-05). Run: `cd tools/emu && .venv/bin/python frame_cels_release.py --exe "$D2_GAME_EXE" --mutation-check` | not compared |

`FUN_00460430` (0x460430..0x46047f, 80 bytes, 16 instructions, read 2026-12-05)
is run by `tools/emu/frame_cels_release.py`, which hooks `0x478a00` with the 0
stack words it pops and `0x454740`, the tail jump's target, with the 0 stack words
the oracle gives it; each answers one word of the case, and the release log carries
the return address each call is entered with, the pointer in `ECX` and the word it
answered, while the tail log carries the return address, the ESP and `ECX` it is
entered with. It compares those two logs, the 0x20 bytes from entry ESP - 0x10 to
entry ESP + 0x10 planted as a sentinel pattern (the function pushes nothing, so
the only slot it writes is the one below the entry ESP, where the last release
call leaves its return address: `0x460471`, or `0x460458` when the third word is
0, `0x46043f` when the second and the third are, and the sentinel when all three
are; the entry ESP holds the return address the oracle planted and the two words
above it keep the words the case pushed), the 11 dwords `0x7a5234..0x7a525c`
planted as one block - the three released words with the case's values, the
neighbour `DAT_007a5238` and the five words `DAT_007a5248..0x7a525c` with the
sentinel, all read after the call and before they are restored - EAX, ECX, EBP,
EBX, ESI, EDI, EIP and the ESP the tail jump leaves. The fixed cases enumerate the
three words over 0, 1, 0x7fffffff, 0x80000000 and 0xffffffff, which puts both
sides of each of the three tests and the case of no release at all, and the random
cases take one word of three to 0 one time in sixteen. `--mutation-check` prints
one `caught` line per defect it plants: the blocks taken in the address order or
one of them skipped, a call entered at another site, a release answered by another
call or handed the wrong pointer, a call predicted for a 0 word, a word not
zeroed, zeroed with 1, zeroed with the first word's value or the neighbour
zeroed with it, the return-address slot not written, an argument word dropped, the
tail call dropped or entered at another ESP or with the wrong `ECX`, a returned 0
or another callee's word, `ECX` left holding the incoming value or the first word,
a register the function does not touch expected from a call, and a wrong ESP.