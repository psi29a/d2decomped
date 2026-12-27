# The close-socket thunk, `FUN_006b012c`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b012c 0x6b0132`, `XrefsTo 0x6b012c` (four references, one in each of four callers), plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/close_socket_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python close_socket_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b012c` | `close_socket_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc5a4]`, the import slot pefile names `WS2_32.dll!closesocket` (imported by name). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b012c  JMP dword ptr [0x6cc5a4]   ; ff 25 a4 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `closesocket`, and a call reaching it without a handler makes the
harness report `emu: unstubbed import closesocket`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists four references — 0x40d881 inside `FUN_0040d880`, 0x40dc2a inside
`FUN_0040dbd0`, 0x40ddbd inside `FUN_0040dd80` and 0x40e037 inside `FUN_0040df60` — each a
`CALL 0x6b012c` with one pushed stack word, a socket handle:

```
0040d880  PUSH ECX                   ; FUN_0040d880 is the one-word wrapper whose only job is that push ...
0040d881  CALL 0x006b012c            ; closesocket(hsocket), handle arrives in ECX and as the stack word
0040d886  RET                        ; ... and the answer comes back in EAX untouched
```

The other three sites read their handle from a struct or keep it in a register: at
0x40dc2a the `CMP EAX,-1` after the call tests the import's return value, not the pushed
handle; at 0x40ddbd the handle is re-read from `[ESI + 0x8]`; and at 0x40e037 the socket in
ESI was returned earlier by the `socket` thunk at 0x6b016e (call at 0x40dfd1), while the
`getsockname` thunk at 0x6b0144 called just above only returns a status. Each site depends
on the six bytes leaving the registers and the pushed handle untouched while the import
runs.

## The oracle

`tools/emu/close_socket_thunk.py` checks that the stock bytes of the jump are what the item
claims and that its operand is still the 0x6cc5a4 slot, that the slot resolves to `closesocket`,
then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the socket handle arrives for the import and leaves by the same path.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b012c 0x6b0132 /tmp/d.txt
```