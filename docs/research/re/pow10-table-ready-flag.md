# The power-of-10 ready flag setter, `FUN_00414360`

One-line summary: builds the Storm power-of-10 table through `storm_build_pow10_table`, then sets `DAT_007788dc = 1`.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-22 with
`Disasm 0x414360 0x414378`, `XrefsTo 0x414360` (three references) and `XrefsTo 0x7788dc`
(three references). The oracle is `tools/emu/pow10_table_ready_flag.py`; it runs game.exe's
own code:

```sh
cd tools/emu && .venv/bin/python pow10_table_ready_flag.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_00414360` | `pow10_table_ready_flag` | Sixteen bytes: `call 0x4142a0`, `mov dword ptr [0x7788dc],1`, `ret`. No argument of its own; EAX hands back whatever the builder answered | no counterpart (the CRT-adjacent Storm init) |

## Disassembly

```
00414360  call 0x4142a0             ; storm_build_pow10_table (names.tsv): the 20x10 table at 0x7788e0
00414365  mov dword ptr [0x7788dc],1 ; the table is built now ...
0041436f  ret                        ; ... and nothing else happens
```

`DAT_007788dc` is that table's built flag: XrefsTo on the global lists this write plus two
reads, both lazy-initialisation guards.

## The call sites

Three sites reach it (XrefsTo, 2026-12-22). storm_init (`FUN_0041bee0`, names.tsv) tail
calls it after its two critical-section inits — source-storm-init.md documents that init as
`CALL / CALL / JMP` into this function. The two number parsers below guard it lazily with
the flag itself, and both have the same shape:

```
004144e2  CMP dword ptr [0x7788dc],0 ; in FUN_004144c0: has the table been built?
004144e9  JNZ 0x004144f0             ; yes, skip ...
004144eb  CALL 0x00414360            ; ... no, build it and raise the flag here
```

and the same three instructions at `00414712`–`0041471b` inside FUN_004146f0. Neither
parser reads EAX afterwards; both go on to test the sign byte of their number text.

## The oracle

`tools/emu/pow10_table_ready_flag.py` checks that the stock bytes of the wrapper are what
the item claims, then reuses one emulator across cases: `storm_build_pow10_table` is hooked
to answer with a fixed value (its own native oracle in `tools/emu/storm_build_pow10_table.py`
covers the builder), each case reseeds `DAT_007788dc` with a pattern — including one seed
that already reads 1, which this wrapper overwrites exactly as the lazy guards would skip
it — and hands it caller-shaped register presets. The model predicts the single build call
in the log, the flag ending at 1 whatever it held, EAX carrying the builder's answer
(neither function writes EAX itself), each handed-back register and the final ESP after the
plain RET.

Fifteen planted model bugs (a skipped or doubled helper call, a flag that keeps its seed or
takes two or only a byte write, EAX zeroed or answered from the old flag, dropped registers
and an ESP cleaned by an extra word) are each caught.

Re-check:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
  tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
  -scriptPath tools/ghidra/scripts -postScript Disasm 0x414360 0x414378 /tmp/d.txt
```

```sh
cd tools/emu && .venv/bin/python pow10_table_ready_flag.py --exe ../../../deps/bin/game.exe --mutation-check   # ok, 15/15 caught
```