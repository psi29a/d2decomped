# The IME open-status thunk, `FUN_006b00ba`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b00ba 0x6b00c1`, `XrefsTo 0x6b00ba` (four references) and a local disassembly of one
call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/imm_get_open_status_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python imm_get_open_status_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b00ba` | `imm_get_open_status_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc0f4]`, the import slot pefile names `IMM32.dll!ImmGetOpenStatus` (imported by name). game-functions.tsv already lists the entry under that name. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no IME layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b00ba  JMP dword ptr [0x6cc0f4]   ; ff 25 f4 c0 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is
`ImmGetOpenStatus`, and a call reaching it without a handler makes the harness report
`emu: unstubbed import ImmGetOpenStatus`. The oracle keeps that abort as a check next to the
cases. The next six bytes are the same shape through 0x6cc0f8, which is why this page states the
operand rather than leaving the slot implicit.

## The call sites

`XrefsTo` lists four references: 0x47abad in `FUN_0047aa60`, and 0x47ae60, 0x47ae80 and 0x47aea0
in `FUN_0047ae00`. These sites differ from the release thunk's: they push a word — EDI, an IME
context handle the code holds — call, and branch on the answer:

```
0047ae5f  PUSH EDI                   ; the context handle becomes this thunk's stack word
0047ae60  CALL 0x006b00ba
0047ae65  TEST EAX,EAX               ; a zero answer goes to 0x47aebf
0047ae67  JZ 0x0047aebf
0047ae69  MOV byte ptr [0x007bb5e0],0x1
0047ae70  MOV dword ptr [0x007bb5f0],0x4
```

Nothing else happens here: the six bytes hand over the registers, hand back the import's answer
and leave the caller's memory alone. That the sites test it is why this oracle's cases vary the
answer instead of fixing it, and a mutation that drops it or swaps it for the caller's EAX shows.

## The oracle

`tools/emu/imm_get_open_status_thunk.py` checks that the stock bytes of the jump are what the
item claims and that its operand is still the 0x6cc0f4 slot, that the slot resolves to
`ImmGetOpenStatus`, then calls the thunk with a value preset in each of EAX through EDI plus EBP —
three fixed presets, one keeping a nonzero EBP because `emu.call` clears it, the rest drawn from
`--seed`. Half of the cases also hand over a caller buffer: a heap address whose first four
dwords are filled with a pattern, passed both as ECX and as the stack word. A handler standing in
for the DLL function reports what it saw — the ESP offset against the entry ESP, the return word
above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing into the
caller's data.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b00ba 0x6b00c1 /tmp/d.txt
```