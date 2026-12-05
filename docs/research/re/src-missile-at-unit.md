# SOURCE: a client missile from a unit's position words — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-05, read from
the local disassembly. The helper below takes a unit in `ECX`, reads two words
from it and makes a client missile with `0x4cdb40`,
which [missiles.md](missiles.md) describes as the missile maker (`ECX` a unit,
`EDX` the missile id, four stack words that it pops, ret 0x10) and which has no
names.tsv row, so it is cited by address. The other three callees have rows:
`0x463de0` is `client_player_b` and `0x6488c0` / `0x648900` are `path_get_x` and
`path_get_y` (names.tsv). `FUN_0046b3c0` (`client_spawn_at_unit_19`,
missiles.md "Client unit spawn at a unit's spot") is the same shape with a tag
after the call. Re-check with `tools/ghidra/fn.py <address>`. The **d2d** column
is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0046ba90` | `client_missile_at_unit_15b` | `ECX` is the unit and nothing else is passed in; `0x463de0` (`client_player_b`) answers the client player. The dword at `+0` of the unit is its type, and the test `type == 2, or type > 3 and type <= 5` (the types 2, 4 and 5) runs twice, once per position word. On that arm both words come from the unit's data block at `+0x2c`: `EDI` takes the word at `+0x10` and `EAX` the word at `+0xc`, with no null check on the block. On the other arm (the types 0, 1, 3 and anything above 5, signed) the block is read: a null block gives 0 for both words, otherwise `EDI = path_get_y(block)` (`0x648900`) and `EAX = path_get_x(block)` (`0x6488c0`). Then `PUSH 1`, `PUSH 0`, `PUSH EDI`, `PUSH EAX` and a call to `0x4cdb40` with `ECX` the client player (not the unit) and `EDX` `0x15b`: the arguments are on the stack, cleaned by the callee (ret 0x10). The value returned is that call's answer. `XrefsTo 0x46ba90` on 2026-12-05 lists one reference, `0x4ad356`, an unconditional call in no function. | not ported |

`FUN_0046ba90` (0x46ba90..0x46bb08, 120 bytes, 52 instructions, the count the
Ghidra `Disasm` run of 2026-12-05 printed) is run by
`tools/emu/missile_at_unit.py`:

```
cd tools/emu
.venv/bin/python missile_at_unit.py --exe "$D2_GAME_EXE" --count 500
.venv/bin/python missile_at_unit.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The oracle keeps one row of `SPECS` per traced function (its address, its name
and the missile id) and the four call sites as offsets from the first
instruction, so a further row is added by adding a tuple. The two siblings
`FUN_0046bb10` and `FUN_0046bb90`, whose bodies differ from this one only in the
`EDX` constant (`0x161` and `0x16b`), are the next queue items and have no row
yet. The oracle hooks `0x463de0` with the 0 stack words it pops, `0x648900` and
`0x6488c0` with the 1 each pops and `0x4cdb40` with the 4 it pops; each answers
its own word of the case and records the return address it is entered with with
the path pointer, the arguments and `ECX`/`EDX` it is entered with, so the unit
passed to the maker, the missile id and the four words are checked as events.
It plants a unit block (0x40 bytes, the type at `+0`, the data pointer at
`+0x2c`) and a data block (0x20 bytes, the two position words at `+0xc` and
`+0x10`) and reads both back after the call, so a write into either shows. It
compares that with the 0x30 bytes from entry ESP - 0x20 to entry ESP + 0x10
planted as a sentinel pattern: the saved `EDI`, `ESI` and `EBX` come back at
entry ESP - 0xc, - 8 and - 4, the entry ESP holds the return address the oracle
planted, and the four words of the missile call are still below them in the order
the callee receives them (`EAX` the `+0xc` word, `EDI` the `+0x10` word, then 0
and 1) at entry ESP - 0x1c, - 0x18, - 0x14 and - 0x10, with the call's return
address `0x46bb04` at - 0x20. It also compares EAX, EBP, EBX, ESI, EDI, EIP and
the ESP the `RET` leaves, which is the entry ESP + 4 because the maker pops the
four words itself. The fixed cases put the type at 0, 1, 2, 3, 4, 5, 6,
0x7fffffff and 0x80000000, each with a data block and, on the arm that does not
read one, with a null block, so both arms of both tests are reached inclusive;
the random cases draw the type from that domain or from anywhere in the dword
range and take the null block a time in eight. `--mutation-check` prints one
`caught` line per defect it plants: the two arms exchanged, the type 3 or the
type 6 moved to the data arm, the two position words exchanged or read at another
offset, a getter call predicted for a null block, 1 answered for a null block,
the two getters' answers exchanged, the unit passed to the maker instead of the
client player, a sibling's missile id, the four words exchanged or given another
value, the maker call dropped or entered at another site, a pushed word dropped,
exchanged or given another value, a saved word dropped, a word written below the
window or into a block, a returned 0, the incoming EAX, one of the position
words, and an ESP that leaves the four words behind or cleans them.

Re-check the reading with `python3 tools/ghidra/fn.py 0046ba90`. The counts above
come from `python3 tools/gaps.py` (2026-12-05) and from the Ghidra runs named
with their date.