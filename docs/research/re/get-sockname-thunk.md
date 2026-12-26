# The getsockname thunk, `FUN_006b0144`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x6b0144 0x6b014a`, `XrefsTo 0x6b0144` (five references) and local disassemblies of
two call sites, plus a pefile pass over the import directory, on 2026-12-22. The oracle is
`tools/emu/get_sockname_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python get_sockname_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_006b0144` | `get_sockname_thunk` | Six bytes, no frame and no stack word of its own: `JMP dword ptr [0x6cc568]`, the import slot pefile names `WS2_32.dll!getsockname` (imported by name). Each register and any stack word arrive at that import unchanged and its answer comes back | no counterpart: d2d has no network layer, so nothing to compare (not compared) |

## The six bytes and the slot behind them

```
006b0144  JMP dword ptr [0x6cc568]   ; ff 25 68 c5 6c 00   an indirect jump through the import table
```

The loader fills that slot with the address of the DLL function; under the emulator
`tools/emu/emu.py` it already points at one of its stub slots whose import name is `getsockname`, and a call reaching it without a handler makes the harness
report `emu: unstubbed import getsockname`. The oracle keeps that abort as a check next to the cases.

## The call sites

`XrefsTo` lists five references — 0x40e031 inside `FUN_0040df60`, 0x40db6b inside
`FUN_0040d8e0`, 0x40df3d inside `FUN_0040df20`, 0x52b018 inside `FUN_0052afe0` and 0x6c267a
inside `d2d_qsnt_accept`. Two were disassembled here. The listener start passes the accepted
socket from its caller plus a frame-local address:

```
006c266d  PUSH EDX                             ; d2d_qsnt_accept pushes a frame-local address ...
006c2671  PUSH EAX                             ; ... an address inside the client record ([ESI + 0x78]) ...
006c2672  PUSH ECX                             ; ... and the handle from [EBP + 0xc] last, on top
006c2673  MOV dword ptr [EBP + -0x4],0x10      ; a frame word is primed with 0x10 before the call
006c267a  CALL 0x006b0144                      ; three stack words arrive at getsockname
```

At 0x40e031 (`FUN_0040df60`) the handle is re-read from a struct first and then pushed.
`getsockname` only returns a status there; the address it writes into the frame-local buffer
is loaded at 0x40e03d and passed to the `inet_ntoa` thunk at 0x6b013e at 0x40e044, after
`closesocket` runs at 0x40e037. Both sites depend on the six bytes leaving the registers and
the pushed words untouched while the import runs.

## The oracle

`tools/emu/get_sockname_thunk.py` checks that the stock bytes of the jump are what the item
claims and that its operand is still the 0x6cc568 slot, that the slot resolves to `getsockname`,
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
import and leave by the same path. This case family does not supply or observe the real
getsockname arguments (socket handle, name output pointer, namelen pointer) or the output
writes that the call sites perform.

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
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x6b0144 0x6b014a /tmp/d.txt
```