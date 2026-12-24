# The state-word-is-not-two predicate, `FUN_00492c10`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x492c10 0x492c40` and `XrefsTo 0x492c10` / `XrefsTo 0x7beecc`
on 2026-12-22. The oracle is `tools/emu/show_portraits_not_two.py`, a
`_leaf_rig` run over the thirteen code bytes with one seeded input word:

```sh
cd tools/emu && .venv/bin/python show_portraits_not_two.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00492c10` | `show_portraits_not_two` | Thirteen bytes: zeroes EAX, compares the word at 0x7beecc with 2 and sets AL to their difference — one when the state word is anything but 2, else zero; then three `cc` | the port keeps DAT_007beecc as the Z key's `portraits_hidden` bool (draw.cpp:948, update.cpp:357) with no value-2 gate (not compared) |

## The thirteen bytes

```
XOR EAX,EAX                    ; 33 c0
CMP dword ptr [0x007beecc],2   ; 83 3d cc ee 7b 00 02
SETNE AL                       ; 0f 95 c0
RET                            ; c3
```

then three `cc` up to 0x492c20 where the next function starts. No register but
EAX is written and no stack word is read: the whole function is `[DAT_007beecc]
!= 2` as a 0/1 answer. net-packets.md:868 names DAT_007beecc the Show Portraits
toggle (string 0xf8e), and draw.cpp:948 of d2d keeps the same slot's role behind
the Z key; automap_scroll.py already hooks this address and feeds it a portraits
state. The value is not a plain boolean inside game.exe: the one write found
(XrefsTo 0x7beecc, 2026-12-22) stores 0 at 0x4939bb in FUN_004939b0 before a
message box, another reader compares against 0 at 0x493b87 (FUN_00493b50), and
the automap drawing's inline test repeats the one here at 0x493340.

## Callers

XrefsTo on 2026-12-22 lists four sites over two callers, neither carrying a
names.tsv row: three calls in FUN_00457520 (0x457521, 0x457539, 0x45757a) — the
mini map's box, per automap.md:184 and :447 — and one in FUN_00459440 at
0x45968e, the automap drawing (automap.md:174), where the answer picks between
two fade constants (`NEG`/`SBB`/`AND 0x60`/`SUB 0x15`).

## The oracle

The `_leaf_rig` run seeds the one input word at 0x7beecc and expects the model's
answer (one off 2, zero on it) with EAX as the only changed register, no stores
and a plain `RET`. The fixed edges put the word at 0, 1, the unsigned max, 2 —
the equality case itself — the sign edge and small values, so a stuck-one or a
reversed test differ. Both required mutations ('flip result bit', 'wrong stack
cleanup') are caught at the default count and at `--count 1` (2026-12-22).