# The gethostbyname thunk, `FUN_006b0192`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b0192 0x6b0198`, `XrefsTo 0x6b0192` (four references) and a local disassembly of
one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/gethostbyname_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python gethostbyname_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b0192` | `gethostbyname_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc57c]`, the import slot pefile reports as `WS2_32.dll!gethostbyname` taken by ordinal 52. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b0192  JMP dword ptr [0x6cc57c]   ; ff 25 7c c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `gethostbyname`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import gethostbyname`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists four references — 0x40dfab inside `FUN_0040df60`, two inside `FUN_0040e0d0`
(0x40e108, 0x40e135) and 0x51c088 inside `FUN_0051bee0`. The one disassembled here is the one in
`FUN_0051bee0`, where the resolved host record decides whether the login continues:

```
0051c088  CALL 0x006b0192                ; gethostbyname(name) -> EAX is the host record or null
0051c08d  TEST EAX,EAX                   ; a null answer means the name did not resolve ...
0051c08f  MOV dword ptr [EBP + -0x4],EAX ; ... while the record itself is stored in the frame either way
0051c092  JNZ 0x0051bf57                 ; a real record jumps into the address walk
0051c098  CALL 0x006b0168                ; and the failure path reads the error code right after
0051c09d  PUSH EAX                       ; ... so it can be logged with the host name that failed
```

The remaining sites resolve a server name before connecting to it. Each site depends on the six
bytes leaving the registers and the name pointer untouched while the import runs, and on the record
pointer coming back intact so the null test that follows sees the real answer.

## The oracle

`tools/emu/gethostbyname_thunk.py` checks that the stock bytes of the jump are what the item claims and
that its operand is still the 0x6cc57c slot, that the slot resolves to `gethostbyname`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the one synthetic stack word (also copied to ECX) and the registers arrive for the
import and leave by the same path. `gethostbyname` takes one argument, so the real call sites
have no remaining arguments to exercise; the oracle passes a synthetic pointer (or zero) instead
of a NUL-terminated host name, so it checks the thunk's one-word forwarding and registers, not
name resolution. At these sites the pass-through is what keeps the null test after it judging
the real record.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b0192 0x6b0198 /tmp/d.txt
```