# The select thunk, `FUN_006b0186`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b0186 0x6b018c`, `XrefsTo 0x6b0186` (five references) and a local disassembly of
one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/select_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python select_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b0186` | `select_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc584]`, the import slot pefile reports as `WS2_32.dll!select` taken by ordinal 18. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b0186  JMP dword ptr [0x6cc584]   ; ff 25 84 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `select`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import select`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists five references — 0x40de52 inside `FUN_0040ddf0`, 0x51ccfe inside `FUN_0051ca90`,
0x52ab67 inside `FUN_0052ab00`, 0x6c2912 inside `d2d_qsnt_accept_thread` and 0x6c3766 inside
`FUN_006c3470`. The one disassembled here is the wait in `FUN_006c3470`:

```
006c374d  LEA EDX,[EBP + 0xfffff9ac]     ; timeout pointer in the frame ...
006c3753  PUSH EDX                       ; ... pushed as the timeout argument
006c3754  LEA EAX,[EBP + 0xfffff8a8]     ; another frame-local fd set ...
006c375a  PUSH EAX                       ; ... pushed as exceptfds
006c375b  PUSH 0x0                       ; writefds = NULL
006c375d  LEA ECX,[EBP + 0xfffff7a4]     ; a third frame-local set ...
006c3763  PUSH ECX                       ; ... pushed as readfds
006c3764  PUSH 0x40                      ; nfds = 64
006c3766  CALL 0x006b0186                ; select(64, readfds=ECX, writefds=NULL, exceptfds=EAX, timeout=EDX)
006c376b  XOR ESI,ESI                    ; its cursor starts at zero ...
006c376d  CMP dword ptr [EBP + 0xfffff9c8],ESI ; ... and the ready count from an earlier pass decides ...
006c3773  MOV dword ptr [EBP + 0xfffff9d0],EAX ; ... while this answer is stored in the frame
006c3779  JLE 0x006c37a5                 ; and nothing ready leaves the walk that follows
```

The remaining sites wait on their own descriptors with the same shape, passing
`select(64, readfds, NULL, exceptfds, timeout)`: ECX is `readfds`, NULL is `writefds`, EAX is
`exceptfds` and EDX is the timeout pointer. Each site depends on the six bytes leaving the
registers and the stack words untouched while the import runs, and on the ready count coming back
intact so the walk that follows visits exactly the descriptors that were set.

## The oracle

`tools/emu/select_thunk.py` checks that the stock bytes of the jump are what the item claims and
that its operand is still the 0x6cc584 slot, that the slot resolves to `select`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the one synthetic stack word (also copied to ECX) and the registers arrive for the
import and leave by the same path. This case family passes only one synthetic stack word and does not exercise the remaining arguments of the multi-argument real call sites; at these sites the pass-through is what keeps the walk after it visiting exactly the
descriptors that were set.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b0186 0x6b018c /tmp/d.txt
```