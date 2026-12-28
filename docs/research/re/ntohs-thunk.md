# The ntohs thunk, `FUN_006b019e`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b019e 0x6b01a4`, `XrefsTo 0x6b019e` (three references) and a local disassembly of
one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/ntohs_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python ntohs_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b019e` | `ntohs_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc5ac]`, the import slot pefile names `WS2_32.dll!ntohs` (imported by name). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b019e  JMP dword ptr [0x6cc5ac]   ; ff 25 ac c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `ntohs`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import ntohs`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists three references — 0x51b451 inside `d2d_bnet_keep_logon_reply`, 0x6becd6 inside
`d2d_qs_client_local_port` and 0x6bed69 inside `d2d_qs_client_peer_port`. The one disassembled here
is the local-port reader:

```
006becd1  MOVZX ECX,word ptr [EAX + 0x7a] ; a port word from a client record ...
006becd5  PUSH ECX                        ; ... pushed as this call's one stack word
006becd6  CALL 0x006b019e                 ; ntohs(port) -> the swapped word in AX
006becdb  MOVZX ESI,AX                    ; ... taken zero-extended into ESI ...
006becec  MOV AX,SI                       ; ... and handed back as the function's answer
```

The peer-port site reads the same word from another field offset, and the keep-alive reply site
converts a port held in a register. Each site depends on the six bytes leaving the registers and
the pushed word untouched while the import runs, and on the swapped word coming back intact so the
host-order port is what gets reported.

## The oracle

`tools/emu/ntohs_thunk.py` checks that the stock bytes of the jump are what the item claims and
that its operand is still the 0x6cc5ac slot, that the slot resolves to `ntohs`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the one synthetic stack word (also copied to ECX) and the registers arrive for the
import and leave by the same path. `ntohs` takes one argument, so the real call sites have no
remaining arguments to exercise; the oracle passes a synthetic pointer (or zero) instead of a
representative port value, so it checks the thunk's one-word forwarding and registers, not a
real port conversion. At these sites the pass-through is what keeps the reported port the real
one.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b019e 0x6b01a4 /tmp/d.txt
```