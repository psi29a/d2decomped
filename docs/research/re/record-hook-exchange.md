# The record hook exchange, `FUN_005173d3`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x5173d3 0x517400` and `XrefsTo 0x5173d3` on 2026-12-22. The
oracle is `tools/emu/record_hook_exchange.py`, a `_leaf_rig` run over the twelve
code bytes with one seeded input word:

```sh
cd tools/emu && .venv/bin/python record_hook_exchange.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005173d3` | `record_hook_exchange` | Twelve unaligned bytes: moves the word at 0x881834 into EAX, stores ECX over it and returns; the fastcall exchange over the hook slot DAT_00881834 | `record_start` calls it (per its d2d reading) but the port has no counterpart of this setter (not compared) |

## The twelve bytes

```
MOV EAX,[0x00881834]           ; a1 34 18 88 00
MOV dword ptr [0x00881834],ECX ; 89 0d 34 18 88 00
RET                            ; c3
```

The function starts unaligned at 0x5173d3, one byte into the previous code's
padding; twelve bytes up to the `PUSH -1` at 0x5173df. No register but EAX is
written and no stack word is read: the whole function is store-ECX-and-return-
the-old-word over DAT_00881834. net-join.md:446 names the role of that slot —
`record_start` (`FUN_00451940`) installs `record_exit_hook` (`FUN_00451920`,
names.tsv) through this exchange, "which swaps the hook at DAT_00881834 … and
returns the old one into DAT_007a2764", so the previous hook still runs;
unnamed-frontier.md:69 records the same `DAT_007a2764 = FUN_005173d3()` store.

## Callers

XrefsTo on 2026-12-22 lists two sites, both names.tsv rows: 0x44e2b4 in
`game_boot_init` (`FUN_0044e200`), which runs `MOV ECX,0x44c850` right before
the call — the boot installs the table at 0x44c850 (game-boot-init.md:16) — and
0x45194f in `d2d_record_start` (`FUN_00451940`). Only record_start is ported.

## The oracle

The `_leaf_rig` run seeds the one input word at 0x881834 and expects the model's
answer (the old word, modulo 2^32) with EAX as the only changed register, one
store of ECX's value to DAT_00881834 and a plain `RET`. The fixed edges put the
old word at 0, 1, the unsigned max, the sign edge and small values, so a
stuck-zero answer or an exchange that returned the new word differ; ECX rides in
as the incoming value each case sets. The required mutations ('flip result bit',
'wrong stack cleanup') plus the automatic store mutants ('missing store 1/1',
'wrong value 1/1') are caught at the default count and at `--count 1`
(2026-12-22).