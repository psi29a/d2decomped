# The inet_ntoa thunk, `FUN_006b013e`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b013e 0x6b0144`, `XrefsTo 0x6b013e` (22 references in 17 distinct functions) and a
local disassembly of one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/inet_ntoa_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python inet_ntoa_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b013e` | `inet_ntoa_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc574]`, the import slot pefile names `WS2_32.dll!inet_ntoa` (imported by name). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b013e  JMP dword ptr [0x6cc574]   ; ff 25 74 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `inet_ntoa`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import inet_ntoa`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists 22 references across 17 distinct functions — the client-list helpers
(`d2d_qs_remove_client`, `d2d_qs_hack_list_ip`, `d2d_qs_disconnect_ip`), the message paths
(`d2d_qs_process_msg`, `d2d_qsnt_accept`) and a handful of game-side functions. The one
disassembled here is `d2d_qs_client_ip_text`, which walks a client list under the queue's
critical section, matches an address word and then formats the match:

```
006bede7  MOV EAX,[ESI + 0x18]         ; the client's stored address ...
006bedea  PUSH EAX                     ; ... becomes this call's one stack word
006bedeb  CALL 0x006b013e              ; inet_ntoa(addr) -> a static "a.b.c.d" string
006bedf0  MOV ECX,[EBP + 0x14]         ; the answer in EAX is then pushed with a buffer ...
006bedf9  CALL 0x004135d0              ; ... and appended to it by a local helper
```

Each site depends on the six bytes leaving the registers and the pushed address untouched,
and on the pointer coming back intact so the caller can use the static string.

## The oracle

`tools/emu/inet_ntoa_thunk.py` checks that the stock bytes of the jump are what the item claims
and that its operand is still the 0x6cc574 slot, that the slot resolves to `inet_ntoa`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the pushed address arrives for the import and the answer comes back by the same path,
which at these sites is what keeps the following append running on a valid string pointer.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b013e 0x6b0144 /tmp/d.txt
```