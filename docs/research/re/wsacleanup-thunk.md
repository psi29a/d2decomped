# The WSACleanup thunk, `FUN_0040d8d0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra headless
`Disasm 0x40d8d0 0x40d8d9`, `XrefsTo 0x40d8d0` (eight references) and local disassemblies
of the call sites, plus a pefile pass over the import directory, on 2026-12-22. The oracle
is `tools/emu/wsacleanup_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python wsacleanup_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040d8d0` | `wsacleanup_thunk` | Five bytes, no frame and no stack word of its own: `JMP 0x6b0138`, which is `JMP [0x6cc58c]`, the import slot pefile names `WS2_32.dll!WSACleanup` (ordinal 116, listed as `Ordinal_116` in game-functions.tsv). Each register arrives at that import unchanged and its answer comes back | no counterpart: d2d tears its socket layer down in C++, so nothing to compare (not compared) |

## The five bytes and the slot behind them

```
0040d8d0  JMP 0x006b0138             ; e9 63 28 2a   no frame, no word of its own
006b0138  JMP dword ptr [0x6cc58c]   ; ff 25 8c c5 6c 00   the import slot
```

The first instruction is at `0x40d8d0..0x40d8d4`; the six bytes of the second sit at
`0x6b0138`. The loader fills the slot with the address of the DLL function, and under the
emulator `tools/emu/emu.py` already points it at one of its stub slots: reading the entry
gives an address inside the stub region whose import name is `WSACleanup`, and a call that
reaches it without a handler makes the harness report `emu: unstubbed import WSACleanup`.
That abort is how this item ties the slot to a DLL export instead of to its ordinal, and
the oracle keeps it as a check next to the cases.

`net-join.md` calls the same slot the teardown that follows a resolved host copy, so nothing
here invents a role: the image carries `WS2_32.dll!WSACleanup`, ordinal 116, and that is the
whole of what these five bytes do — hand over the registers and return its answer.

## The call sites

`XrefsTo` lists eight references; each one is a plain `CALL` from inside another function,
and each discards the answer (the next instruction loads EAX or pushes a saved register).

| Site | Function | What happens around the call |
|---|---|---|
| 0x408a33, 0x408a63, 0x408a93, 0x408ac3, 0x408af3 | `FUN_00408a30`, `FUN_00408a60`, `FUN_00408a90`, `FUN_00408ac0`, `FUN_00408af0` | `PUSH EBP; MOV EBP,ESP`, the call, then words from `[EBP+0xc]`/`[EBP+0x10]` (or `[EBP+0x8]`) are pushed with format pointers 0x6cc837 / 0x6cd298 and a level (`5`, `6`, `7`, `0xa`, `0x87f`) for `FUN_00408900`, then `JMP 0x40f960` (log_shutdown) |
| 0x408b92 | `d2d_error_box` (`0x408b20`) | `CALL 0x408090` answers with the value at `[ESP]`, ESI takes it, the call follows, and `PUSH ESI` plus level `6` feed `FUN_00408900` |
| 0x408ebd, 0x408eef | `d2d_error_system_init` (`0x408ce0`) | The same shape twice, with the logged codes `0x576` and `0x577`; between them `CALL 0x681e09` with `-1` pushes and a further log run |

`FUN_00408090` is two instructions, `MOV EAX,[ESP]; RET`, so those sites pass along a value
their own caller left on the stack; the thunk between that read and the log call adds nothing
to it. No site keeps the answer, which matches an import whose result an error path has no
use for.

## The oracle

`tools/emu/wsacleanup_thunk.py` checks that the stock bytes of both jumps are what the item
claims, that the slot resolves to `WSACleanup`, and then calls the thunk with a value preset
in each of EAX through EDI plus EBP — three fixed presets, one of them keeping a nonzero EBP
because `emu.call` clears it, the rest drawn from `--seed`. A handler standing in for the DLL
function reports what it saw: the ESP offset against the entry ESP, the return word above it
and the seven registers. Each case compares that event, EAX, the six registers handed back,
two scratch regions of four dwords under and over the entry ESP, the return word and the final
ESP against a model written from the five bytes alone.

The `--mutation-check` run plants 13 defects in the model, each of them caught: the jump not
taken, the import called twice, a word popped before it, EAX cleared first (`thunk_not_taken`,
`import_called_twice`, `a_word_popped_first`, `eax_cleared_before_the_jump`), the answer lost
or replaced by the caller's EAX, the registers dropped on the way out and EBP reset (`answer_lost`,
`answer_is_the_callers_eax`, `registers_dropped`, `ebp_reset`), a store under or over the frame
(`scratch_written`, `words_above_zeroed`), the return word replaced (`entry_word_replaced`) and
ESP left four words out either way (`esp_off_by_four`, `esp_not_restored`). On 2026-12-22 that
run caught 13 of 13 at the default count of 300 and again at `--count 1`.

Re-check with:

```sh
tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x40d8d0 0x40d8d9 /tmp/d.txt
```