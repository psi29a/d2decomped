# The candidate-count thunk, `FUN_006b00d2`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b00d2 0x6b00d9`, `XrefsTo 0x6b00d2` (one reference) and a local disassembly of its
call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/imm_candidate_count_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python imm_candidate_count_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b00d2` | `imm_candidate_count_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc110]`, the import slot pefile names `IMM32.dll!ImmGetCandidateListCountA` (imported by name). game-functions.tsv already lists the entry under that name. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no IME layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b00d2  JMP dword ptr [0x6cc110]   ; ff 25 10 c1 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is
`ImmGetCandidateListCountA`, and a call reaching it without a handler makes the harness report
`emu: unstubbed import ImmGetCandidateListCountA`. The oracle keeps that abort as a check next to
the cases.

## The call site

`XrefsTo` lists one reference, 0x47ad6a inside `FUN_0047ad60`:

```
0047ad60  PUSH EBP / MOV EBP,ESP        ; a frame, so the next two words are its own
0047ad63  PUSH ECX / PUSH ESI
0047ad65  LEA EAX,[EBP + -0x4]          ; a frame-local address ...
0047ad68  PUSH EAX                      ; ... becomes one stack word of this call
0047ad69  PUSH EDI                      ; an IME context handle is the other
0047ad6a  CALL 0x006b00d2
0047ad76  MOV ESI,EAX                   ; the answer is kept in ESI ...
0047ad78  CALL 0x006b00cc               ; ... and the candidate-list thunk follows at 0x47ad78
```

Both words arrive on the stack for the import, and the code then reads them back: the answer in
ESI is tested against zero at 0x47ad81 before any candidate list is touched. The six bytes
themselves hand over the registers, hand back the import's answer and leave the caller's memory
alone — which matters here because the frame-local address they pass is where a count would land.

## The oracle

`tools/emu/imm_candidate_count_thunk.py` checks that the stock bytes of the jump are what the item
claims and that its operand is still the 0x6cc110 slot, that the slot resolves to
`ImmGetCandidateListCountA`, then calls the thunk with a value preset in each of EAX through EDI
plus EBP — three fixed presets, one keeping a nonzero EBP because `emu.call` clears it, the rest
drawn from `--seed`. Half of the cases also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern, passed both as ECX and as the stack word. A handler standing in
for the DLL function reports what it saw — the ESP offset against the entry ESP, the return word
above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing into the
caller's data, which for this site is the difference between a count landing in its frame-local and
not.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b00d2 0x6b00d9 /tmp/d.txt
```