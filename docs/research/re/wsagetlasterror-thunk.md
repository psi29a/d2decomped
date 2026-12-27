# The WSAGetLastError thunk, `FUN_006b0168`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b0168 0x6b016e`, `XrefsTo 0x6b0168` (28 references) and a local disassembly of
one call site, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/wsagetlasterror_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python wsagetlasterror_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b0168` | `wsagetlasterror_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc598]`, the import slot pefile names `WS2_32.dll!WSAGetLastError` (imported by name). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b0168  JMP dword ptr [0x6cc598]   ; ff 25 98 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `WSAGetLastError`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import WSAGetLastError`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists 28 references spread over 21 distinct functions: 0x40dc34 inside `FUN_0040dbd0`,
two inside `FUN_0040d8e0` (0x40d9c0, 0x40dad0), 0x40dc9c inside `FUN_0040dc60`, two inside
`d2d_socket_send_locked` (0x40dd1a, 0x40dd47), 0x40dd99 inside `FUN_0040dd80`, 0x40de6b inside
`FUN_0040ddf0`, 0x40e11f inside `FUN_0040e0d0`, 0x6c2d00 inside `d2d_qsnt_send`, two inside
`d2d_qs_close_client` (0x6c04e0, 0x6c0506), 0x6c342b inside `d2d_qs98_send`, 0x6bc063 inside
`FUN_006bc030`, 0x52ae15 inside `FUN_0052ae00`, an unconditional jump from `Ordinal_111` at
0x52b910, two inside `FUN_0051bee0` (0x51bf11, 0x51c098), 0x51cd2b inside `FUN_0051ca90`,
0x52a6b1 inside `FUN_0052a680`, two inside `FUN_0052ab00` (0x52ab79, 0x52ad39), three inside
`d2d_qsnt_init` (0x6c317f, 0x6c3227, 0x6c3264), 0x6c24d3 inside `d2d_qsnt_accept`, 0x6c38d5
inside `FUN_006c3470` and 0x52a882 inside `FUN_0052a7e0`. The one disassembled here is the pair
in `d2d_socket_send_locked`:

```
0040dcf5  CALL 0x006b017a                ; send of the queued bytes -> EAX holds what it did
0040dcfa  CMP EAX,EDI                    ; EDI is the count that was asked for ...
0040dcfd  JNZ 0x0040dd15                 ; ... a short count falls into this pair of tests
0040dd15  CMP EAX,-0x1                   ; -1 marks the send as failed outright
0040dd18  JNZ 0x0040dd47                 ; a short count that is not -1 skips the error read
0040dd1a  CALL 0x006b0168                ; WSAGetLastError -> EAX holds the error code
0040dd1f  CMP EAX,0x2733                 ; 10035 is WSAEWOULDBLOCK ...
0040dd24  MOV dword ptr [ESI + 0x34],EAX ; ... stored into the socket struct's error field either way
0040dd27  JZ 0x0040dd56                  ; and a would-block answer takes a separate branch
```

The other sites read the error code the same way: right after a send, recv or connect that went
wrong. `WSAGetLastError` takes no argument and answers with the code of the call that failed last on
this thread. Each site depends on the six bytes leaving the registers and any stack word untouched
while the import runs, and on the answer coming back intact so the store into the socket struct
records the real code.

## The oracle

`tools/emu/wsagetlasterror_thunk.py` checks that the stock bytes of the jump are what the item claims and
that its operand is still the 0x6cc598 slot, that the slot resolves to `WSAGetLastError`, then calls
the thunk with a value preset in each of EAX through EDI plus EBP — three fixed presets, one
keeping a nonzero EBP because `emu.call` clears it, the rest drawn from `--seed`. Half of the cases
also hand over a caller buffer: a heap address whose first four dwords are filled with a pattern,
passed both as ECX and as the stack word. A handler standing in for the DLL function reports what
it saw — the ESP offset against the entry ESP, the return word above it and the seven registers.

Each case compares that event, EAX, the six registers handed back, four dwords of scratch under
and over the entry ESP (eight dwords total, including the return word), the buffer contents, the return word and the final ESP against a model
written from the six bytes alone. The buffer cases are what show the thunk writing nothing of its own into the caller's
data — the one synthetic stack word (also copied to ECX) and the registers arrive for the
import and leave by the same path. This case family does not supply or observe real call-site
arguments; the pass-through is what keeps the error-code store that follows it faithful.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b0168 0x6b016e /tmp/d.txt
```