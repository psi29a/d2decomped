# The executable folder fill, `FUN_00406b60`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x406b60 0x406b95` on 2026-12-14.  d2d has no counterpart of
it: no `GetModuleFileName` call exists in `apps/`, `components/` or `tests/`.
The oracle is `tools/emu/exe_folder_fill.py`; it runs game.exe's own code with
no files and no MPQs:

```sh
cd tools/emu && .venv/bin/python exe_folder_fill.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00406b60` | `exe_folder_fill` | fastcall: `param_1` a buffer, `param_2` its size.  Writes the module path into the buffer with `GetModuleFileNameA(NULL, buffer, size)`, cuts it after its last `\` and answers 1.  Answers 0 when the API returns 0 or when the length comes back equal to `size` | no counterpart |

## `FUN_00406b60` (`exe_folder_fill`)

53 bytes:

```
PUSH ESI
PUSH EDI
MOV  ESI,EDX            ; ESI = size (param_2)
PUSH ESI
MOV  EDI,ECX            ; EDI = buffer (param_1)
PUSH EDI
PUSH 0x0
CALL dword ptr [0x006cc1bc]   ; GetModuleFileNameA(NULL, EDI, ESI)
TEST EAX,EAX
JZ   0x406b90           ; -> EAX = 0
CMP  EAX,ESI
JZ   0x406b90           ; -> EAX = 0 when the length equals the size
PUSH 0x5c               ; '\'
PUSH EDI
CALL 0x004134d0         ; strrchr(buffer, '\')
TEST EAX,EAX
JZ   0x406b88
MOV  byte ptr [EAX + 0x1],0x0
0x406b88: POP EDI
MOV  EAX,0x1
POP  ESI
RET
0x406b90: POP EDI
XOR  EAX,EAX
POP  ESI
RET
```

Both arguments are saved in `ESI`/`EDI` before the import call, and both are
popped on the way out, so the caller's `ESI` and `EDI` come back as they went
in.  The `RET` carries no immediate; the stack is balanced by the two `POP`s.

The import at `0x006cc1bc` is **`KERNEL32.dll GetModuleFileNameA`**, read from
game.exe's import table with `pefile` on 2026-12-14 (`imp.address` of the
`GetModuleFileNameA` entry).  The three arguments are the module handle `NULL`,
the buffer and the size.

`0x004134d0` is the last-match half of `str_find_char_pick`
(`0x00413510`, names.tsv:81): `strrchr(S, c)`.  So the scan finds the last
backslash in the text the API wrote, and `MOV byte ptr [EAX+1],0x0` writes a
NUL over the byte after that separator, which leaves the folder in the buffer.
A path with no backslash keeps the text the API wrote and still answers 1.  The
separator itself survives: `C:\D2\game.exe` becomes `C:\D2\`.

Two answers are 0.  When `GetModuleFileNameA` returns 0 (a failed call) the
buffer is left untouched.  When the returned length equals the size, the path
did not fit and was truncated by the API, so the folder would be cut in the
middle of a name and the function refuses it.  Note that the comparison is with
the size, against the length the API reports; a length of `size - 1` (the longest
path that still fits with its NUL) takes the cut path.

Callers (XrefsTo `0x406b60`, 2026-12-14): `FUN_00405450` at `0x40547a`,
`FUN_00405a70` at `0x405be2`, `d2d_error_system_init` at `0x408d41` and
`d2d_ignorelist_ctor` at `0x61127a`.  [runtime-support.md](runtime-support.md)
records the error-report path ("`FUN_00401740()` if `FUN_00406b60()` is
non-zero") and the System Survey path ("after `FUN_00406b60` (not read), it
appends `SystemSurvey.exe` to a 0x400-byte buffer").  In both of those the
answer is only a yes/no: the caller wants the folder it left in its own buffer.
The neighbour `0x00406ba0` (`install_path_get`) reads the registry's install
path and falls back on the module's folder, which is this function's output.

## The oracle

`tools/emu/exe_folder_fill.py` replaces the import's stub handler (the same
`machine.slots` override `tools/emu/archive_open_drive_retry.py` uses), so each
case supplies the path the API reports and the length it returns, records the
three arguments the call saw, and writes the path NUL-terminated into the
buffer.  The real `strrchr` at `0x4134d0` runs behind it, so the cut comes from
game.exe.  The buffer is filled with `0x2e` (`.`) past the size, which is what
makes a missing NUL visible.

The fixed cases are a plain path, a path with no separator, the API
returning 0, the length equal to the size, a separator at the end, a separator
first and a 4-byte buffer holding only three characters of the path; the rest
up to `--count` are random and draw a root, a file name, one of four buffer
sizes and a reported length that is sometimes 0 or equal to the size.  Each case checks `EIP` at the
return sentinel, `EAX`, the whole buffer, the arguments the import saw and
`ESI`/`EDI` across the pushes.  The `--mutation-check` run (`tools/emu/exe_folder_fill.py --exe /path/to/game.exe --mutation-check`,
2026-12-15) prints `ok: 32 cases for FUN_00406b60 exe_folder_fill`, one `caught
FUN_00406b60.<claim>` line per mutant (`zero_return_ignored`, `size_compare_dropped`,
`cut_dropped`, `cut_at_separator`, `first_separator`, `no_separator_fails` and
`api_handle_wrong`) and `mutants ok`; `--count 1` gives the fixed-case run with the same caught lines.