# The set-conversion-status thunk, `FUN_006b00ea`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b00ea 0x6b00f0`, `XrefsTo 0x6b00ea` (two references, one in each of two callers), plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/imm_set_conversion_status_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python imm_set_conversion_status_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b00ea` | `imm_set_conversion_status_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc100]`, the import slot pefile names `IMM32.dll!ImmSetConversionStatus` (imported by name). game-functions.tsv already lists the entry under that name. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no IME layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b00ea  JMP dword ptr [0x6cc100]   ; ff 25 00 c1 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `ImmSetConversionStatus`, and a call reaching it without
a handler makes the harness report `emu: unstubbed import ImmSetConversionStatus`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists two references — 0x47b1d6 inside `FUN_0047b090` (IME initialization) and
0x47b357 inside `FUN_0047b2e0` — each a `CALL 0x6b00ea` immediately after an
`imm_get_conversion_status_thunk` call at the same site, with the two stack words re-pushed
from registers:

```
0047b1cb  CALL 0x006b00de            ; imm_get_conversion_status fills two frame dwords
0047b1d0  MOV EDX,[EBP + -0x4]       ; ... and this call reads one of them back ...
0047b1d3  PUSH EDX                   ; ... pushing it as the conversion-status word
0047b1d4  PUSH EBX                   ; an IME context handle is the other stack word
0047b1d6  CALL 0x006b00ea            ; ImmSetConversionStatus(himc, status)
```

At the second reference (0x47b357 in `FUN_0047b2e0`) the same pair arrives as
`MOV EDX,[EBP + -0x4] / PUSH EDX / PUSH 0x0`. Both sites depend on the six bytes leaving the
registers and both stack words untouched while the import runs.

## The oracle

`tools/emu/imm_set_conversion_status_thunk.py` checks that the stock bytes of the jump are what
the item claims and that its operand is still the 0x6cc100 slot, that the slot resolves to
`ImmSetConversionStatus`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the
caller's data — the one synthetic stack word (also copied to ECX) and the registers arrive
for the import and leave by the same path. This case family does not supply or observe both
real arguments (conversion-status word and IME context handle).

The `--mutation-check` run plants 15 defects in the model, each of them caught: the jump not taken,
the import reached twice, a word popped before it, EAX cleared first, the return word not being the
harness's (`thunk_not_taken`, `import_called_twice`, `a_word_popped_first`,
`eax_cleared_before_the_jump`, `return_word_not_magic`), the answer lost or replaced by the
caller's EAX, the registers dropped on the way out and EBP reset (`answer_lost`,
`answer_is_the_callers_eax`, `registers_dropped`, `ebp_reset`), a store under the entry ESP or over
the caller's words, the buffer filled in, the return word replaced and ESP left four bytes out
either way (`frame_written`, `words_above_zeroed`, `buffer_written`, `entry_word_replaced`,
`esp_off_by_four`, `esp_not_restored`). On 2026-12-22 that run caught 15 of 15 at the default count
of 300 and again at `--count 1`.

Re-check with:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b00ea 0x6b00f0 /tmp/d.txt
```