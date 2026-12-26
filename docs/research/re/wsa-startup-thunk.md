# The WSAStartup thunk, `FUN_006b0132`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b0132 0x6b0138`, `XrefsTo 0x6b0132` (seven references) and a local disassembly of
one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/wsa_startup_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python wsa_startup_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b0132` | `wsa_startup_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc564]`, the import slot pefile names `WS2_32.dll!WSAStartup` (imported by name). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b0132  JMP dword ptr [0x6cc564]   ; ff 25 64 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `WSAStartup`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import WSAStartup`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists seven references — 0x40d8af inside `FUN_0040d890`, 0x40d969 inside
`FUN_0040d8e0`, 0x40df89 inside `FUN_0040df60`, 0x52a697 inside `FUN_0052a680`, 0x6bfa97
inside `FUN_006bf760`, 0x6c338f inside `d2d_qsnt_start` and 0x6bf53f inside
`d2d_qs_start_listen`. The one disassembled here is the call at 0x6c338f in
`d2d_qsnt_start` (the other caller, `d2d_qs_start_listen`, calls at 0x6bf53f), where the
call opens Winsock with version 1.1 and a structure address:

```
006c3373  PUSH ESI                     ; d2d_qsnt_start pushes two registers first ...
006c3374  PUSH EDI                     ; ... then prepares a frame-local address
006c3375  LEA EAX,[EBP - 0x194]        ; ... in the function's own frame
006c337b  PUSH EAX                     ; the structure becomes one stack word
006c337e  PUSH 0x101                   ; version 1.1 (MAKEWORD(1, 1)) is the other
006c338f  CALL 0x006b0132              ; WSAStartup(MAKEWORD(1,1), &wsaData)
006c3394  TEST EAX,EAX / JZ            ; a zero answer (success) takes the branch at 0x6c33aa; nonzero is failure
```

The other six sites follow the same shape — two pushed words in front of a version constant
and an address, or a frame set up for them (FUN_0040d890 reserves 0x194 bytes before its
call). The real call sites supply two stack arguments; the oracle below passes only one
synthetic stack word, so it checks the jump's register and stack pass-through rather than both
WSAStartup arguments individually.

## The oracle

`tools/emu/wsa_startup_thunk.py` checks that the stock bytes of the jump are what the item
claims and that its operand is still the 0x6cc564 slot, that the slot resolves to `WSAStartup`,
then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the one synthetic stack word (also copied to ECX) and the registers arrive for the
import and leave by the same path. This case family does not supply or observe the two real
WSAStartup arguments or the WSADATA output that the call sites perform.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b0132 0x6b0138 /tmp/d.txt
```