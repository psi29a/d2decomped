# The recv thunk, `FUN_006b0174`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b0174 0x6b017a`, `XrefsTo 0x6b0174` (nine references) and a local disassembly of
one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/recv_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python recv_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b0174` | `recv_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc590]`, the import slot pefile names `WS2_32.dll!recv` (imported by name). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b0174  JMP dword ptr [0x6cc590]   ; ff 25 90 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `recv`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import recv`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists nine references — 0x40dc89 inside `FUN_0040dc60`, 0x51e60f inside
`d2d_bnftp_recv_all`, 0x51eaee inside `d2d_bnftp_recv_memory`, 0x51ec72 inside
`d2d_bnftp_recv_file`, 0x51f5b3 inside `d2d_bnftp_thread`, two inside `FUN_0052ab00` (0x52abfe,
0x52ace6) and two inside `FUN_006c3470` (0x6c3a63, 0x6c3ad4). The one disassembled here is the
read loop of `d2d_bnftp_recv_all`:

```
0051e603  PUSH 0x0                       ; zero flags ...
0051e605  MOV EAX,EDI                    ; EDI is the byte count wanted ...
0051e607  SUB EAX,ESI                    ; ... less what has arrived so far
0051e609  PUSH EAX                       ; the remaining count as the length argument
0051e60a  LEA ECX,[ESI + EBX*0x1]        ; cursor into the receive buffer ...
0051e60d  PUSH ECX                       ; ... pushed as the data pointer
0051e60e  PUSH EDX                       ; and the socket descriptor was pushed above it
0051e60f  CALL 0x006b0174                ; recv(s, buf, n, 0) -> EAX is what arrived
0051e614  CMP EAX,-0x1                   ; -1 means the connection broke ...
0051e617  JZ 0x0051e62d                  ; ... and zero or less ends the loop
0051e619  TEST EAX,EAX
0051e61b  JLE 0x0051e62d
0051e61d  ADD ESI,EAX                    ; what arrived advances the cursor
0051e61f  CMP EDI,ESI
0051e621  JA 0x0051e600                  ; and the loop reads again while bytes are wanted
```

The other sites read from a socket in the same shape: push the descriptor, a buffer pointer, a
byte count and zero flags. Each site depends on the six bytes leaving the registers and the stack
words untouched while the import runs, and on the byte count coming back intact so the cursor
advance sees the real amount.

## The oracle

`tools/emu/recv_thunk.py` checks that the stock bytes of the jump are what the item claims and
that its operand is still the 0x6cc590 slot, that the slot resolves to `recv`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the one synthetic stack word (also copied to ECX) and the registers arrive for the
import and leave by the same path. This case family passes only one synthetic stack word and does not exercise the remaining arguments of the multi-argument real call sites; at these sites the pass-through is what keeps the cursor advance after it stepping
over exactly the bytes that were read.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b0174 0x6b017a /tmp/d.txt
```