# The __WSAFDIsSet thunk, `FUN_006b0180`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b0180 0x6b0186`, `XrefsTo 0x6b0180` (seven references) and a local disassembly of
one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/wsafdisset_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python wsafdisset_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b0180` | `wsafdisset_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc588]`, the import slot pefile reports as `WS2_32.dll!__WSAFDIsSet` taken by ordinal 151. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b0180  JMP dword ptr [0x6cc588]   ; ff 25 88 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `__WSAFDIsSet`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import __WSAFDIsSet`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists seven references — 0x40de8c and 0x40dea0 inside `FUN_0040ddf0`, 0x51cd54 and
0x51cd91 inside `FUN_0051ca90`, 0x52abba inside `FUN_0052ab00` and 0x6c3842 and 0x6c3857 inside
`FUN_006c3470`. The one disassembled here is the pair in `FUN_006c3470`, which asks whether a
connection descriptor still sits in two fd sets before reusing it:

```
006c3834  LEA EDX,[EBP + 0xfffff8a8]     ; an fd set living in the frame ...
006c383a  PUSH EDX                       ; ... pushed as the set pointer
006c383b  PUSH EBX                       ; and the descriptor was pushed above it
006c383c  MOV dword ptr [EBP + 0xfffff9d0],EBX ; kept for later use either way
006c3842  CALL 0x006b0180                ; __WSAFDIsSet(fd, set) -> EAX says whether it is in the set
006c3847  TEST EAX,EAX                   ; not in this set ...
006c3849  JNZ 0x006c3af1                 ; ... leaves the reuse path when set
006c384f  LEA EAX,[EBP + 0xfffff7a4]     ; a second fd set is tried the same way ...
006c3855  PUSH EAX
006c3856  PUSH EBX
006c3857  CALL 0x006b0180                ; __WSAFDIsSet(fd, second set) -> EAX again
006c385c  TEST EAX,EAX
006c385e  JZ 0x006c3af1                  ; and missing from both leaves the reuse path
```

The remaining sites test a descriptor against one fd set each. Each site depends on the six bytes
leaving the registers and the stack words untouched while the import runs, and on the yes-or-no
answer coming back intact so the branch that follows takes the real path.

## The oracle

`tools/emu/wsafdisset_thunk.py` checks that the stock bytes of the jump are what the item claims and
that its operand is still the 0x6cc588 slot, that the slot resolves to `__WSAFDIsSet`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the one synthetic stack word (also copied to ECX) and the registers arrive for the
import and leave by the same path. This case family passes only one synthetic stack word and does not exercise the remaining arguments of the multi-argument real call sites; at these sites the pass-through is what keeps the membership test after it deciding
on the real descriptor state.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b0180 0x6b0186 /tmp/d.txt
```