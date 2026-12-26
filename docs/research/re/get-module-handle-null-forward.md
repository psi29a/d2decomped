# The GetModuleHandleA(NULL) forwarder, `FUN_0041bef0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x41bef0 0x41bf00` and `XrefsTo 0x41bef0` on 2026-12-22, and
the import table read with pefile the same day. `d2d` has no counterpart of it:
no GetModuleHandle call site was found in the source tree (not compared). The
oracle is `tools/emu/get_module_handle_null_forward.py`; it runs game.exe's own
code with a hooked import:

```sh
cd tools/emu && .venv/bin/python get_module_handle_null_forward.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041bef0` | `get_module_handle_null_forward` | Nine-byte forward to the KERNEL32 import: pushes the constant 0 and calls the slot at 0x6cc198, which the import table names `GetModuleHandleA`; answers with whatever the import gives back in `EAX`, the running executable's own module handle | no counterpart (not compared) |

## The nine bytes

```
PUSH 0x0                       ; 6a 00
CALL dword ptr [0x006cc198]    ; ff 15 98 c1 6c 00
RET                            ; c3
```

then ten `cc` padding bytes from `0x41bef9` (the image dump, 2026-12-22). The
import table names the slot at
`0x6cc198` as the `KERNEL32.dll` `GetModuleHandleA` entry (pefile, 2026-12-22),
a stdcall function taking one stack word: a module name, or 0 for the running
executable itself. So this thunk asks for the game's own module handle and
returns the import's answer from `EAX`. The zero the body pushes is its only
contribution: with no other instruction, the observable of the call is exactly
that word.

Two documents already describe what it answers. storm-cmd.md:177 loads the
Storm command error strings "with LoadStringA from Storm's module handle
(`FUN_0041bef0`)". And tools/emu/storm_signature_verify.py:53-54 lists it among
the functions that run natively there — "`GetModuleHandleA(NULL)`, which leaves
EAX at the image base" — the same value `emu.py`'s built-in handler
(`w_GetModuleHandleA`) returns for this import, and what the oracle answers here.

## Callers

XrefsTo on 2026-12-22 lists six call sites over four caller functions:
`FUN_004172f0` (`storm_verify_signature`, per its names.tsv row) at `0x417543`,
`0x417552` and `0x417578`; `FUN_006c3e10` (the Storm command error reporter of
storm-cmd.md, which loads its messages with LoadStringA from this handle) at
`0x6c3e79`; and `FUN_0041c0f0` (`storm_msg_table_register`) and the unnamed
`FUN_0041c170` at `0x41c126` and `0x41c181`.

## The oracle

`tools/emu/get_module_handle_null_forward.py` takes over the `0x6cc198` slot
(its `GetModuleHandleA` entry is replaced, the way `make_directory.py` replaces
`CreateDirectoryA`'s), so what it claims is the call the thunk makes: the return
word its `CALL` pushes, the `ESP` the import is entered at relative to the
thunk's entry `ESP`, and the one word above that return address (the pushed
zero); it does not record the registers at import entry. It checks what comes
back — the image base the import answers in `EAX`, the final registers, the
stack windows below and above the entry `ESP` holding only the words the body
itself writes. The final-register checks observe the wrapper's own instructions
with the synthetic handler returning each incoming register unchanged; the
real import may clobber volatile `ECX` and `EDX`, which the wrapper does not
save. Five fixed
cases carry distinct register sets over five seeds; the pushed word is a
constant zero, and each run checks it stayed 0.

`--mutation-check` plants one defect at a time in the model: the recorded event
(`event_not_recorded`, `event_esp_delta_zero`, `event_esp_delta_off_by_four`,
`event_return_word_zero`, `event_arg_is_ecx`, `event_arg_is_one`,
`event_arg_is_incoming_eax`), the answer (`eax_is_zero`, `eax_is_incoming`), a
register clobbered on the way out (`ecx_clobbered`, `edx_clobbered`,
`ebx_clobbered`, `esi_clobbered`, `edi_clobbered`, `ebp_not_kept`), the stack
(`pushed_word_missing`, `pushed_word_is_ecx`, `below_written`, `above_written`)
and an `ESP` off by four or eight. Each mutation is caught at the default count
and at `--count 1` (2026-12-22).