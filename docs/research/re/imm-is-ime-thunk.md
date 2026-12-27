# The IsIME thunk, `FUN_006b00d8`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b00d8 0x6b00de`, `XrefsTo 0x6b00d8` (four references) and local disassemblies of the
three caller windows, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/imm_is_ime_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python imm_is_ime_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b00d8` | `imm_is_ime_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc10c]`, the import slot pefile names `IMM32.dll!ImmIsIME` (imported by name). game-functions.tsv already lists the entry under that name. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no IME layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b00d8  JMP dword ptr [0x6cc10c]   ; ff 25 0c c1 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `ImmIsIME`,
and a call reaching it without a handler makes the harness report
`emu: unstubbed import ImmIsIME`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists four references, each of them a `CALL 0x6b00d8` right after another import has been
called and its answer pushed as this call's one stack word — the pattern of asking whether a
handle returned by `[0x6cc4c0]` (`GetKeyboardLayout`, per pefile) belongs to an IME:

```
0047b052  PUSH 0x0                   ; FUN_0047b010, the "is the IME language in use" gate
0047b054  CALL dword ptr [0x6cc4c0]  ; GetKeyboardLayout (pefile names the slot) produces a handle ...
0047b05a  PUSH EAX                   ; ... and pushed as this call's argument
0047b05b  CALL 0x006b00d8            ; ImmIsIME(hkl)
0047b060  TEST EAX,EAX / SETNZ AL    ; the boolean answer is tested at once and returned
```

In `FUN_0047ae00` the same handle-then-test shape runs at 0x47afb7: after the call, `NEG EAX;
SBB EAX,EAX` turns the boolean into 0 or -1 and an arithmetic sequence stores one of two values
into `[0x7bb5f0]`. In `FUN_0047b090`, IME initialization, both references (0x47b230 and 0x47b273)
are the same gate: push a handle from `CALL dword ptr [0x6cc4c0]` (`GetKeyboardLayout`), ask this thunk, and when the answer
is zero fall through to `PUSH 0x70` / `CALL 0x4f59a0` / `CALL 0x6b00e4` (imm_simulate_hotkey at
0x6b00e4) before `CALL 0x6b00f0`; when it is nonzero the hotkey step is skipped. Each site tests
the answer immediately, so the six bytes have to hand back exactly what the DLL function returned.

## The oracle

`tools/emu/imm_is_ime_thunk.py` checks that the stock bytes of the jump are what the item claims
and that its operand is still the 0x6cc10c slot, that the slot resolves to `ImmIsIME`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing into the
caller's data, which at these sites is the difference between the boolean arriving intact at its
`TEST EAX,EAX` and not.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b00d8 0x6b00de /tmp/d.txt
```