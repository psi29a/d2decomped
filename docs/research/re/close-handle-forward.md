# The CloseHandle forwarder, `FUN_004069a0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x4069a0 0x4069b0` and `XrefsTo 0x4069a0` on 2026-12-22, and
the import table read with pefile the same day. `d2d` has no counterpart of it:
no CloseHandle call site was found in the game source (not compared). The oracle
is `tools/emu/close_handle_forward.py`; it runs game.exe's own code with a hooked
import:

```sh
cd tools/emu && .venv/bin/python close_handle_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004069a0` | `close_handle_forward` | Eight-byte forward to the KERNEL32 import: pushes its `ECX` argument (the handle) and calls the slot at 0x6cc134, which the import table names `CloseHandle`; answers with whatever the import gives back in `EAX` | no counterpart (not compared) |

## The eight bytes

```
PUSH ECX                       ; 51
CALL dword ptr [0x006cc134]    ; ff 15 34 c1 6c 00
RET                            ; c3
```

The import table names the slot at `0x6cc134` as the `KERNEL32.dll`
`CloseHandle` entry (pefile, 2026-12-22), a stdcall function taking one stack
word: the handle to close. So this thunk hands its incoming `ECX` — the file or
object handle — to `CloseHandle` and returns the import's `BOOL` answer from
`EAX`; the bare `RET` leaves `ESP` where the caller had it, the one argument
word having been popped by the callee as stdcall does. The thunk's own instructions keep no frame: they touch no register except
`ESP` through the push and call, and `EAX` receives the import's result. It does
not save `ECX` or `EDX` around the import, so those volatile registers may
change in the real callee; the oracle's synthetic handler happens to return them
unchanged. The two words it leaves below its entry `ESP` (the pushed `ECX` and
the return address the `CALL` wrote) sit in the caller's stack scratch.

automap.md's "Saved maps" section lists this function inside the thin Win32
wrapper family the automap file I/O goes through: "`FUN_00406960` CreateFileA,
`FUN_00406990` DeleteFileA, `FUN_004069a0` CloseHandle, `FUN_004069b0` ReadFile,
...". The family's wrappers forward to imports the same way; the sibling
DeleteFileA forward is delete-file-a-forward.md.

## Callers

XrefsTo on 2026-12-22 lists 21 call sites over 17 caller functions, counted from
the tool output: among them `FUN_00433810` (`tos_text_load`, per its names.tsv
row) at `0x43397f` — the text file's handle closed after it has been read, the
step tos_text_load.md:24 describes — `d2d_screenshot_save` at `0x4fa00b`,
`d2d_keyconfig_defaults` at `0x469972`, `d2d_patch_extract` at `0x51e9a3` and
`d2d_bnftp_recv_file` twice at `0x51ec31` and `0x51ecdc`. Among the fifteen
unlisted sites, `bnclient_write_cached_file` also calls this wrapper (names.tsv;
bnclient-write-cached-file.md), and the other fourteen sit in callers that
names.tsv leaves as FUN_xxxxxxxx. The XrefsTo output above covers these 21
sites and nothing else.

## The oracle

`tools/emu/close_handle_forward.py` takes over the `0x6cc134` slot (its
`CloseHandle` entry is replaced, the way `make_directory.py` replaces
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