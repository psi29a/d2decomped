# The IME release thunk, `FUN_006b00b4`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b00b4 0x6b00bb`, `XrefsTo 0x6b00b4` (six references) and local disassemblies of two
call sites, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/imm_release_context_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python imm_release_context_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b00b4` | `imm_release_context_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc0f0]`, the import slot pefile names `IMM32.dll!ImmReleaseContext` (imported by name). game-functions.tsv already lists the entry under that name. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no IME layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b00b4  JMP dword ptr [0x6cc0f0]   ; ff 25 f0 c0 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function. Under the emulator
`tools/emu/emu.py` already points it at one of its stub slots — reading the entry gives an
address inside the stub region whose import name is `ImmReleaseContext`, and a call that reaches
it without a handler makes the harness report `emu: unstubbed import ImmReleaseContext`. The
oracle keeps that abort as a check next to the cases, which is how this page ties the slot to a
DLL export rather than leaving it an ordinal like `Ordinal_12` for its neighbours.

## The call sites

`XrefsTo` lists six references: 0x47ac79 in `FUN_0047aa60`, 0x47afdc in `FUN_0047ae00`,
0x47b178, 0x47b198 and 0x47b2b4 in `FUN_0047b090`, and 0x47b363 in `FUN_0047b2e0`. Each site
pushes a word before the call. At 0x47ac78 that word is a pointer the code just built:

```
0047ac49  MOV ECX,0x7bc850            ; a static address, still in ECX when the call runs
0047ac6d  CALL 0x005267e0
0047ac72  PUSH EDI
0047ac73  CALL 0x004f59a0             ; its answer goes to EAX
0047ac78  PUSH EAX                    ; the pointer becomes this thunk's stack word
0047ac79  CALL 0x006b00b4
0047ac7e  POP ESI                     ; and the site carries on with its own work
```

Nothing else happens here: the six bytes hand over the registers, hand back the import's answer
and leave the caller's memory alone.

## The oracle

`tools/emu/imm_release_context_thunk.py` checks that the stock bytes of the jump are what the
item claims and that its operand is still the 0x6cc0f0 slot, that the slot resolves to
`ImmReleaseContext`, then calls the thunk with a value preset in each of EAX through EDI plus
EBP — three fixed presets, one keeping a nonzero EBP because `emu.call` clears it, the rest drawn
from `--seed`. Half of the cases also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern, passed both as ECX and as the stack word. A handler standing
in for the DLL function reports what it saw — the ESP offset against the entry ESP, the return
word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch
under and over the entry ESP (eight dwords total, including the return word), the buffer
contents, the return word and the final ESP against a model written from the six bytes alone.
The buffer cases are what show the thunk writing nothing into the caller's data.

The `--mutation-check` run plants 15 defects in the model, each of them caught: the jump not
taken, the import reached twice, a word popped before it, EAX cleared first, the return word not
being the harness's (`thunk_not_taken`, `import_called_twice`, `a_word_popped_first`,
`eax_cleared_before_the_jump`, `return_word_not_magic`), the answer lost or replaced by the
caller's EAX, the registers dropped on the way out and EBP reset (`answer_lost`,
`answer_is_the_callers_eax`, `registers_dropped`, `ebp_reset`), a store under the entry ESP or
over the caller's words, the buffer filled in, the return word replaced and ESP left four words
out either way (`frame_written`, `words_above_zeroed`, `buffer_written`, `entry_word_replaced`,
`esp_off_by_four`, `esp_not_restored`). On 2026-12-22 that run caught 15 of 15 at the default
count of 300 and again at `--count 1`.

Re-check with:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b00b4 0x6b00bb /tmp/d.txt
```