# Fog's log files (`Src/LogManager.cpp`) and the CPU lines — game.exe 1.14d

Fog writes its logs to `<My Documents>\Diablo II\GameLogs\`
(`FUN_0040f000`, src-frontier.md). A log thread drains a queue of
messages into up to 20 named files, one per name and day. This page
covers the file side, the message list and the CPU lines the start-up
logs; the queue and the thread (`FUN_00410340`, `FUN_004101c0`,
`FUN_0040f8a0`) are in unnamed-frontier.md and were not re-read.

Read from the Ghidra decompile (`python3 tools/ghidra/fn.py <addr>`) and
the disassembly where noted. No oracle ran: all of it is **cited**. d2d
has no counterpart: it logs through `d2d::log` to its own `d2d.log`.

## The log files

- **The slots.** 20 of them: the name (16 bytes from `0x75d148`), the
  open `FILE *` (`0x75e790`), the tick it opened (`0x75e7e0`), the tick
  of its last write (`0x75d2f0`), its path (0x104 bytes from `0x75d340`)
  and a "realm start-up header" flag (`0x75d298`).
- **`FUN_0040f5a0`** (ECX = a text) sets the log folder `0x708018` to
  `"%s%s"` of the GameLogs path and that text. The start-up
  `FUN_004064c0` reaches it through **`FUN_00407960`**, a `JMP` to it.
- **`FUN_0040ebd0`** (ECX = a name, EDX = out `SYSTEMTIME`; stack: the
  `fopen` mode, an out "new file" flag, an out path buffer and its size):
  the path is `"%s%s%02d%02d%02d.txt"` of the folder, the name, and the
  local year % 100, month and day. With mode `"a"` the flag says whether
  the file was missing before (`fopen` `"r"` first). It returns the
  `fopen` result.
- **`FUN_0040ede0`** (ECX = a name, EDX = out slot) returns the name's
  open file. A name of 16 characters or more is the internal error, line
  0x34c. The scan starts at slot 1 for a named log (slot 0 only for the
  empty name) and takes the slot of the same name, else the first unused
  slot, else a named slot whose file is closed, else the open slot idle
  longest, which it closes. It opens with mode `"a"` (`FUN_0040ebd0`),
  stamps both ticks, and starts the new file with a header: with the
  slot's realm flag **`FUN_0040ed40`** (`"%s Realm startup at
  %04d-%02d-%02d %02d:%02d:%02d.%03u"`, the computer name and the time at
  `0x75d288`; the flag is then cleared), else for a new file
  **`FUN_0040ecc0`** (`"%s %04d-%02d-%02d"`, the computer name and the
  date), each between two dashed lines.
- **`FUN_0040f720`** (ECX = a message of type 1, else the internal error
  line 0x2a1) writes a text message: `"%02d:%02d:%02d.%03d  "` from the
  message's time when its +0x10 flag is set, then the text that follows
  the log name at +0x24, and stamps the slot's last write.
- **`FUN_0040f070`** (ECX = a message of type 2, else line 0x389) writes
  a hex dump, 16 bytes a line: the time (first line only, spaces after),
  a label, the offset (`%04X:` or `%08X:` with a base), the bytes in
  groups of four, and optionally the bytes as text (`.` for `(b & 0x7f)
  < 0x20`). An unreadable range (`IsBadReadPtr`) prints `<unreadable>`.
- **`FUN_0040f350`** closes each file open longer than 15 s or idle more
  than 5 s.
- **`FUN_0040f470`** (ECX = a name) closes that name's open file.
- **`FUN_0040eb90`** (ECX = an array, EDX = its size) fills it with the
  slots' path buffers, at most 20. The crash report attaches them
  (crash-report.md).

### Old logs

- **`FUN_0040f970`** runs at most once a day (`DAT_0075e874`, 86 400 000
  ms of `GetTickCount`). It flushes the queue (`FUN_0040f8a0`, outside
  the section `0x75e850`), then hands each `<GameLogs>d2*.txt` to
  **`FUN_0040f3d0`**, with the current time as a `FILETIME`.
- **`FUN_0040f3d0`** (ECX = that time, EDX = the path) reads the date
  from the name's last 10 characters (`"%2d%2d%2d"`: year, month, day; a
  year under 91 is 20xx, else 19xx) and deletes the file when its
  `FILETIME`'s high dword is more than 0x4b6 below the current one's
  (0x4b6 × 2³² × 100 ns, about 6.0 days).

## The message list

The messages are `Message@LogManager` records (`0x708124`) on Storm's
intrusive list (storm-file.md, "Intrusive lists"). A link is two dwords,
the previous link and the next item, and a negative `next` is `~` the
list head.

- **`FUN_0040ff40`** (stack: a list or 0, a text size, flags) allocates a
  message of size + 0x24 (`FUN_00413020` with the tag string, line -2,
  flags | 8), clears its link and, with a list, links it (`FUN_0040fbb0`).
- **`FUN_0040fbb0`** (`thiscall`, the list; stack: a link, a mode, a
  neighbour) unlinks the link if it is linked, then links it after the
  neighbour (mode 1) or before it; a 0 neighbour means the head.
