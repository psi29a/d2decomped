# The existing-file-or-not thunk, `FUN_00415940`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x415940 0x415970`, `Disasm 0x415b00 0x415b90`, `Disasm
0x41bae0 0x41bb00` and `XrefsTo 0x415940` on 2026-12-22. The oracle is
`tools/emu/existing_file_not_directory.py`; it runs game.exe's own code with
the import stub answering:

```sh
cd tools/emu && .venv/bin/python existing_file_not_directory.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00415940` | `existing_file_not_directory` | Sixteen bytes: pushes the path in EAX, calls kernel32!GetFileAttributesA through the IAT slot at `0x6cc1b0`, then answers `~(attr >> 4) & 1` — one when FILE_ATTRIBUTE_DIRECTORY (bit 4) is clear, zero otherwise; a missing path returns INVALID_HANDLE_VALUE, whose bit 4 is set, so it also answers zero | no counterpart in d2d (not compared) |

## The sixteen bytes

```
PUSH EAX                   ; 50
CALL dword ptr [0x6cc1b0]  ; ff 15 b0 c1 6c 00
SHR EAX,0x4                ; c1 e8 04
NOT EAX                    ; f7 d0
AND EAX,0x1                ; 83 e0 01
RET                        ; c3
```

The slot at `0x6cc1b0` is the import address table entry of
kernel32!GetFileAttributesA (the PE import directories name it, confirmed
through pefile; a fresh `emu.Emu` of this exe hands that slot the stub at
`0x7f000240`, measured on 2026-12-22). GetFileAttributesA is stdcall and pops
its one word — emu's own stub returns `(0xFFFFFFFF, 1)` the same way — which is
why the thunk ends in a plain `RET` with no stack adjustment. storm-file.md
already reads this function inside FUN_00415b00's row: "returns 1 if that is an
existing file (`FUN_00415940`: `GetFileAttributesA`, not a directory)".

## Callers

`XrefsTo 0x415940` on 2026-12-22 lists four sites in two functions:

- three at `0x415b21`, `0x415b62` and `0x415b7b` in FUN_00415b00
  (storm-file.md's row: the flag-2 path "the exe folder plus the name's last
  part" and the flag-1 path both end with this check; its callers are the
  archive search FUN_00417f10 and FUN_0041bca0). Disassembled at
  `0x415b00..0x415b90` on 2026-12-22, each site loads EAX with the resolved
  path buffer and discards nothing: the flag-2 site tests the answer with
  `TEST`/`JNZ`, the other two let it stand as the function's return value.
- one at `0x41baea` in sfile_open_plain (FUN_0041ba60, names.tsv — its row is
  the plain-file archive open). Disassembled at `0x41bae0..0x41bb00` on
  2026-12-22, it tests a stack path buffer (a `-0x108` local) through this
  thunk and branches on the answer at `0x41baf1`.

## The oracle

The rig keeps the IAT slot at `0x6cc1b0` holding emu's own stub address for
GetFileAttributesA and takes over that stub slot so the import answers with each
case's attributes word and pops one word, the way emu's default
`w_GetFileAttributesA` stub does. The observables are the hook event at
GetFileAttributesA — the entry-ESP offset (-8: the push plus the call's return
word), the carried return word (0x415947) and the path word — a scratch buffer
nothing may touch, the caller's return word at the entry `ESP`, and the
registers, ESP and EIP on the way out.

`--mutation-check` plants 18 defects in the model: `attr_call_skipped`,
`esp_at_target_off_by_four`, `ret_word_clobbered`, `path_arg_is_zero`,
`bit_four_not_inverted`, `shift_off_by_one`, `mask_dropped`, `answer_inverted`,
`final_eax_is_always_one`, `ecx_not_kept`, `ebx_is_zero`, `edx_is_zero`,
`esi_not_kept`, `edi_is_zero`, `ebp_is_zero_final`, `entry_word_missing`,
`esp_off_by_four` and `heap_written`; the run catches each of them at the
default count and at `--count 1` (both runs on 2026-12-22).