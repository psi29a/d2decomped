# The WSACleanup jump, `FUN_006b0138`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b0138 0x6b013e`, `XrefsTo 0x6b0138` (five references, one of them the jump T659
named) and a local disassembly of one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/wsa_cleanup_jump.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python wsa_cleanup_jump.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b0138` | `wsa_cleanup_jump` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc58c]`, the import slot pefile names `WS2_32.dll!WSACleanup` (ordinal 116, listed as `Ordinal_116` in game-functions.tsv alongside the tail jump at 0x40d8d0). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b0138  JMP dword ptr [0x6cc58c]   ; ff 25 8c c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import is named `WS2_32.dll!WSACleanup` (ordinal 116), and a call reaching it without a
handler makes the harness report `emu: unstubbed import WSACleanup`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists five references — 0x40d8d0 (the tail jump T659 already named, an
`UNCONDITIONAL_JUMP` into this same slot), 0x40e05c inside `FUN_0040df60`, two calls inside
`FUN_0040e0d0` (0x40e174 and 0x40e184) and 0x6c01ed inside `d2d_qs_shutdown`. The one
disassembled here closes a table of sockets first and then releases Winsock once:

```
006c01d3  MOV ECX,[ESI]              ; d2d_qs_shutdown walks an array of socket handles ...
006c01d5  CMP ECX,-0x1 / JZ          ; ... skipping the invalid ones ...
006c01da  CALL 0x0040d880            ; ... and closing the valid ones through the closesocket wrapper
006c01ed  CALL 0x006b0138            ; WSACleanup(), no arguments of its own
006c01f2  MOV EBX,[0x006cc1fc]       ; an indirect call follows, unrelated to the cleanup
```

The other three call sites follow the same no-argument shape; `WSACleanup` takes nothing and
answers with a status in EAX. The six bytes hand the registers over unchanged.

## The oracle

`tools/emu/wsa_cleanup_jump.py` checks that the stock bytes of the jump are what the item
claims and that its operand is still the 0x6cc58c slot, that the slot resolves to
`WSACleanup`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — with no arguments of its own to carry, this one only has to leave the registers and
the stack alone on the way in and out.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b0138 0x6b013e /tmp/d.txt
```