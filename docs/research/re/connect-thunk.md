# The connect thunk, `FUN_006b014a`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b014a 0x6b0150`, `XrefsTo 0x6b014a` (four references) and a local disassembly of
one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/connect_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python connect_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b014a` | `connect_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc5a8]`, the import slot pefile names `WS2_32.dll!connect` (imported by name). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b014a  JMP dword ptr [0x6cc5a8]   ; ff 25 a8 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `connect`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import connect`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists four references — 0x40e00e inside `FUN_0040df60`, 0x40dac6 inside
`FUN_0040d8e0`, 0x51f43a inside `d2d_bnftp_thread` and 0x52a705 inside `FUN_0052a680`. The one
disassembled here is the FTP transfer thread connecting a socket it has just created:

```
0051f413  PUSH 0x1                       ; d2d_bnftp_thread creates a socket through the ...
0051f415  PUSH 0x2                       ; ... socket() thunk at 0x6b016e (slot 0x6cc594), with ...
0051f417  CALL 0x006b016e                ; AF_INET and SOCK_STREAM as the two pushed words
0051f41c  MOV EBX,EAX                    ; the handle lands in EBX and is checked against -1
0051f432  LEA ECX,[EBP + -0x14]          ; a frame-local sockaddr_in address ...
0051f438  PUSH ECX                       ; ... with its 0x10 length on top of the handle
0051f439  PUSH EBX                       ; ... and the handle itself is pushed last
0051f43a  CALL 0x006b014a                ; connect(s, &addr, 16)
0051f43f  CMP EAX,-0x1                   ; the answer is compared with -1 right after
```

The other three sites push a handle plus two more words in the same shape. Each depends on
the six bytes leaving the registers and the pushed words untouched while the import runs, and
on the -1-or-zero answer coming back intact.

## The oracle

`tools/emu/connect_thunk.py` checks that the stock bytes of the jump are what the item claims
and that its operand is still the 0x6cc5a8 slot, that the slot resolves to `connect`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the one synthetic stack word (also copied to ECX) and the registers arrive for the
import and leave by the same path. This case family does not supply or observe connect's
socket handle, address pointer and length arguments, which the real call sites push as three
stack words; that three-word forwarding rests on the disassembly, not on this synthetic case.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b014a 0x6b0150 /tmp/d.txt
```