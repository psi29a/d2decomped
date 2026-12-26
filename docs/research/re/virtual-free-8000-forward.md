# The 0x8000 block release thunk, `FUN_005179a4`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x5179a4 0x5179b8`, `Disasm 0x475f40 0x475fc1`, `Disasm
0x6051f0 0x605210` and `XrefsTo 0x5179a4` on 2026-12-22. The oracle is
`tools/emu/virtual_free_8000_forward.py`; it runs game.exe's own code with the
import stub answering:

```sh
cd tools/emu && .venv/bin/python virtual_free_8000_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005179a4` | `virtual_free_8000_forward` | Fifteen bytes: pushes 0x8000, then 0, then ECX and calls the kernel32!VirtualFree import through the IAT slot at `0x6cc220`, so VirtualFree(ECX, 0, 0x8000); stdcall, the callee pops its three words and this thunk returns with a plain `RET` | no counterpart in d2d (not compared) |

## The fifteen bytes

```
PUSH 0x8000                    ; 68 00 80 00 00
PUSH 0x0                       ; 6a 00
PUSH ECX                       ; 51
CALL dword ptr [0x6cc220]      ; ff 15 20 c2 6c 00
RET                            ; c3
```

The slot at `0x6cc220` is the import address table entry of kernel32!VirtualFree
(the PE import directories name it, confirmed through pefile; measured on
2026-12-22), so the three pushed words go to VirtualFree as its handle, a zero
size and the free type 0x8000. The thunk's own instructions only build those
stack arguments — `ECX` is pushed without being modified — and the import
returns its answer in `EAX`. `ECX` and `EDX` are volatile and are not saved
around the call, so the real import is not guaranteed to preserve them, even
though the oracle's synthetic handler returns them unchanged. After the import
pops its own three words the `RET` restores `ESP` exactly, which is why both
callers call it bare (below).

## Callers

`XrefsTo 0x5179a4` on 2026-12-22 lists six sites in two functions:

- five at `0x475f55`, `0x475f64`, `0x475f73`, `0x475f82` and `0x475f91` in
  `view_blocks_free` (FUN_00475ef0, names.tsv), which releases DAT_007b953c and
  each non-zero handle of DAT_007b9540/44/4c/50; its own row calls these "the
  0x8000-size release". Disassembled at `0x475f40..0x475fc1` on 2026-12-22: each
  site is a bare `CALL 0x5179a4` with no stack cleanup after it.
- one at `0x6051fa` in FUN_006051f0, no names.tsv row: Disassembled at
  `0x6051f0..0x605201` on 2026-12-22, it loads its one stdcall stack argument
  into ECX, calls the thunk only when that argument is non-zero, then answers
  `RET 0x4`.

## The oracle

The rig keeps the IAT slot at `0x6cc220` holding emu's own stub address for
VirtualFree (`0x7f000400`, measured on a fresh `emu.Emu` of this exe) and takes
over that stub slot so the import answers with each case's answer and pops three
words, the way emu's default `w_VirtualFree` stub does. The observables are the
hook event at VirtualFree — the entry-ESP offset (-16: three pushes plus the
call's return word), the carried return word (0x5179b2) and the three argument
words — the IAT word afterwards, the caller's return word at the entry `ESP`, a
scratch buffer nothing may touch, and the registers, ESP and EIP on the way out.

`--mutation-check` plants 17 defects in the model: `free_not_called`,
`esp_at_target_off_by_four`, `carried_word_is_zero`, `handle_arg_is_zero`,
`size_arg_is_one`, `type_arg_is_decommit`, `final_eax_is_zero`, `ecx_not_kept`,
`ebx_is_zero`, `edx_is_zero`, `esi_not_kept`, `edi_is_zero`,
`ebp_is_zero_final`, `final_slot_is_zero`, `entry_word_missing`,
`esp_off_by_four` and `heap_written`; the run catches each of them at the
default count and at `--count 1` (both runs on 2026-12-22).