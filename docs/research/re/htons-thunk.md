# The htons thunk, `FUN_006b0156`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b0156 0x6b015c`, `XrefsTo 0x6b0156` (seven references) and a local disassembly of
one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/htons_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python htons_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b0156` | `htons_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc570]`, the import slot pefile names `WS2_32.dll!htons` (imported by name). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b0156  JMP dword ptr [0x6cc570]   ; ff 25 70 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `htons`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import htons`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists seven references — 0x40dfe8 inside `FUN_0040df60`, 0x40daa7 inside
`FUN_0040d8e0`, 0x51f3d9 and 0x51f3f8 inside `d2d_bnftp_thread`, 0x52a6da inside `FUN_0052a680`,
0x6c320d inside `d2d_qsnt_init` and 0x6c3c09 inside `FUN_006c3b50`. The one disassembled here is
the listener's own port conversion:

```
006c31f5  MOV ECX,[EBP + -0x1c]         ; d2d_qsnt_init reads a port from its frame ...
006c31fd  PUSH ECX                      ; ... and pushes it as this call's one stack word
006c3207  MOV word ptr [EBP + -0x14],0x2 ; the sockaddr_in family field is written too ...
006c320d  CALL 0x006b0156               ; htons(port) -> network order in AX
006c3219  MOV word ptr [EBP + -0x12],AX ; ... and the answer becomes the port field of that structure
```

The FTP thread sites convert a listen or connect port held in a register; `htons` takes the
value in the low word of its argument and answers with the swapped word. Each site depends on
the six bytes leaving the registers and the pushed word untouched while the import runs, and on
the answer coming back intact so the following store keeps the real port.

## The oracle

`tools/emu/htons_thunk.py` checks that the stock bytes of the jump are what the item claims and
that its operand is still the 0x6cc570 slot, that the slot resolves to `htons`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the pushed port arrives for the import and leaves by the same path, which at these sites
is what keeps the following store of the swapped word meaningful.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b0156 0x6b015c /tmp/d.txt
```