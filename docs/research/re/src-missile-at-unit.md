# SOURCE: a client missile from a unit's position words — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-05, read from
the local disassembly. The helpers below each take a unit in `ECX`, read two words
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
| `FUN_0046b710` | `countess_death_mist` | `ECX` the dying unit (kept in `EDI`), plain `RET`. Looks for object 0x173 (objects.txt `LargeChestR`, 371, her treasure chest) in the unit's room (`FUN_0065a620(FUN_00620bb0(unit), 2, 0x173)`). With one, the spot is the chest's two position words, read with the same type test as the rows below; without, the unit's, each minus 0xf (`LEA EBX,[EAX-0xf]`, `LEA ESI,[EAX-0xf]`). Then a zeroed 0x5c-byte block goes to `FUN_004cd540` (missiles.md: flags `0x420` at `+0`, the unit at `+4` and `+8`, Missiles.txt 0x123 `towermist` at `+0x10`, the spot at `+0x1c` / `+0x20`, 1 at `+0x30`), and `0x4cdb40` makes 0x14c `towerchestspawner` (`ECX` the unit, the spot, 0, 1); a missile made gets `FUN_0064a760(missile, 0)`. Its one call is `0x4ad344` in the questcomplete mod's death hook `0x4ad2f0` (unit-sounds.md), for class 0x2d (`corruptrogue3`, the Countess's base) in mode 0; that hook's table at `0x4ad444` / `0x4ad428` also sends Andariel (0x9c) to `FUN_0046ba50` and Radament (0xe5) to `FUN_0046ba90` | ported: `Fight::quest_death` lays both, visual only; their client do 25 / 30 in `missiles_update` (`tests/game/test_countess_mist.cpp`). The server's own spawner is `rules::TowerQuest`'s |
| `FUN_0046ba90` | `client_missile_at_unit_15b` | `ECX` is the unit and nothing else is passed in; `0x463de0` (`client_player_b`) answers the client player. The dword at `+0` of the unit is its type, and the test `type == 2, or type > 3 and type <= 5` (the types 2, 4 and 5) runs twice, once per position word. On that arm both words come from the unit's data block at `+0x2c`: `EDI` takes the word at `+0x10` and `EAX` the word at `+0xc`, with no null check on the block. On the other arm (the types 0, 1, 3 and anything above 5, signed) the block is read: a null block gives 0 for both words, otherwise `EDI = path_get_y(block)` (`0x648900`) and `EAX = path_get_x(block)` (`0x6488c0`). Then `PUSH 1`, `PUSH 0`, `PUSH EDI`, `PUSH EAX` and a call to `0x4cdb40` with `ECX` the client player (not the unit) and `EDX` `0x15b`: the arguments are on the stack, cleaned by the callee (ret 0x10). The value returned is that call's answer. `XrefsTo 0x46ba90` on 2026-12-05 lists one reference, `0x4ad356`, an unconditional call in no function. | not ported |
| `FUN_0046bb10` | `client_missile_at_unit_161` | The same body at `0x46bb10..0x46bb88`: `ECX` is the unit and nothing else is passed in, `0x463de0` (`client_player_b`) answers the client player, and the type test `type == 2, or type > 3 and type <= 5` runs once per position word. On that arm both words come from the unit's data block at `+0x2c` (`EDI` the word at `+0x10`, `EAX` the word at `+0xc`); on the other arm the block is read through `path_get_y` (`0x648900`) into `EDI` and `path_get_x` (`0x6488c0`) into `EAX`, a null block giving 0 for both. Then `PUSH 1`, `PUSH 0`, `PUSH EDI`, `PUSH EAX` and `0x4cdb40` with `ECX` the client player and `EDX` `0x161`: the arguments are on the stack, cleaned by the callee (ret 0x10). The value returned is that call's answer. `XrefsTo 0x46bb10` on 2026-12-05 lists no reference. | not ported |
| `FUN_0046bb90` | `client_missile_at_unit_16b` | The same body again, at `0x46bb90..0x46bc08`: `ECX` the unit and nothing else in, `0x463de0` (`client_player_b`) for the client player, the type at the unit's `+0` tested as `type == 2, or type > 3 and type <= 5` once per position word (the types 2, 4 and 5 take both words from the block at `+0x2c`, `EDI` the word at `+0x10` and `EAX` the word at `+0xc`; the other types read that block through `path_get_y` (`0x648900`) and `path_get_x` (`0x6488c0`), 0 for a null block), then `PUSH 1`, `PUSH 0`, `PUSH EDI`, `PUSH EAX` and `0x4cdb40` with `ECX` the client player and `EDX` `0x16b`: the arguments are on the stack, cleaned by the callee (ret 0x10). The value returned is that call's answer. `XrefsTo 0x46bb90` on 2026-12-05 lists one reference, `0x4ad368`, an unconditional call in no function. | not ported |

`FUN_0046ba90` (0x46ba90..0x46bb08), `FUN_0046bb10` (0x46bb10..0x46bb88) and
`FUN_0046bb90` (0x46bb90..0x46bc08) are 120 bytes and 52 instructions each, the
count the Ghidra `Disasm` runs of 2026-12-05 printed, and the three are run by
`tools/emu/missile_at_unit.py`:

```
cd tools/emu
.venv/bin/python missile_at_unit.py --exe "$D2_GAME_EXE" --count 500
.venv/bin/python missile_at_unit.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The oracle keeps one row of `SPECS` per traced function (its address, its name
and the missile id) and the four call sites as offsets from the first
instruction, so a further row is added by adding a tuple. The two other rows are
`FUN_0046bb10` and `FUN_0046bb90`, their bodies differing from `FUN_0046ba90`'s
only in the `EDX` constant (`0x161` and `0x16b`), and the missile-id defect takes
the id of another row. The oracle hooks `0x463de0` with the 0 stack words it pops, `0x648900` and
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
client player, another row's missile id, the four words exchanged or given another
value, the maker call dropped or entered at another site, a pushed word dropped,
exchanged or given another value, a saved word dropped, a word written below the
window or into a block, a returned 0, the incoming EAX, one of the position
words, and an ESP that leaves the four words behind or cleans them.

Re-check the readings with `python3 tools/ghidra/fn.py 0046ba90`,
`python3 tools/ghidra/fn.py 0046bb10` and `python3 tools/ghidra/fn.py 0046bb90`. The counts above
come from `python3 tools/gaps.py` (2026-12-05) and from the Ghidra runs named
with their date.