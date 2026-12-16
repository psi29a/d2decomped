# State stat apply `FUN_004d9d70`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x4d9d70..0x4d9e54` with Ghidra headless (`Disasm`) on 2026-12-15. `XrefsTo 0x4d9d70` lists two
call sites: `0x45ef1b` in `FUN_0045ee20` and `0x45f0c1` in `FUN_0045efa0`.

```sh
cd tools/emu
.venv/bin/python state_stat_apply.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004d9d70` | `state_stat_apply` | unit in `ECX`, a stat list in `EDX`, `RET 0x10` with the state, the stat, the value and the param: writes one ItemStatCost stat into the unit's stat list for that state, making the list on the spot when the caller brought none and `FUN_006256b0` finds none, and answers that list | no counterpart found in the tree |

## The list

A null unit answers 0 at `0x4d9d7e` without another call. A local starts at 0, or at 4 when the
stat is `0xac` (`0x4d9d8c..0x4d9d9b`).

A list handed down in `EDX` is used as it stands (`0x4d9da2`). Otherwise `FUN_006256b0(unit, state)`
looks the state's list up (`0x4d9da6..0x4d9dab`). A list that comes back feeds the local through
`FUN_00625d00(list, stat, param)` (`0x4d9ddc..0x4d9de7`), the stat getter the item code reaches
through the same thunk (item-prop-stat-fill.md). With none, `FUN_006251f0(0, 0, 0, unit+0, unit+0xc)`
builds one (`0x4d9db6..0x4d9dc5`), `FUN_006252d0(list, state)` sets its state word
(`0x4d9dca..0x4d9dcc`) and `FUN_00626e10(unit, list, 1)` hangs it on the unit
(`0x4d9dd1..0x4d9dd5`) — the attach and detach pair bugs.md #53 covers.

`FUN_00627150(list, stat, value, param)` writes the stat at `0x4d9df4`; names.tsv already carries
it as `stat_list_set(list, stat, value, layer)`, and drops.md:445 shows `FUN_00534c70` using it the
same way for a start item's stat.

## The alignment stat

Stat `0xac` (172) then goes to `FUN_00463c00` with the unit in `ECX`, the local as its old byte in
`DL` and the value pushed (`0x4d9e01..0x4d9e0a`). collision.md documents `FUN_00463c00` as the
monster allegiance byte, and names this function as its only caller. net-packets.md's 0xaa capture
is the same stat: "player 0x61, state 105 (alignment) with stat 172 (alignment) 2". A stat id
below 0 leaves at `0x4d9e13`.

## The rate tag

`0x4d9e15..0x4d9e47` bounds the stat by the count at `[[0x744304]+0xbd4]`, takes the row at
`[[0x744304]+0xbcc] + stat*0x144` and, when that row's `+5` byte tests against the mask byte at
`0x6ce26c`, calls `FUN_00623f50` with the unit, the tag `.\UNIT\PlrSkills.cpp` (`0x6db944`) and
line `0x5d2`. `FUN_00623f50` is the animation-rate refresh (char-select.md:255, `RET 0xc`, so the
tag and the line are its second and third arguments). The alignment stat reaches this tail too,
since `0x4d9e0f` jumps past the negative-id test. The two packet readers do the same row walk
before the call (`0x45ee98..0x45eec1`), where `+4` is the signed bit and `+8` / `+9` the send and
send-param widths (net-packets.md "States").

## Callers

`FUN_0045ee20` is packet 0xa8 (set state) and `FUN_0045efa0` is packet 0xaa (add unit's states);
net-packets.md:464 already names this function as the applier. Both hand `EDX` 0, so the lookup
and the create run from the network, and both keep the answer for the reply string they send back
(`0x45ef26`, `0x45f0cc`).

## The oracle

`tools/emu/state_stat_apply.py` hooks the list lookup, the new list, the state word, the attach,
the stat getter and setter, the allegiance byte and the rate refresh, and logs each call with its
arguments. The unit, the handed-down list, the ItemStatCost table with its count and base, the
rows and the two globals are planted, the call runs, and the model computes the ordered log and
the returned list. `--mutation-check` plants one defect per expectation and requires each to be
caught; the fixed cases carry a null unit, the handed-down list, the found list, the create, the
three alignment paths, a negative stat, a stat past the count, a null row base and the mask
gates, so `--count 1` reaches the whole list.