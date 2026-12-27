# The send thunk, `FUN_006b017a`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b017a 0x6b0180`, `XrefsTo 0x6b017a` (eight references) and a local disassembly of
one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/send_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python send_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b017a` | `send_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc5b0]`, the import slot pefile names `WS2_32.dll!send` (imported by name). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b017a  JMP dword ptr [0x6cc5b0]   ; ff 25 b0 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `send`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import send`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists eight references — 0x40dcf5 inside `d2d_socket_send_locked`, 0x40dd92 inside
`FUN_0040dd80`, 0x6c2cf6 inside `d2d_qsnt_send`, 0x6c3421 inside `d2d_qs98_send`, 0x6bc059 inside
`FUN_006bc030`, 0x52ae0b inside `FUN_0052ae00` and two inside `d2d_bnftp_thread` (0x51f54b,
0x51f57c). The one disassembled here is the header write in the FTP thread:

```
0051f538  PUSH 0x0                       ; zero flags ...
0051f53a  PUSH 0x1                       ; ... a length of one byte ...
0051f53c  LEA EDX,[EBP + 0xfffffab7]     ; the frame byte below is the header being sent ...
0051f542  PUSH EDX                       ; ... pushed as the data pointer
0051f543  PUSH EBX                       ; and the socket descriptor was pushed above it
0051f544  MOV byte ptr [EBP + 0xfffffab7],0x2 ; the header value itself is written into that byte
0051f54b  CALL 0x006b017a                ; send(s, buf, 1, 0) -> EAX is what went out
0051f550  CMP EAX,0x1                    ; the whole byte must have gone ...
0051f553  JNZ 0x0051f78c                  ; ... any short answer leaves the happy path
```

The other sites send a payload or a queued message in the same shape: push the descriptor, a
buffer pointer, a byte count and zero flags. Each site depends on the six bytes leaving the
registers and the stack words untouched while the import runs, and on the byte count coming back
intact so the compare that follows sees the real answer.

## The oracle

`tools/emu/send_thunk.py` checks that the stock bytes of the jump are what the item claims and
that its operand is still the 0x6cc5b0 slot, that the slot resolves to `send`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the one synthetic stack word (also copied to ECX) and the registers arrive for the
import and leave by the same path. This case family passes only one synthetic stack word and does not exercise the remaining arguments of the multi-argument real call sites; at these sites the pass-through is what keeps the compare after it testing the real
byte count.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b017a 0x6b0180 /tmp/d.txt
```