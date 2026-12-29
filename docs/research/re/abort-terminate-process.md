# The abort idiom, `FUN_005173df`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x5173df 0x517400`, `Disasm 0x517423 0x5174a0`, `Disasm
0x5178d0 0x5178f0` and `XrefsTo 0x5173df` on 2026-12-22. The oracle is
`tools/emu/abort_terminate_process.py`; it runs game.exe's own code with both
import stubs answering:

```sh
cd tools/emu && .venv/bin/python abort_terminate_process.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005173df` | `abort_terminate_process` | Sixteen bytes: pushes -1, calls kernel32!GetCurrentProcess through the IAT at `0x6cc13c`, pushes the handle and calls kernel32!TerminateProcess through the IAT at `0x6cc274` — TerminateProcess(GetCurrentProcess(), -1); both imports pop their own words and a plain `RET` follows | no counterpart in d2d (not compared) |

## The sixteen bytes

```
PUSH -0x1                   ; 6a ff
CALL dword ptr [0x6cc13c]   ; ff 15 3c c1 6c 00   GetCurrentProcess
PUSH EAX                    ; 50
CALL dword ptr [0x6cc274]   ; ff 15 74 c2 6c 00   TerminateProcess
RET                         ; c3
```

The two slots are import address table entries (the PE import directories name
them, confirmed through pefile; a fresh `emu.Emu` of this exe hands `0x6cc13c`
the stub at `0x7f000070` for kernel32!GetCurrentProcess and `0x6cc274` the
stub at `0x7f000550` for kernel32!TerminateProcess, measured on 2026-12-22).
The pushed -1 is the word TerminateProcess's second parameter reads —
GetCurrentProcess takes no parameter and leaves it under the pushed handle —
so the call is TerminateProcess(handle, -1), the standard abort. Both imports
are stdcall and pop their own words (two for TerminateProcess, none for
GetCurrentProcess), which is why the trailing `RET` lands on the caller's
return word with nothing left to clean. TerminateProcess does not normally
return; when it does the thunk hands its answer through in EAX.

## Callers

`XrefsTo 0x5173df` on 2026-12-22 lists three sites:

- `0x5178d6` in cookie_wrapper_5173df (names.tsv — the report answer is not 4,
  so this path calls the abort and selects 0 if it returns; the cookie check at
  0x5178e2 runs afterward, while an answer of 4 selects 1 without this call;
  Disassembled at `0x5178d0..0x5178f0` on 2026-12-22).
- `0x517403` in FUN_005173ef, no names.tsv row — a wrapper that shows a stack
  string through MessageBoxA (the import at `0x6cc464`, flags 0x2010) and then
  calls this.
- `0x517488` in FUN_00517423, no names.tsv row. Disassembled at
  `0x517423..0x5174a0` on 2026-12-22, it is an exception filter: it runs an
  optional callback at `[0x881834]`, formats a message with wsprintfA under the
  tag at `0x6debe8`, shows it with MessageBoxA over the caption pointer at
  `[0x6cc848]`, and calls this abort when the box answers 3 (IDABORT); any
  other answer returns whether the box answered 4 (IDRETRY).

## The oracle

The rig keeps both IAT slots holding emu's own stub addresses for the two
imports and takes over those stub slots: GetCurrentProcess hands out the case's
handle and pops nothing, TerminateProcess answers with the case's answer and
pops two words, the way its stdcall form does. The observables are the two hook
events — the entry-ESP offsets at each import (-8 for GetCurrentProcess, -12
for TerminateProcess), each carried return word (0x5173e7 and 0x5173ee), the
pushed -1 word, the handle TerminateProcess receives and its exit-code word —
a scratch buffer nothing may touch, the caller's return word at the entry
`ESP`, and the registers, ESP and EIP on the way out.

`--mutation-check` plants 19 defects in the model: `first_call_skipped`,
`second_call_skipped`, `esp_off_by_four_at_first`, `esp_off_by_four_at_second`,
`ret_word_clobbered_at_first`, `ret_word_clobbered_at_second`,
`pushed_word_is_zero`, `handle_lost`, `exit_word_is_zero`,
`final_eax_is_one`, `ecx_not_kept`, `ebx_is_zero`, `edx_is_zero`,
`esi_not_kept`, `edi_is_zero`, `ebp_is_zero_final`, `entry_word_missing`,
`esp_off_by_four_after` and `heap_written`; the run catches each of them at the
default count and at `--count 1` (both runs on 2026-12-22).