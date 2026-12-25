# The player waypoint record read, `FUN_00547f50`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x547f50 0x547f80`, `Disasm 0x6221a0 0x6221e0`, the four call
sites of `XrefsTo 0x547f50` and `Disasm 0x5496b0 0x5496d0` on 2026-12-22. The
oracle is `tools/emu/player_waypoint_data.py`; it runs game.exe's own code with
the player data lookup of `player_data` left native:

```sh
cd tools/emu && .venv/bin/python player_waypoint_data.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00547f50` | `player_waypoint_data` | ECX the unit or game record whose +0x6d byte is the difficulty, EDX the player; answers the dword at its player data + 0x1c + difficulty*4 and leaves the difficulty byte in ECX | no counterpart found in d2d (not compared) |

## The nineteen bytes

```
PUSH ESI                       ; 56
PUSH EDX                       ; 52
MOV ESI,ECX                    ; 8b f1
CALL player_data               ; e8 47 a2 0d 00 -> FUN_006221a0
MOVZX ECX,byte ptr [ESI + 0x6d]; 0f b6 4e 6d
MOV EAX,dword ptr [EAX + ECX*0x4 + 0x1c] ; 8b 44 88 1c
POP ESI                        ; 5e
RET                            ; c3
```

`player_data` (`FUN_006221a0`, names.tsv) takes the player as its one stack word
that `PUSH EDX` feeds, requires `[player] == 0` for its two type asserts (line
0xfb4 for a null pointer, line 0xfb6 otherwise), then answers `[player + 0x14]`;
act_hop_landing.py:64 reads that field as "the unit's +0x14 is the player data".
So the pushed word is consumed as the argument and the two pushes are undone by
`POP ESI` and the callee's `RET 4`: the function is stack-neutral towards its
callers, which matches act_hop_landing.py:16 hooking it with no stack words.

The answer is therefore the difficulty record of that player's waypoint data:
act1-end.md:729 gives "Player waypoint data = pcdata + 0x1c + difficulty(game+0x6d)*4",
and here the base 0x1c plus a four-byte scale comes straight out of the `MOV`
with the zero-extended +0x6d byte as its index. The function keeps ESI (the copy
of ECX) alive across the call and restores it, so neither the caller's pointer nor
its EDX is disturbed; the only registers left changed are EAX (the record) and ECX
(the difficulty).

## Callers

| Site | Caller | What the caller does with the answer |
|---|---|---|
| 0x5496b8 | `FUN_00549570` | The waypoint eligibility check of act1-end.md:855, which tests a bit of the returned word for the destination level (act1-end.md:867) |
| 0x57a6ae, 0x57a733, 0x57a7b6 | `FUN_00579d60` | Charsi's imbue handler (quests-act2.md:567, `tools/emu/imbue_oracle.py`) reads the same record at three of its item-kind branches |
| 0x584fea | `FUN_00584f60` | "Travel" (act1-end.md:863): it requires a set bit for the destination level before it moves the player (act1-end.md:867) |

## The oracle

`tools/emu/player_waypoint_data.py` allocates two fake records 0x20 bytes apart
plus a second one, a unit whose +0x14 points at a patterned block standing in for
the player data, and calls the function with no stack arguments. Each case writes
a difficulty byte into the record passed as ECX, refills the patterned block and
overwrites the single dword at 0x1c + difficulty*4 with a value the surrounding
pattern does not contain, then compares what the run left behind (the scratch
area under the heap allocation, the return word on the stack, EAX, ECX, EDX, EBX,
ESI, EDI, EBP and ESP) against a model built from the disassembly. The four fixed
cases use difficulties 0, 1, 2 and 255; random cases draw both from `--seed`.
Fifteen mutations are caught at the default count and at `--count 1`: a wrong
record base (0x18), scales of one and two, ignoring the difficulty, skipping the
indirection through the player data, a zeroed answer, ECX left holding its input,
each of EAX/ECX/EDX/EBX/ESI/EDI/EBP coming back wrong, the return word missing,
ESP off by four after the `RET`, and one byte written into the scratch area.