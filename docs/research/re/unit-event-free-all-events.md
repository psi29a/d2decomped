# The unit event list teardown, `FUN_005c0a90`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x5c0a90 0x5c0ad0` on 2026-12-14.  The oracle is
`tools/emu/unitevent_free_all_events.py`; it runs game.exe's own code with no
files and no MPQs:

```sh
cd tools/emu && .venv/bin/python unitevent_free_all_events.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005c0a90` | `unitevent_free_all_events` | Fastcall ECX the game, EDX the unit.  A null unit returns; otherwise each node of the list at the unit's `+0x90` goes to the allocator's free with the pool at `[game+0x1c]`, then the head is set to 0 | not ported |

## `FUN_005c0a90` (`unitevent_free_all_events`)

61 bytes:

```
005c0a90  PUSH EBX
005c0a91  MOV  EBX,EDX                  ; the unit
005c0a93  TEST EBX,EBX
005c0a95  PUSH EDI
005c0a96  MOV  EDI,ECX                  ; the game
005c0a98  JZ   0x005c0aca               ; no unit: nothing to do
005c0a9a  MOV  EDX,dword ptr [EBX + 0x90]
005c0aa0  TEST EDX,EDX
005c0aa2  JZ   0x005c0ac0               ; empty list: skip the walk
005c0aa4  PUSH ESI
005c0aa5  MOV  ECX,dword ptr [EDI + 0x1c]   ; the pool
005c0aa8  MOV  ESI,dword ptr [EDX + 0x1c]   ; the next node, read first
005c0aab  PUSH 0x0
005c0aad  PUSH 0x3d
005c0aaf  PUSH 0x6e2ffc                 ; ".\UNIT\SUnitEvent.cpp"
005c0ab4  CALL 0x0040b480               ; the allocator's free(pool, node, file, line, 0)
005c0ab9  TEST ESI,ESI
005c0abb  MOV  EDX,ESI
005c0abd  JNZ  0x005c0aa5
005c0abf  POP  ESI
005c0ac0  MOV  dword ptr [EBX + 0x90],0x0
005c0aca  POP  EDI
005c0acb  POP  EBX
005c0acc  RET
```

The free is `FUN_0040b480` with the pool in `ECX`, the node still in `EDX` — the
next pointer is already in `ESI` — and three stack words, `RET 0xc`, as
[combat.md](combat.md):1239 and [collision.md](collision.md):4242 describe it.
`DumpBytes 0x6e2ffc 0x6e3060 0x20` on 2026-12-14 shows the string
`.\UNIT\SUnitEvent.cpp` followed by a NUL, so `0x3d` is the source line.

The head is cleared on both the walk and the empty-list path; only the null unit
skips it.  The list at `+0x90` is the general queued-event list
[combat.md](combat.md):512 describes, whose nodes carry a queue number, an owner
key and a skill, and this is its teardown: "UNITEVENT_FreeAllEvents,
FUN_005c0a90 (game, unit) ... Its only caller is `FreeServerUnit`".

Callers (XrefsTo, measured 2026-12-14): one site, `FUN_00555600` at `0x555733`,
an unconditional call.

## The oracle

`tools/emu/unitevent_free_all_events.py` hooks `FUN_0040b480` with a recording
stand-in that pops the three stack words, so nothing is really released, and
fills a game block, a unit block and one block per node with a sentinel byte.  A
second chain of nodes sits behind the game block's `+0x90` and a different word
at the unit's `+0x1c`, so a wrong source for the head or the pool has a value to
collide with.  Each case checks the event log — the pool, the node, the file, the
line and the flag of each free, in order — the head word after the call, the node
blocks byte for byte, the callee-saved `EBX`, `ESI` and `EDI`, the `ESP` the
`RET` leaves and `EIP` at the return sentinel.

The six fixed cases hold a null unit, an empty list, chains of one, three and
five nodes, and a four-node chain whose decoy word at `+0x20` points two nodes
ahead.  The random cases draw a null unit a fifth of the time, a chain length of
0 to 5 and a decoy step of 0 or 2.  Ten mutants are planted in the model:
`head_read_from_the_game`, `pool_read_from_the_unit`, `empty_list_frees_once`,
`loop_stops_after_the_first`, `next_offset_is_twenty`, `free_takes_the_next_node`,
`free_line_wrong`, `free_file_wrong`, `free_flag_wrong` and `head_not_cleared`.
The run prints `ok: 32 cases for FUN_005c0a90 unitevent_free_all_events`, one
`caught FUN_005c0a90.<claim>` line per mutant and `mutants ok`; `--count 1` gives
the six fixed cases with the same ten mutants.