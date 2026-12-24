# The storm slot setter, `FUN_00415f90`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x415f90 0x415fb0`, `Disasm 0x406870 0x4068a4`,
`Disasm 0x405c50 0x405c78` and `XrefsTo 0x415f90` / `XrefsTo 0x708350` on
2026-12-22. The oracle is `tools/emu/storm_set_708350.py`, a `_leaf_rig` run over
the fifteen code bytes with one stack word:

```sh
cd tools/emu && .venv/bin/python storm_set_708350.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00415f90` | `storm_set_708350` | Fifteen bytes: a stdcall setter — the frame saves EBP, its one stack word goes into 0x708350 and comes back in EAX, then `RET 4`; a `cc` up to 0x415fa0 | no counterpart found for this setter; `storm_options_setup` itself is ported (gamedata_load.cpp) |

## The fifteen bytes

```
PUSH EBP                       ; 55
MOV EBP,ESP                    ; 8b ec
MOV EAX,[EBP+8]                ; 8b 45 08
MOV [0x00708350],EAX           ; a3 50 83 70 00
POP EBP                        ; 5d
RET 4                          ; c2 04 00
```

then one `cc`. The slot's only write is here (XrefsTo 0x708350, 2026-12-22) and
its only read the request scheduler `FUN_0041a450`, whose storm-file.md:253 row
says "When `0x708350` is 0 or the request's +0x30 is set, it becomes `next`" —
the disassembly at 0x41a4bf confirms the zero test gates that path. The single
call site is `d2d_storm_options_setup` (`FUN_00406870`, names.tsv) at 0x406896,
which pushes its own EDX; upstream in `FUN_00405c30` that EDX is zeroed
(`XOR EDX,EDX` at 0x405c5e), so the boot path stores zero. Its siblings in this
band are the same shape: `FUN_00415f70` stores into DAT_00779058 and returns 1,
and names.tsv already carries `storm_set_77904c` and `set_7c933c` as setters of
their slots — this function's name follows that family.

## Caller

XrefsTo on 2026-12-22 lists one site: `d2d_storm_options_setup` (frontier-ring.md:205,
ported in components/game/gamedata/gamedata_load.cpp) at 0x406896. The port
carries the setup itself; grepping the C++ tree finds no counterpart of this
slot's setter.

## The oracle

The `_leaf_rig` run passes one stdcall stack word and expects it stored at
DAT_00708350 and returned in EAX, with EBP saved and restored by the frame, the
argument popped by `RET 4`, ECX and EDX untouched. The fixed edges vary the word
across 0, 1, the unsigned max, 2 and the sign edge, so a wrong stored value or a
missed cleanup differ. The four generated mutations ('flip result bit', 'wrong
stack cleanup', 'missing store 1/1', 'wrong value 1/1') are caught at the default
count and at `--count 1` (2026-12-22).