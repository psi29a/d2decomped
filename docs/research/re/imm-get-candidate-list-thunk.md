# The candidate-list thunk, `FUN_006b00cc`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b00cc 0x6b00d3`, `XrefsTo 0x6b00cc` (two references) and a local disassembly of one
call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/imm_get_candidate_list_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python imm_get_candidate_list_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b00cc` | `imm_get_candidate_list_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc114]`, the import slot pefile names `IMM32.dll!ImmGetCandidateListA` (imported by name). game-functions.tsv already lists the entry under that name. Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no IME layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b00cc  JMP dword ptr [0x6cc114]   ; ff 25 14 c1 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is
`ImmGetCandidateListA`, and a call reaching it without a handler makes the harness report
`emu: unstubbed import ImmGetCandidateListA`. The oracle keeps that abort as a check next to the
cases, which is where the ordinal in game-functions.tsv gets its export name.

## The call sites

`XrefsTo` lists two references, both inside `FUN_0047ad60`: 0x47ad78 and 0x47adbd. Both push a
word and test what comes back:

```
0047ad6a  CALL 0x006b00d2             ; the thunk six bytes over, which takes a count word
0047ad76  MOV ESI,EAX
0047ad78  CALL 0x006b00cc             ; its stack word is EDI, pushed at 0x47ad75
0047ad7d  TEST EAX,EAX                ; a zero answer or a zero ESI goes to 0x47adef
0047ad7f  JZ 0x0047adef
0047ad81  TEST ESI,ESI
0047ad83  JZ 0x0047adef
```

That neighbour at 0x6b00d2 is a separate item (imm-candidate-count-thunk.md), and the two together
are how this code asks the IME how many candidate lists there are and then reads one.

## The oracle

`tools/emu/imm_get_candidate_list_thunk.py` checks that the stock bytes of the jump are what the
item claims and that its operand is still the 0x6cc114 slot, that the slot resolves to
`ImmGetCandidateListA`, then calls the thunk with a value preset in each of EAX through EDI plus
EBP — three fixed presets, one keeping a nonzero EBP because `emu.call` clears it, the rest drawn
from `--seed`. Half of the cases also hand over a caller buffer: a heap address whose first four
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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b00cc 0x6b00d3 /tmp/d.txt
```