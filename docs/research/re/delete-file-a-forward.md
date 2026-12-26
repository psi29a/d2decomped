# The DeleteFileA forwarder, `FUN_00406990`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x406990 0x4069a0` and `XrefsTo 0x406990` on 2026-12-22, and
the import table read with pefile the same day. `d2d` has no counterpart of it:
no DeleteFileA call site was found in the tree (not compared). The oracle is
`tools/emu/delete_file_a_forward.py`; it runs game.exe's own code with a hooked
import:

```sh
cd tools/emu && .venv/bin/python delete_file_a_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00406990` | `delete_file_a_forward` | Eight-byte forward to the KERNEL32 import: pushes its `ECX` argument (the file name) and calls the slot at 0x6cc1a0, which the import table names `DeleteFileA`; answers with whatever the import gives back in `EAX` | no counterpart (not compared) |

## The eight bytes

```
PUSH ECX                       ; 51
CALL dword ptr [0x006cc1a0]    ; ff 15 a0 c1 6c 00
RET                            ; c3
```

The import table names the slot at `0x6cc1a0` as the `KERNEL32.dll`
`DeleteFileA` entry (pefile, 2026-12-22), a stdcall function taking one stack
word: the pointer of the file to delete. So this thunk hands its incoming `ECX`
— the path or file name — to `DeleteFileA` and returns the import's `BOOL`
answer from `EAX`; the bare `RET` leaves `ESP` where the caller had it, the one
argument word having been popped by the callee as stdcall does. The thunk's own instructions keep no frame: they touch no register except
`ESP` through the push and call, and `EAX` receives the import's result. It does
not save `ECX` or `EDX` around the import, so those volatile registers may
change in the real callee; the oracle's synthetic handler happens to return them
unchanged. The two words it leaves below its entry `ESP` (the pushed `ECX` and
the return address the `CALL` wrote) sit in the caller's stack scratch.

automap.md's "Saved maps" section lists this function inside the thin Win32
wrapper family the automap file I/O goes through: "`FUN_00406960` CreateFileA,
`FUN_00406990` DeleteFileA, `FUN_004069a0` CloseHandle, `FUN_004069b0`
ReadFile, ...". The family's wrappers forward to imports the same way.

## Callers

XrefsTo on 2026-12-22 lists three call sites:

- `FUN_00433810` (`tos_text_load`, per its names.tsv row) at `0x43398a`: the
  per-language text file is read into a heap block, its handle closed, and then
  the name deleted — tos_text_load.md:24 describes the load as consuming the
  file. The `ECX` here is the local buffer's path built from the language code.
- `FUN_00457f40` at `0x4580c7` and `0x458188`: the automap index's "Picking the
  file" (automap.md), which walks the save directory and its `<save>\<sub>\`
  fallback deleting candidate `.ma<next>` names while it looks for a usable map.
  bugs.md:59 records the related fault where a damaged `Name.map` makes game.exe
  delete `.ma<next>` with `next` out of range.

## The oracle

`tools/emu/delete_file_a_forward.py` takes over the `0x6cc1a0` slot (its
`DeleteFileA` entry is replaced, the way `make_directory.py` replaces
`CreateDirectoryA`'s), so what it claims is the call the thunk makes: the return
word its `CALL` pushes, the `ESP` the import is entered at relative to the
thunk's entry `ESP`, and the one word above that return address (the pushed
`ECX`); it does not record the registers at import entry. It checks what comes
back — the sentinel the import answers in `EAX`, the final registers, the stack
windows below and above the entry `ESP` holding only the words the body itself
writes. The final-register checks observe the wrapper's own instructions with
the synthetic handler returning each incoming register unchanged; the real
import may clobber volatile `ECX` and `EDX`, which the wrapper does not save.
Five fixed cases
carry distinct register sets over five `ECX` values (a heap pointer, zero, one,
the sign edge `0x80000000` and the unsigned max), then random ones.

`--mutation-check` plants one defect at a time in the model: the recorded event
(`event_not_recorded`, `event_esp_delta_zero`, `event_esp_delta_off_by_four`,
`event_return_word_zero`, `event_arg_is_zero`, `event_arg_come_from_edx`,
`event_arg_is_constant`), the answer (`eax_is_zero`, `eax_is_incoming`), a
register clobbered on the way out (`ecx_clobbered`, `edx_clobbered`,
`ebx_clobbered`, `esi_clobbered`, `edi_clobbered`, `ebp_not_kept`), the stack
(`pushed_word_missing`, `pushed_word_is_edx`, `below_written`, `above_written`)
and an `ESP` off by four or eight. Each mutation is caught at the default count
and at `--count 1` (2026-12-22).