- **`FUN_0040f820`** (ECX = a link) and **`FUN_0040fc60`** (`thiscall`, a
  list; stack: a link, 0 for the head) unlink one; **`FUN_0040fd00`**
  (ECX = a list) unlinks every item; **`FUN_0040fd90`** (the list's
  destructor) unlinks them all and the head.
- **`FUN_0040ffd0`** stops the log thread: sets `DAT_0075e830`, waits up
  to 30 s for the thread `DAT_0075d2e8`, closes it, and under the section
  `0x75e838` empties the queue (`FUN_0040fed0`) and clears its state.
  Its caller is the unnamed `_atexit` cleanup at `0x407f20` (runtime-support.md).

## The CPU lines

The logging start-up `FUN_004076b0` (runtime-support.md) calls
**`FUN_0040ea00`**, which logs the processor with `FUN_00410610`:

- With `DAT_0074d8c0` 3 or 4 only `"Intel 386"` or `"Intel 486"`.
- Else `"Vendor:  %s"`, the name from the table `0x708004` indexed by
  **`FUN_0040e250`**: CPUID 0's vendor text `GenuineIntel` gives 1,
  `AuthenticAMD` 2, `CyrixInstead` 3, anything else 0 (`Unknown`; read
  from the disassembly).
- `"Version: %s (Type %X, Family %X, Model %X, Stepping %X, Brand %X)"`:
  the fields of CPUID 1's EAX (**`FUN_0040e960`**), the brand byte from
  **`FUN_0040e980`** (CPUID 1's EBX, only for Intel family 7 and up or
  family 6 model 8 and up, else 0), and the name from **`FUN_0040e300`**:
  `{Unknown}` unless the vendor, family, model, brand and type (EBX)
  match one of its cases, from `Pentium` and `Celeron` through `Pentium 4`
  and `Xeon`, `K5` .. `Athlon MP, XP, or Mobile`, and `MediaGX`, `6x86`,
  `GXm` (stored as one dword) and `6x86MX`.
- `"Speed: Approx. %d MHz"` from **`FUN_0040e870`**: it reads the
  performance counter and **`FUN_0040e850`** (`RDTSC`), spins at least
  10 ms of `GetTickCount` with `Sleep(0)`, reads both again, and returns
  the time-stamp ticks × the counter's frequency ÷ the counter's ticks ÷
  1 000 000.

## Beside it

- **`FUN_0040eb50`** (ECX = a section) is `InitializeCriticalSection`.
  The static initialiser at `0x6caf90` runs it over an array of 32
  sections of 0x18 bytes at `0x88c7a8` (an array constructor, with
  `0x40eb60` as the destructor).
- **`FUN_0040eb30`** returns at once; four unwind funclets call it.

- **`FUN_004107a0`** (`log_shutdown_import_call`): twelve bytes, `PUSH 0x75e880`, `CALL dword ptr [0x006cc1fc]` and a bare `RET`, then four `cc`. The push is the body's only stack change and the call site at `0x407f43` is followed by no `ADD ESP`, so the imported call takes the word. The slot is a shared import (`XrefsTo 0x6cc1fc` on 2026-12-09 lists about fifty reads, from `FUN_00409c80`, `d2d_shutdown_881764`, `__mtdeletelocks` and `FUN_0040d8e0` among others), so the oracle claims the word and the slot and names no API behind them. The word is the address `FUN_004109d0` pushes through the slot `0x006cc210` as well. The call site `0x407f43` lies in the unnamed `_atexit` cleanup at `0x407f20` (77 bytes, `0x407f20`..`0x407f6c`; `game-functions.tsv` has no row there), whose run calls the queue flush `FUN_0040f8a0` just before and the log-thread stop `FUN_0040ffd0` just after. Run `cd tools/emu && .venv/bin/python log_shutdown_import_call.py --exe /path/to/game.exe --mutation-check`.

## No caller

No call, jump or pointer reaches these (stubs.md):

- **`FUN_0040f600`** (ECX = a name): closes that log, then returns the
  size of today's file of that name (`fopen` `"r"`, `fseek` to the end,
  `ftell`).
- **`FUN_0040f670`** (ECX = a name, EDX = start; stack: end): closes that
  log and reads today's file from start to end into a new block
  (LogManager.cpp line 0x10a) that it returns.
- **`FUN_0040e9e0`** (ECX = a leaf): one `CPUID` leaf, one register of it.
- **`FUN_0040eb20`** returns its second argument.
- List members: **`FUN_0040f4f0`** (what follows a link: `~next` at the
  end, else `next` + an offset),
  **`FUN_0040f880`** (a link, or the head for 0), **`FUN_0040fb50`** (a
  list's constructor: `next` = `~head`), **`FUN_0040fcb0`** and
  **`FUN_0040fe10`** (clear a link), and **`FUN_0040fd40`** (the list's
  destructor `FUN_0040faa0` under an unwind frame).

## Re-check

```sh
python3 tools/ghidra/fn.py 0040ede0 0040ebd0 0040f720 0040f070 0040f970 0040f3d0 0040ff40 0040fbb0 0040ea00 0040e300
uv run --project tools/emu python tools/emu/disasm.py 40e250   # 1 Intel, 2 AMD, 3 Cyrix, else 0
```

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_006ca700`, `FUN_006ca740` | static initialisers (table 0x6cc618/0x6cc620) of the log manager's lock 0x75e838 and message list 0x75e868 | logs through d2d::log to its own d2d.log |
