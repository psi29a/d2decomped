# SOURCE: the hash-table destructor — game.exe 1.14d

One function traced here, `build/gaps/functions.tsv` row `00610aa0`. stpl-bucket-drain.md
already names it as the caller that passes flag 0 to `FUN_0060eb70`, and
names.tsv's `stpl_hash_delete` row (0x610d30) lists it as the step that runs
before the `delete` string. This row adds the reading from the disassembly and
the oracle run. Read from the disassembly (138 bytes, 0x610aa0..0x610b29) and
its four callees; run by `tools/emu/stpl_hash_dtor.py` (`--mutation-check`),
which hooks the four helpers, seeds the object, the frame sentinels and the TEB
word, and reads the object, the frame and the registers back after the run.
Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x610aa0 0x610b2a`.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00610aa0` | `stpl_hash_dtor` | Fastcall on the object in ECX, no stack word, ending on a bare `RET`. An SEH frame opens (the state word -1, the handler 0x6ca3b9, the previous `FS:[0]`, the pushed ECX, EBX, ESI, EDI and the cookie at 0x749de0 XORed with EBP) and `[this]` takes the vtable 0x6e62dc. `FUN_0060eb70` (`stpl_bucket_drain`) runs on +4 with the stack word 0 and `FUN_0060ee60` (its twin walker) runs on +0x54 with the stack word 0, both cleaning the word they take. `FUN_00610550` (`stpl_list_dtor`) runs on +0x54 and `FUN_0060fd90` (`stpl_table_teardown`) on +0x2c and then on +4, three bare-`RET` callees. `[this]` then takes 0x6e6248, the base IgnoreList vtable h-strings.md reads at `FUN_0060dd50`, and the frame closes: `FS:[0]` is read back from the frame slot at EBP-0xc and the four pops run ECX, EDI, ESI, EBX. Its one call site (XrefsTo via analyzeHeadless, measured 2026-12-15) is `d2d_stpl_hash_delete` at 0x610d36 | not compared with d2d yet |

## The callees and their stack words

`FUN_0060eb70` is names.tsv's `stpl_bucket_drain`, `RET 4`: it takes the mode
word and stpl-bucket-drain.md documents the flag-0 path this destructor uses.
`FUN_0060ee60` is the twin walker stpl-bucket-drain.md describes and
chat-ignorelist.md:314 reads as `FUN_0060ee60(table, mode)`, which clears
table +0x10 and unlinks the list at +4; it also ends on `RET 4`.
`FUN_00610550` is `stpl_list_dtor`, whose own oracle (tools/emu/stpl_list_dtor.py)
verifies it against the vtable 0x6e62c8 and ends on a bare `RET`, so it cleans
no word. `FUN_0060fd90` is `stpl_table_teardown`, also a bare `RET`, the helper
unnamed-frontier.md lists for `FUN_00610050` to run on the pointer before the
`delete` string.

The caller is `d2d_stpl_hash_delete` (names.tsv's `stpl_hash_delete`), which
runs this destructor on the table and then hands the pointer to
`FUN_00412650` with the `delete` string when bit 0 of its flag word is set.

## What the oracle pins

The frame's first word is written -1 by the prologue and then 3 as a dword and
2, 1 and 0 as bytes, one before each of the four calls after the first.
Nothing in the function reads it back, so each hooked call records it and the
events carry it next to the object, the stack word and the vtable the object
holds at that moment.

The `--mutation-check` run (`tools/emu/stpl_hash_dtor.py --exe /path/to/game.exe --mutation-check`,
2026-12-15) prints one `caught` line per planted model defect, each caught: the two vtable stores dropped
or the last one writing the first one's value, each of the five calls dropped,
the drain, the twin walker and the list dtor each handed the object instead of
their field, the field offsets 4 and 8 for the drain and the table teardown,
the two stack words read as 1 or dropped and a word pushed for the list dtor,
the two teardowns in the other order, the state word kept at -1 or shifted one
call, the handler word or the cookie word lost, the pushed-ECX slot lost, the
two return-address slots swapped, `FS:[0]` left pointing at the frame, the last
helper's answer lost, ECX taken as restored to the object, EBX, ESI, EDI and
EBP taken as clobbered, ESP left four bytes off and a write past the object.
Eight fixed cases and the rest up to `--count` are random (the 2026-12-15 default run printed
`ok: 32 cases for FUN_00610aa0 stpl_hash_dtor`), each with its own object block, incoming
registers, TEB word and frame sentinels.

Two details the cases pin through the real code: the epilogue pops ECX from the
cookie slot, so ECX leaves holding `cookie ^ EBP` while the slot the prologue
pushed ECX into keeps the object, and the transient `PUSH 0` of the second call
shares its slot with the return address of the last call, which is what lands
there.