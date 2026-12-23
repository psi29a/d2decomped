# SOURCE: the view state gate fetch — game.exe 1.14d

Row of `build/gaps/functions.tsv` that carried status `cited` on 2026-12-16
(`python3 tools/gaps.py`; the function is cited by address in
[view-state-clear.md](view-state-clear.md), where `view_state_globals_clear`
zeroes the same three dwords) but had no oracle of its own. It sits among the
View.cpp rows of names.tsv (`view_scroll_reset` at `0x476140`,
`view_state_globals_clear` at `0x476af0`) and between them in address order;
the queue entry that brought it here is T387 of the workspace TODO.md. Re-check
with `tools/ghidra/fn.py <address>`. The **d2d** column is as in
[game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00476ac0` | `view_state_gate_fetch` | ECX and EDX are out-pointers; there is no stack word, the plain `RET` pops the caller's return word, and there is no callee. The gate `DAT_007b9534` decides: at zero the function returns EAX 0 with one write nowhere. Otherwise it stores `DAT_007b9538` through ECX, then loads `DAT_007b8d20` into ECX — after that store, so a pointer landing on that slot changes the load — and stores it through EDX, returning EAX 1; ECX comes back holding the loaded payload, EDX as it went in. Run: `cd tools/emu && .venv/bin/python view_state_gate_fetch.py --exe /path/to/game.exe --mutation-check` | not compared |

## The reading

`FUN_00476ac0` (`0x476ac0..0x476ae1`, 33 bytes, read 2026-12-16 with `Disasm`)
is

    00476ac0  CMP dword ptr [0x007b9534],0x0
    00476ac7  JNZ 0x00476acc
    00476ac9  XOR EAX,EAX
    00476acb  RET                            ; the gate is zero: EAX 0, one write nowhere
    00476acc  MOV EAX,[0x007b9538]
    00476ad1  MOV dword ptr [ECX],EAX
    00476ad3  MOV ECX,dword ptr [0x007b8d20] ; the load runs after the store above
    00476ad9  MOV dword ptr [EDX],ECX
    00476adb  MOV EAX,0x1
    00476ae0  RET

`DumpBytes 0x476ac0 0x476ae1 0x21` (2026-12-16) gives the 33 bytes

    83 3d 34 95 7b 00 00 75 03 33 c0 c3 a1 38 95 7b 00 89 01 8b 0d 20 8d 7b
    00 89 0a b8 01 00 00 00 c3

Eight instructions, no callee and no stack word: the call leaves ESP at the
entry ESP + 4. `CMP`/`JNZ` test one dword, `DAT_007b9534`, which
`view_state_globals_clear` (`FUN_00476af0`) zeroes; on the taken path the two
payload dwords leave through the registers they were called with — ECX carries
the first out-pointer until `0x476ad3` overwrites it with the payload fetched
from `DAT_007b8d20`, and EDX keeps its value throughout. The load at
`0x476ad3` runs after the store at `0x476ad1`, so a call that hands ECX the
address of the `DAT_007b8d20` slot fetches what that store just wrote there
instead of the original payload.

`XrefsTo 0x476ac0` on 2026-12-16 lists one reference, an unconditional call at
`0x45b4c5` inside `FUN_0045b440` (no names.tsv row). That caller takes no stack
word either: it computes two screen offsets into `DAT_007a5208`/`DAT_007a520c`,
hands the function `LEA ECX,[EBP-0x4]` and `LEA EDX,[EBP-0x8]` as out-pointers
(`Disasm 0x45b440..0x45b4e9`, 2026-12-16), and when EAX comes back non-zero it
adds the dwords found at those two stack locals to `DAT_007a520c` and
`DAT_007a5208`. The three dwords have no names.tsv row; their writes elsewhere
land in `0x476ab0`, `0x476af2`, `0x476d85`, `0x476d8a` and the reads listed by
`XrefsTo` in view-state-clear.md, none of which changes this reading.

## The oracle

`tools/emu/view_state_gate_fetch.py` runs it:

    cd tools/emu && .venv/bin/python view_state_gate_fetch.py --exe /path/to/game.exe --mutation-check

The model replays the disassembly instruction by instruction from the case
inputs only: the gate test, then the two stores in program order with the load
reading what the first store left behind. Watched memory is the 0x40-byte image
region at `0x7b9510` (gate at +0x24, first payload at +0x28), the 0x40 bytes at
`0x7b8d00` (second payload at +0x20, sibling `0x7b8d24` as a decoy), two
16-byte heap buffers standing for the out-pointers, and the 0x40 bytes below
the entry ESP and at it (whose first dword is the return word `emu.call`
pushes); also EAX and the five registers the function keeps or clobbers, ESP
after the `RET`, and `EIP == emu.RET_MAGIC`.

The fixed cases put the gate on 0 with both payloads non-zero, on 1 with two
different payloads into two buffers, on the sign edges together, on
`0xFFFFFFFF` with equal payloads aliased onto one buffer (the last store wins),
with ECX naming the gate slot itself, with ECX naming the `DAT_007b8d20` slot so
the load re-reads the stored payload, and on a gate of 1 with a first payload of
0; random cases draw the gate mostly non-zero and pick one of the three pointer
shapes. `--mutation-check` plants one defect at a time in the model — the gate
(`gate_check_dropped`, `gate_test_inverted`, `gate_reads_first_payload_slot`),
the stores (`first_store_dropped`, `second_store_dropped`, `payloads_swapped`,
`second_read_is_sibling`, `load_before_first_store`), the answer
(`eax_always_one`, `eax_always_zero`), the registers (`ecx_kept_pointer`,
`edx_clobbers_too`, `ebx_not_kept`), the stack (`below_written`,
`above_written`, `return_word_cleared`, `esp_off_by_four`) and the sentinels
(`buffer_fill_replaced`). The run above reports each mutant caught; the count is
whatever that command prints, `grep -c '^caught'` on its output.

One model bug worth keeping: the first draft stored the original second payload
through EDX instead of the value the load returns after the first store, which
the fixed case with ECX on the `DAT_007b8d20` slot caught immediately.

`d2d` has no counterpart of this function (not compared).

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00475ff0`, `FUN_00476070`, `FUN_004760a0`, `FUN_004760c0` | reads or writes the kept view record (rect +4..+0x10, origin +0x24 / +0x28, dirty bit 0) or its shake triple 0x7b9534 / 0x7b9538 / 0x7b8d20 | its view is worked out each frame from the player's spot (render_ingame's camera): no kept view record |
