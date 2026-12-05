# SOURCE: the client player's slot 8 and a panel — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-05, read from
the local disassembly. The helper below takes the client player, reads one body
slot of its inventory, tests that slot's item and turns a panel on. Its callees
`0x63bde0`, `0x629bb0` and `0x455f20` have no names.tsv row, so they are cited by
address: `0x63bde0` is the item of an inventory slot (`docs/research/re/drops.md`
and `weapon-switch.md` call it with an inventory and a slot), `0x629bb0` is an
item's ItemTypes test (`drops.md` calls it with an item and a row), and `0x455f20`
is the panel switch that `ui-small-frontier.md` and `chat_history.md` describe
(`ECX` the panel, `EDX` its mode, one stack word that it pops). `0x463dd0` is
`client_player` (names.tsv). Re-check with `tools/ghidra/fn.py <address>`. The
**d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00468f00` | `slot8_item_panel` | No stack word is read and nothing is stored. `0x463dd0` (`client_player`) answers the player; a 0 answer returns. Otherwise the word at `+0x60` of the player (its inventory) is passed as the first argument and the slot `8` as the second to `0x63bde0` (arguments on the stack, cleaned by the callee, ret 8); a 0 answer returns. That item is passed as the first argument, with the ItemTypes row `0x13` as the second, to `0x629bb0` (arguments on the stack, cleaned by the callee, ret 8); a 0 answer returns. The last step calls `0x455f20` with `ECX` `0x1f` (`LEA ECX,[EDX + 0x1d]` with `EDX` 2), `EDX` 2 and one stack word 0, which the callee pops (ret 4). The value returned is the answer of the last call the path ran: 0 on each of the three exits, the panel call's answer on the one that reaches the end. `XrefsTo 0x468f00` on 2026-12-05 lists two references, `0x488eee` in `FUN_00488ec0` and `0x489d80` in `FUN_00489d70`, both an unconditional call at the target function's own first instruction. | not ported |

`FUN_00468f00` (0x468f00..0x468f34, 52 bytes, 19 instructions, the count the
Ghidra `Disasm` run of 2026-12-05 printed) is run by
`tools/emu/slot8_item_panel.py`:

```
cd tools/emu
.venv/bin/python slot8_item_panel.py --exe "$D2_GAME_EXE" --count 500
.venv/bin/python slot8_item_panel.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

The oracle hooks `0x463dd0` with the 0 stack words it pops, `0x63bde0` with the 2
it pops, `0x629bb0` with the 2 it pops and `0x455f20` with the 1 it pops; each
answers one word of the case and records the return address it is entered with
together with the arguments and `ECX`/`EDX` it is entered with, so the slot, the
ItemTypes row, the panel and its mode are checked as events and not assumed.
Three player blocks are planted, each 0x68 bytes with its inventory word at
`+0x60` and the sentinel elsewhere, and `0x463dd0` answers one of them or 0; the
three blocks are read back after the call, so a write into a player shows. The
oracle compares that event log with the 0x20 bytes from entry ESP - 0x10 to entry
ESP + 0x10 planted as a sentinel pattern (each callee pops the words its caller
pushed, so ESP is back at the entry ESP between the calls, and what is left below
it is `0x468f05` at entry ESP - 4 with no player; `0x468f14`, the inventory word
and `8` at entry ESP - 0xc, - 8 and - 4 with an empty slot; `0x468f20`, the item
and `0x13` in those three words with a failing type test; and the stale
`0x468f20`, `0x468f33` and the panel's stack word 0 on the panel path), EAX, EBP,
EBX, ESI, EDI, EIP and the ESP the `RET` leaves. The fixed cases put 0 and 1 at
the bottom of the dword range and 0x7fffffff, 0x80000000 and 0xffffffff above
each of the three tests, on each of the three blocks, which reaches the null
player, the empty slot, the failing type test and the panel path; the random cases
take one of four to no player, one slot in four to nothing and one type test in
four to 0. `--mutation-check` prints one `caught` line per defect it plants: a
call predicted on a path that stops before it, the slot `7` for `8`, the ItemTypes
row `0x33` for `0x13`, the panel `0x1e` for `0x1f`, the mode 1 for 2, a stack word
1 for 0, the inventory word taken from a sibling block or at another offset, a
returned 0, the incoming EAX, one of the earlier answers, a call entered at a
sibling site, a pushed word dropped or taken from the sibling slot, a word written
below the window or into a player block, an ESP that leaves the words behind or
cleans them, and a saved register not kept.

Re-check the reading with `python3 tools/ghidra/fn.py 00468f00`. The counts above
come from `python3 tools/gaps.py` (2026-12-05) and from the Ghidra runs named
with their date.