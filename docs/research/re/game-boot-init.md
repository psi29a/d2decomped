# game_boot_init — FUN_0044e200 (game.exe 1.14d)

`FUN_0044e200` (`0x44e200..0x44e373`, no arguments, plain RET) runs the
subsystem boot sequence once per game launch. Its single caller is FUN_0044f360,
the startup path net-join.md follows; character-save-read.md already records one
of its decisions — game types 6..9 additionally call FUN_004781d0 (the loading
screen's character loader). It reads the startup state from two globals:
`[0x7a0610]` the game type and `[0x7a0640]` the stored view pointer, where a zero
makes it call `view_create` (FUN_00476b10) and keep the answer.

The body does, in order: seven direct stores of 0 into globals around
`[0x7a05xx]/[0x7a06xx]`, a CRT `_memset` clearing `[0x7a0480..+0x80]`, a Storm
pool build (FUN_00409dd0 on the cleared buffer with the name at `0x6d5dd8`),
then a fixed call order through FUN_00463d90, `game_flag_file_check`,
`view_create`, `resolution_apply`, `loading_screen_begin`, FUN_004565e0 (ECX 1),
the type-gated FUN_004781d0 (ECX 1), FUN_005173d3 on the table at `0x44c850`,
FUN_00476ea0, `free8_6009c0`, FUN_00457300, `get_7a0460` (its nonzero answer
stores 1 into `[0x7a0620]`, a zero stores 0), two indirect calls through the
pointer at `[0x6cc260]` whose answers land at `[0x7a0524]` then `[0x7a05f8]`,
FUN_004760a0 with the view pointer in ECX, a constant store of `0x44c990` into
`[0x7a0484]`, zero stores at `[0x7a0498]`/`[0x7a0494]`, FUN_0045aea0 (ECX 0), a
zero at `[0x7a04fc]`, `clear_7a7470`, the nop at `0x473ce0`, FUN_0046bf90,
FUN_0040b380 (string `0x6d5d1c`, pushed 0 and 0x546 — its answer goes into
`[0x7a0638]`), `unit_tables_clear`, `client_start_room`, FUN_00472320 and
`chat_history_reset`, closing with zeros into `[0x7a0674]` and `[0x7a061c]`.

## Oracle

`tools/emu/game_boot_init.py` runs game.exe 1.14d's own code with each callee
hooked at its entry — the two indirect calls run through a scratch stub pointed
to by `[0x6cc260]`, and the CRT `_memset` clears memory for real. Any store
target is preset dirty before each run, so a store that does not fire shows up
as residue; the observable is the ordered call log (with the registers and stack
words each callee receives) plus the final contents of those globals. Three
fixed cases cover the view-created and view-kept branches, both sides of the
type gate and of the `get_7a0460` answer; random cases re-roll them up to 300
runs per invocation.

The stack bookkeeping is part of the claim: the target's one explicit cleanup
(`ADD ESP, 0x1c`) consumes the seven dwords pushed for `_memset` and the pool
build together, so both hook stubs pop nothing; FUN_004760a0 pops the word it
was given and FUN_0040b380 its two. Getting either wrong faults the final `RET`.

Five mutants are planted in the model: `flag_store_zeroed`,
`indirect_second_skipped`, `boot_order_swapped`, `type_gate_dropped` and
`table_store_dropped`; each is caught by a fixed case.

Trace date: 2026-12-15.