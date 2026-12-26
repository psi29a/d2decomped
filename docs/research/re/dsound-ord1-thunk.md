# The DSOUND ordinal-1 thunk, `FUN_006b1344`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b1344 0x6b134a`, `XrefsTo 0x6b1344` (one reference) and a local disassembly of
the call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/dsound_ord1_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python dsound_ord1_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b1344` | `dsound_ord1_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc088]`, the import slot pefile reports as a DSOUND.dll entry taken by ordinal 1 with no name. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no sound backend here, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b1344  JMP dword ptr [0x6cc088]   ; ff 25 88 c0 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots, and because the import carries no name a call reaching it without a handler makes the harness
report `emu: unstubbed import ord1`. The oracle keeps that abort as a check next to the cases.

## The call site

`XrefsTo` lists one reference, 0x514131 inside `FUN_005140d0`, disassembled here:

```
0051411d  PUSH 0x0                       ; arguments prepared from global words ...
0051411f  PUSH 0x881768                  ; ... two of them below the call
00514124  MOV EBX,0x1                    ; a flag word held in a register ...
00514129  PUSH 0x0                       ; ... the last argument pushed on top
0051412b  MOV dword ptr [0x0088177c],EBX ; and written to its global too
00514131  CALL 0x006b1344                ; DSOUND ordinal 1 -> EAX holds a status word
00514136  TEST EAX,EAX                   ; read as signed ...
00514138  JGE 0x00514159                 ; ... zero or above continues, below zero logs an error
```

The site depends on the six bytes leaving the registers and the stack words untouched while the
import runs, and on the answer coming back intact so the signed test that follows takes the real
path.

## The oracle

`tools/emu/dsound_ord1_thunk.py` checks that the stock bytes of the jump are what the item claims and
that its operand is still the 0x6cc088 slot, that the slot resolves to the ordinal-1 entry the
emulator names `ord1`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the one synthetic stack word (also copied to ECX) and the registers arrive for the
import and leave by the same path. This case family passes only one synthetic stack word and does not exercise the remaining arguments of the real multi-argument call site; at this site the pass-through is what keeps the signed
test after it judging the real status.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b1344 0x6b134a /tmp/d.txt
```