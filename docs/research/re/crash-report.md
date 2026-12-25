# Crash reports (`crashy`, 0x401000 .. 0x405710) — game.exe 1.14d

The start of `.text` is a small crash-report library: the RTTI name
`.?AVReport@crashy@@` (`0x74c6d0`) names its report class. Fog's crash
handler `FUN_004082e0` (`Src/ErrorManager.cpp`, runtime-support.md "The
crash handler's flag") drives it: it writes `Crash.txt` and
`Minidump.dmp` into a new folder and starts `BlizzardError.exe` to send
them. `FUN_00408660` (Storm's error callback) calls the same functions
(game-calls.tsv); it was not read here.

Read from the Ghidra decompile (`python3 tools/ghidra/fn.py <addr>`) and,
where the decompile lost the registers, the disassembly. No oracle ran:
all of it is **cited**. "No caller" comes from a byte scan of the image
for each address as a dword and as a call, jump or `jcc` target. d2d
has no counterpart: its crash reports are Sentry's, off unless the
player turns them on in the launcher (`-DD2D_SENTRY=ON` builds only).
So the library's functions, and `FUN_00407a80` (the header), are listed in
replaced.tsv: out of the gap map's totals while no d2d code ports them.
The switch parser beside it (`FUN_00405610`, `FUN_00405710`) stays counted.

## The report object

`FUN_004082e0` keeps the report on its stack (0x4864 bytes reserved). As
the functions below use it:

| Offset | Meaning |
|---|---|
| +0x0 | vftable (`crashy::Report::vftable`, stored by the destructor) |
| +0x4 | the open `FILE *` of the report text |
| +0x8 | the report file's path (0x400 bytes) |
| +0x408 | the report's folder (0x400 bytes) |
| +0x808 | the attachment count (at most 16) |
| +0x80c | 16 attachment paths, 0x400 bytes each |

## Where the report goes

- **`FUN_00401100`** (`thiscall`, the report; stack: a file name, `ret 4`)
  opens it. `FUN_004082e0` passes `"Crash.txt"`.
  - The root folder is `DAT_00992708` (0x400 bytes). When it is empty,
    `FUN_004044f0` writes the temp path there (`GetTempPathW`, as UTF-8)
    and **`FUN_004040b0`** (EDX = the root) adds a `\` when the path does
    not end in `/` or `\`, then copies `"BlizzardError"` (`0x6ff940`) with
    **`FUN_00404110`** (ECX = 0x400, EDX = the root, EDI = the text: a
    bounded copy that returns the source length). The copy goes to the
    root's **start**, not its end, so the temp path is lost and the root
    is the relative path `BlizzardError` (bugs.md #147).
  - The folder is `"%s/%04d-%02d-%02d %02d.%02d.%02d"` of the root and the
    local time (`_time64`, then `FUN_006856e9`), formatted by
    **`FUN_004041f0`** (EDI = buffer, ESI = size, `__vsnprintf` with the
    last byte cleared). **`FUN_004045f0`** makes the folder: the path to
    UTF-16 (`MultiByteToWideChar`, code page 65001), then `FUN_00404560`.
  - The file is `"%s/%s"` of the folder and the name, opened by
    **`FUN_004043c0`** (both strings to UTF-16, `_wfopen` with `"w"`).
    It returns whether the `FILE *` at +0x4 is set.
- The root's only other writer is the code at `0x401020` (no entry in
  game-functions.tsv: a bounded copy of EDI into `DAT_00992708` that
  returns length < 0x400). No call, jump or pointer reaches it, so the
  root is always empty when the first report opens.

## What `Crash.txt` holds

In `FUN_004082e0`'s order (each line through **`FUN_00401380`**, a
`fprintf` to +0x4, or the line callback at `0x407980`, which calls it at
`0x407987`):

1. **`FUN_00407a80`** (ECX = the report; it returns at once unless
   **`FUN_00401210`**, "is the file open", says so): the header.
   `<Application>`, then `<Inspector.ProjectId>`, `.Module`, `.Milestone`,
   `.BuildNumber`, `.Platform`, `.PrimaryAssignment` and `.Assignments`
   from the error-report record at `0x74d868` (runtime-support.md, "The
   error box and the start-up of the error system"); `IssueType`
   `Exception`, `Priority` `1 - Critical`; `<Process.UserIsAdmin>` from
   `CheckTokenMembership` on the Administrators group (S-1-5-32-544);
   `<Process.Elevated> UNKNOWN`; the path and name of the process, its
   parent and its grandparent (`FUN_00407a20`, `FUN_00407990`; `Unknown`
   when not found); `<Locale.Game>` and `<Locale.System>` from the
   language table `0x706618`; `<Game.Type> Client`; `<Game.Build>
   79b7ae8fe1e97d05d57ebdc4b65bf012d38c797e`.
   It then lists the open log files (**`FUN_0040eb90`**, log-manager.md)
   and attaches each named one with a copy (`FUN_00401220(path, 1)`).
2. `<Inspector.Summary:>` with the message (and `" (%s)"` with a second
   text when it has one), then `<Inspector.Assertion:>` with the faulting
   thread's stack (below), `Registers:` (**`FUN_004032f0`**: EAX .. EDI,
   EBP, ESP, EIP and the flags as `"%6s:0x%08x"`, more registers the
   same way, FPU `CTRL` / `STAT` and its registers in three dwords each,
   `XMM` registers in four), `Threads:` (**`FUN_00403a20`**, every other
   thread of the process: `CreateToolhelp32Snapshot(4)` and
   `Thread32First` / `Next`, skipping the one passed in) and
   `<Inspector.DebugModules:>` (**`FUN_00402ee0`**, below).
3. `<Inspector.HashBlock:>` with `DBG-OPTIONS<FunctionsOnly>`, the stack
   again with no file and line (flag 0), and `DBG-OPTIONS<>`.
4. `Minidump.dmp` in the report folder: `FUN_00402820` writes it, and
   when it succeeds `FUN_00401220(path, 0)` attaches it with no copy.
   `<:Inspector.HashBlock>`, then **`FUN_004011f0`** closes the file.
5. A 0x54-byte request: the product text from the record's +0x4, the
   attachment pointers (up to 16) at +0x10 and their count at +0x50, the
   rest 0. **`FUN_00401790`** runs the reporter with it, then the
   destructor **`FUN_004010d0`** closes the file if it is still open.

**`FUN_00401220`** (`thiscall`, the report; stack: a path, a copy flag):
with 16 attachments already it does nothing. With the flag it builds
`<folder>/<file name>`, the name from **`FUN_00404010`** (EAX = path,
EBX = the room: the part after the last `/`, `\` or `:`, copied with a
bound; returns whether it fitted), copies the file there
(`FUN_00404450`, `CopyFileW`) and records the new path. Without the flag
it records the path as given (it must be shorter than 0x400).

**`FUN_00401790`** (EDX = the request): the command line is the folder
at `0x98a280` (writer not traced) + `\` when needed + `BlizzardError.exe`
(**`FUN_00404150`**, a bounded `strcat` with EAX = the room). Only when
that file exists (`FUN_00404330`, `FindFirstFileW`) it adds `-auto`,
`-nocancel` and `-simple` for flag bits 0, 1 and 2 at +0xc, `-from` and
`-locale` with the texts at +0x8 and +0x4, `-product "..."` with +0x0,
one `-attachment "..."` per attachment, and starts it (`FUN_00404210`,
`CreateProcessW`). The crash handler sets only the product and the
attachments.

## Stacks, symbols and modules

The DbgHelp entry points are loaded once by `FUN_00401b00`
(`DbgHelp.dll`) into `0x98a684 .. 0x98a6ec`, under the critical section
`0x98a6f0`; `FUN_00401cb0` runs SymInitialize once (`DAT_0098a6b0`) with
the search path `0x98a708` or the exe's folder. Each wrapper below takes
the section, loads the DLL and initialises when needed, calls one entry
with the process `DAT_0074c6f0` and leaves.

- **`FUN_00401f10`** (`thiscall`; a name buffer of 0x200): an address's
  symbol name. `SymGetSymFromAddr64`, then `SymGetModuleInfo64`; it keeps
  the name only when the module's symbols are not none (0), exports (4)
  or deferred (5).
- **`FUN_004020d0`** (stack: the address; ESI = out line, EDI = out file
  of 0x100): `SymGetLineFromAddr64`.
- **`FUN_00403100`** (`fastcall`: ECX = thread id, EDX = frames; stack:
  count, line callback, its argument, a with-lines flag, a header flag):
  with the header flag, `"Thread 0x%08x"`, `" \"Main Thread\""` when it is
  `DAT_00992b1c`, and `" [Stack Base: 0x%p Used Space: %llu/%llu
  bytes]"` when `FUN_00401540` reads the stack. Then a line per frame
  (0x24 bytes each): **`FUN_00405250`** fills its module (`FUN_00401df0`),
  symbol and file (each cut to its file name) and **`FUN_00402d60`**
  writes it, `"%p %s"` padded to 21 columns, `" %s+%llu"`, the frame's
  four arguments and `" (%s,%u)"`; or `DBG-ADDR<%p>("%s")` with no
  symbol.
- **`FUN_00403070`** (`thiscall`, a thread; stack: the callback, its
  argument, two flags and a last dword for `FUN_00405060`): walks up to
  0x80 frames (`FUN_00405060`) and passes them to `FUN_00403100`.
- **`FUN_00402ee0`** (ECX = the line callback): fills a list of up to 256
  modules of 0x228 bytes (**`FUN_00402fe0`** clears it) from
  **`FUN_00404c60`** (`psapi.dll`: `EnumProcessModules`,
  `GetModuleInformation`, `GetModuleBaseNameW`), else **`FUN_00404dc0`**
  (`Module32FirstW` / `NextW`), else **`FUN_00404e60`** (the PEB's loader
  list, `InMemoryOrderModuleList`), sorts it by base (`qsort` with
  **`FUN_00402c10`**, an unsigned compare) and writes one line each with
  **`FUN_00402c60`**: `DBG-MODULE<%p %08x "%s" "%s" %u %s %u %u%s>`
  (base, size, name, the text at +0x108, +0x208, the GUID at +0x20c,
  +0x21c, the time stamp, and `" %8x"` of +0x224 when it is set; who fills
  +0x108 .. +0x21c was not traced).
- **`FUN_00404ab0`** (stack: the list, a UTF-16 name, its length) adds
  one module: the name to UTF-8, cut to its file name, and
  **`FUN_004049a0`** (EDI = the image) reads its headers: `MZ` and `PE\0\0`
  behind `IsBadReadPtr`, the optional header's kind
  (**`FUN_00404730`**: 0x10b gives 1, 0x20b gives 2, else 0), the image
  size and time stamp. A dword at +0x38 of the DOS header equal to
  0x2d98b74f marks a dword at +0x34, kept times 0xfdca75bb at +0x224.
  **`FUN_004047d0`** finds the debug directory (data directory 6 present
  and at least 0x1c bytes).

## No caller

No call, jump or pointer reaches these (stubs.md):

- **`FUN_00401640`**: `"Main Thread"` into EAX's 0x80 bytes when the id
  is `DAT_00992b1c`, else an empty string (`FUN_00403100` has it inline).
- **`FUN_004016c0`**: `WSAStartup(2.2)`, `gethostbyname(
  "internalcheck.corp.blizzard.net")`, `WSACleanup`; the result is
  dropped.
- **`FUN_00401a30`** (`strrchr`), **`FUN_00401a40`** (enters the DbgHelp
  section); its leave, **`FUN_00401a60`**, is reached only from the
  wrappers' unwind funclets.
- DbgHelp wrappers: **`FUN_004021d0`** (`EnumerateLoadedModules64`),
  **`FUN_00402280`** (stores a search path at `0x98a708`, then
  `SymSetSearchPath`), **`FUN_00402380`** (`SymFindFileInPath`, with a
  default callback), **`FUN_00402460`** (`SymLoadModule64`),
  **`FUN_00402530`** (`SymUnloadModule64`), **`FUN_004025f0`**
  (`StackWalk64` for x86, 0x14c) and **`FUN_00402ae0`** (`SymCleanup`).
- **`FUN_00403fa0`**: as `FUN_00404010`, but an empty result when the
  path has no separator.
- **`FUN_00404850`** (size > 0x1b), **`FUN_00404f40`** and
  **`FUN_00404f60`** (the debug data directory of a PE32+ and a PE32
  optional header).
- **`FUN_004055d0`**: whether a character is one of `" \t\n:"`.
  `FUN_00405610` (below) has the same test inline.
- **`FUN_004072a0`** (attachment n's path, +0x80c + n × 0x400) sits
  beside the run's other helpers but belongs to this class.

## Beside it

- **`FUN_00405610`** (EDI = a string): trims the characters of
  `" \t\n:"` from the front, then cuts at the next one. Its caller is the
  switch parser `FUN_00405710` (switches.md).

## Re-check

```sh
python3 tools/ghidra/fn.py 00401100 00401220 00401790 00407a80 00402ee0 00403100 004049a0
uv run --project tools/emu python tools/emu/disasm.py 4040b0     # the copy to the root's start (EDX)
uv run --project tools/emu python tools/emu/disasm.py 404110     # dst EDX, src EDI, room ECX
uv run --project tools/emu python tools/emu/disasm.py 401020 20  # the root's setter
```

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_00401090` | crashy::Report's deleting destructor (vftable, fclose, delete); reached by its vtable 0x6ff984 | its crash reports are Sentry's (off unless turned on) |
| `FUN_004010d0` | the report file's close: the vtable word 0x6ff984 goes into the object whatever the handle is, then `fclose` (import 0x681fdc) takes the handle at +4 when it is non-zero — a zero test, so a high-bit handle still closes — and clears it; the callee's status passes back in `EAX`. Callers `FUN_004082e0`, `FUN_00408660`, `FUN_006c9bf0`, `FUN_006c9c30`. Run: `cd tools/emu && .venv/bin/python crashy_report_close.py --exe /path/to/game.exe --mutation-check` | its crash reports are Sentry's (off unless turned on) |
| `FUN_00525100`, `FUN_005251c0` | the system language's name for the crash report; only caller FUN_00407a80 | its crash reports are Sentry's (off unless turned on) |
