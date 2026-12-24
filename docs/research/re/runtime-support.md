# Runtime support routines (0x4059d0 .. 0x40ad90) — game.exe 1.14d

Small helpers many modules call: the internal-error path, the error
box, the logging start-up and the pool-block list. Read from the Ghidra
decompile (`python3 tools/ghidra/fn.py <addr>`); the asm was not read, so
every register argument is the decompiler's (`unaff_` / `in_` names), and
no oracle ran: all of it is **cited**, none proven. d2d ports none of it
(it has no Windows error box, no pool list, no Save-folder lookup).

## The internal-error path (`FUN_00408090`)

- **`FUN_00408090`** is 4 bytes and the decompile returns `unaff_retaddr`:
  it hands back its caller's return address. The sites that pass a constant
  (`FUN_00408090(0x44)`, `(199)`, `(0x261)`) pass it as an argument the
  decompiled body does not use, so the number is a source line for the reader of
  the asm, not a value. Each site in the list below then runs the same pair:
  `FUN_00408a60(&DAT_006cc837, <that address>)` and `FUN_00681e09(-1)`
  (exit; the decompile marks it as not returning). The other docs write it
  as "assert line N" (collision.md "Building a path", items.md, chat.md);
  this is why: the number is the line only in that sense, and the value
  reported at run time is a code address.
- Callers in this work list: `FUN_004059d0` (lines 0x133 / 0x134),
  `FUN_00406d30` (0x44), `FUN_00409370` (0x261), `FUN_00409490` (0x2b4 /
  0x2bf), `FUN_00648120` (199), `FUN_00649970` (no argument).
- `FUN_00408b20` and `FUN_00408ce0` use it as the argument of a different
  report, `"Unrecoverable internal error %08x"` through `FUN_00408900`
  (lines 0x8de, 0x576, 0x577), see below.
- d2d: not ported (a d2d assert is C++'s own). Open question, not traced:
  the text of `DAT_006cc837` (the strings TSV is not in this checkout), so
  it is not claimed here to be a file name.

## The mode run (`FUN_004059d0`)

- **`FUN_004059d0`** (no arguments; its only caller is `FUN_00405c30`, which
  stores the application mode at `0x0074c704`, switches.md "The
  application mode"). With `m = DAT_0074c704`: a mode outside 1 .. 5
  (`modstate0` 0, or past `expand`) returns 0. Else it reads the pair
  `{make, done}` at `0x706554 + 8 * m` / `0x706558 + 8 * m`:
  - `make` null: the internal error with line 0x133; `done` null: line
    0x134 (`FUN_00408090`, above).
  - Else `0x0074c700 = make()`; `result = (*(*0x0074c700)[0])()` (the first
    virtual method of the object `make` returned, called with no
    arguments in the decompile); `done()`; return `result`.
- So each of the five modes `client`, `server`, `multiplayer`, `launcher`
  and `expand` has its own object and cleanup in that table; which
  functions the five pairs hold was not read (the table's bytes were not
  read here), and so what each mode runs is untraced.
- d2d: not ported; it has no application mode (switches.md).

## WinMain (`FUN_004066e0`)

- **`FUN_004066e0`** (`hInstance`, `hPrevInstance`, `lpCmdLine`,
  `nCmdShow` on the stack, by the CRT's call at `0x6827a5`, tools/emu/emu.py
  "___tmainCRTStartup"): keeps `hInstance` at `0x0074c718` and `nCmdShow` at
  `0x0074c71c`, then asks `FUN_00406650` whether the process was started
  as the `DIABLO2SRV` service (it opens the service and, when it exists,
  runs `StartServiceCtrlDispatcherA` with `FUN_004065e0`). Not one: the
  process's ACL gets an access-denied entry (`FUN_004061c0`; the decompile
  shows the string `"d2server"` and `lpCmdLine` passed to it, dropped from
  its own signature, so what it does with them was not read) and the game
  runs (`FUN_004064c0`, the start-up switches.md describes). Returns 0
  either way.
- d2d: no counterpart. Its `main` parses the switches itself
  (switches.md) and never runs as a Windows service.

## The per-user folder path (`FUN_00406d30`, with `FUN_004067d0` / `FUN_00406b20`)

- **`FUN_00406d30`** (buffer in ESI, size in EDI; both registers as the
  decompile names them; only caller `FUN_00407050`; `FUN_004067d0` and
  `FUN_00406b20` are fastcall in the same decompile): a size of 0 returns;
  a null buffer raises the internal error, line 0x44 (`FUN_00408090`).
  - `FUN_004067d0(buf, size)` asks `SHGetKnownFolderPath` (looked up in
    `Shell32.dll` with `GetProcAddress`; a null result skips it) for the
    folder id at `0x006cca6c` with flags `0x8000`, and converts the wide
    result to the buffer (`WideCharToMultiByte`, code page 0, flags
    0x400, the used-default flag checked). It returns 1 when that worked
    without a substituted character, 0 otherwise (also for the call
    missing or failing).
  - Worked: `FUN_00406b20` (make sure the buffer ends in `\`; 0 when
    there is no room: the length + 1 equals the size) and then
    `FUN_00413800(buf, "Diablo II", size)` (the string joiner the other
    docs call "builds the path", switches.md; chat-ignorelist.md).
  - Did not: `SHGetFolderPathA(0, 5, 0, 0, ...)` (CSIDL 5, My Documents);
    a non-zero result returns with the buffer as it was; else
    `FUN_00406b20` and `FUN_00413800(buf, "Diablo II\\Save", size)`.
    The decompile passes the local 260-byte array as the folder call's
    output and never reads it afterwards; `FUN_00406b20` and
    `FUN_00413800` then work on the buffer. Where the folder path really
    goes (the buffer or that array) and so what this path returns is not
    traced: the asm was not read.
- So the result is a per-user folder plus `Diablo II`, or (fallback, if
  the CSIDL 5 folder goes to the buffer, not traced) `<CSIDL 5>\Diablo II\Save`. Which folder the id at `0x006cca6c` names
  was not read (16 bytes of data); `0x8000` is the create flag of
  `SHGetKnownFolderPath` by its documented value, not read in game.exe.
- Open (switches.md lists it): whether `FUN_00407050` uses this for
  `D2.ini`'s directory. Not traced here.
- d2d: not ported (its settings and saves folder is its own, apps/d2d/README.md).

## The crash handler's flag (`FUN_00407ff0`)

- **`FUN_00407ff0`** (no arguments, 6 bytes) returns `DAT_0074f0c8`. Fog's
  crash handler `FUN_004082e0` sets it to 1 while it writes `Crash.txt` and
  the minidump (the first entry only: `InterlockedIncrement` of
  `0x007076b8` from -1), and back to 0 after; `FUN_00408660` and
  `FUN_00408900` set and clear it too (not read further).
- Its callers: the hand cursor's mouse move `FUN_00468840` (with a 3D
  driver, `FUN_004f6270`, and the flag 0, it keeps the cursor inside the
  window with `SetCursorPos`: client-frontier.md "The hand cursor and the
  OS cursor") and `FUN_004f9f20` (`.\Src\D2WinMain.cpp`, not read).
- d2d: no counterpart. Its crash reports are Sentry's (off unless turned
  on), and it has no 3D driver path to clamp the cursor for.

## The error box and the start-up of the error system (`FUN_00408b20`, `FUN_00408ce0`)

- **`FUN_00408b20`** (fastcall; the decompile names `param_1` the error
  class, `param_2` a with-location flag, `param_3` the file / line
  argument of `FUN_00408000`, `param_4` a printf format, `param_5` its
  `va_list`; the call table lists no caller; how it is reached was not
  traced): a report.
  - With `param_2`: it writes `"--------  FILE: %s    LINE: %d  --------\n\n"`
    to the log (`FUN_00413a40` formats, `FUN_004106b0(&DAT_006cc837,
    &DAT_006ffc58, text)` writes).
  - A null format is itself fatal: `FUN_00408900(6, &DAT_006cc837, 0x8de,
    "Unrecoverable internal error %08x", FUN_00408090())`, then
    `thunk_FUN_0040f8a0` and `FUN_00681e09(-1)`.
  - The message is `__vsnprintf` into 0x1000 bytes. With `param_2` the
    box text is `"%s\nLocation : %s, line #%d\nExpression : %s"` with the
    class name from the pointer table at `0x706654` (its first entry is
    `"No Error"`; `param_1` indexes it, unchecked), else the message alone.
  - The title is `"%s Error"` with `"Diablo II"`; the text goes to the
    log (`FUN_00410740`) and `MessageBoxA(0, text, title, 0x30)` (0x30 =
    `MB_ICONEXCLAMATION`, by its documented value). It returns to the
    caller (the fatal exit is the caller's).
- **`FUN_00408ce0`** (fastcall; `param_2` a string, `param_3` a flag; caller
  `FUN_004064c0`): runs its body once (`DAT_0074f0d0` marks it done);
  later calls only run `FUN_004076b0()` when `param_3` is non-zero.
  - The first call: `FUN_00403f60(0)`; `FUN_00401740()` if `FUN_00406b60()`
    is non-zero; fills the error-report record at `0x0074d868`: the
    texts `"Diablo II"` three times, the version
    `sprintf("D2 %i.%i%c", 1, 0xe, 100)` = **`D2 1.14d`** (stored at
    `0x0074d8c8`), `"Windows"`, `".ClassicErrorReporter"` twice; copies
    `param_2` (up to 0x1000) to `0x0074c848` when given.
  - Two critical sections (`0x0074c830`, `0x0074d848`) are initialised;
    the `"Diablo II"` / `"TraceUnfreedMemory"` value (default 0) is read
    with `FUN_00414f10` into `0x0074f0e0`; `FUN_00409dd0(0, "Global Pool
    System", 0x40000, 0x8000)` makes the first pool.
  - A self-check of two 32-entry dword tables: `0x006ce268[i]` must be
    `1 << i` and `0x006ce2e8[i]` its complement, else the "Unrecoverable
    internal error %08x" report with line 0x576 / 0x577 and exit.
    (`bits_set`, `FUN_00410b10`, indexes the first.)
  - Then `FUN_00407de0`, `FUN_00410540`, `FUN_004076b0()` when `param_3`,
    `_atexit(0x00407f20)`, `FUN_0040d5b0` and
    `SErrSetBlizzardErrorFunction(FUN_00408660)`: Storm's error callback
    is `FUN_00408660`.
- d2d: not ported (no error box, no pool system, no error-reporter
  record; its crash reports are the launcher's own).

## The report body (`FUN_00408900`)

- **`FUN_00408900`** (cdecl; the words at `[EBP+8]`, `[EBP+0xc]`, `[EBP+0x10]`
  and `[EBP+0x14]` an error class, a file, a line and a format, and the words
  behind them the format's arguments): the report the error system writes for
  one class. `FUN_00408b20` reaches it for its null format with
  `(6, &DAT_006cc837, 0x8de, "Unrecoverable internal error %08x", ...)`.
  - `MOV EAX,0x2008` then `CALL FUN_006831b0` (`__alloca_probe`) makes room
    for two 0x1000 buffers, `[EBP-0x1004]` the reason and `[EBP-0x2004]` the
    box, and the cookie sits at `[EBP-0x4]`.
  - A class of 0xa takes the file from `0x6cd068`
    (`".\Src\ErrorManager.cpp"`). `error_reentry_log` (`FUN_004088c0`) then runs
    with the file, the line and the format word, and an answer that is not 0
    leaves at the epilogue.
  - `DAT_0074f0c8` goes to 1 and a null format word becomes `0x6ccbd4`
    (`"<no reason given>"`). `FUN_00410740` logs the empty string `0x6cc837`
    under the format `0x6ffc58` (`"%s"`) with the text `0x6cd278`
    (`"---finished error callback---\n"`), and `log_shutdown` (`FUN_0040f960`)
    runs after it.
  - The classes 2, 5 and 6 leave that flag up; the others clear it at
    `0x408a0e`. `FUN_004013a0` (`IsDebuggerPresent() == 1`, win32.tsv) skips
    the report.
  - The reason format fills `[EBP-0x1004]`. `FUN_00408000` returns a tail of
    the file: `DAT_0074f0d4` holds
    `strlen(".\Src\ErrorManager.cpp") - strlen("Fog\Src\ErrorManager.cpp")`,
    clamped at 0, and drops that many characters from the front.
    `"[%s] (%s) failed at %s(%i)"` (`0x6cd25c`) fills `[EBP-0x2004]` from the
    class name the table at `0x706654` gives (index 0 `"No Error"`, 1
    `"Unknown Error"`, 2 `"Out of Memory Error"`, 3 `"File Read Error"`,
    5 `"Assertion Failure"`, 6 `"Halt"`), the reason, that tail and the line:
    the line is the word `PUSH ESI` at `0x4089bc` leaves beside the six
    arguments, which the `ADD ESP,0x1c` at `0x4089ea` removes with them.
  - `FUN_00408660` (Storm's error callback, `ret 0x10`) takes the box in ECX,
    the reason in EDX and four words with the line in the third (`arg(2)`).
  - Checked directly by `tools/emu/error_class_report.py --mutation-check`
    (14 mutants caught, 2026-12-15).
- d2d: not ported.

## The pool's sorted block list (`FUN_00409370`, `FUN_00409490`)

A pool (ESI in both; `FUN_00409dd0` makes one) keeps its blocks sorted by a
key: +4 a critical section, +0x7a0 the count, +0x7a4 the capacity, +0x7a8
the array of 8-byte entries `{block, key}`, +0x17a8 a running byte total.
A block is `param_1`: `*param_1` is its key (an unsigned dword), `param_1[5]`
points at a record whose +0x1c and +0x20 give its size. Offsets are as the
decompile shows them; the asm was not read.

- **`FUN_00409370`** (block): enters the section. When count >= capacity
  the capacity grows by 0x20 and the array is `_realloc`ed to
  capacity * 8; a null result prints `"(1) Pool Blocks overflowed at %d"`
  (`FUN_00409020`) and raises the internal error, line 0x261. The total
  grows by `*(rec +0x20) + 0x18 + ((*(rec +0x1c) + 0x1f) >> 5) * 4`. A
  binary search finds the first entry whose key is not below the block's
  (a lower bound), the tail moves up one entry (`_memmove`), the new entry
  `{block, *block}` is stored and the count rises. Leaves the section.
- **`FUN_00409490`** (block): the reverse. The same lower-bound search, but
  an entry is taken when its **key equals** the block's key (the block
  pointer is not compared), so with two blocks of one key it removes
  whichever the search lands on. It moves the tail down, drops the count,
  takes the same size sum off the total, and when count + 0x40 < capacity
  shrinks the capacity by 0x20 (`_realloc`; a null result prints the same
  overflow message, line 0x2b4). Leaves the section. A key not found
  leaves the section and raises line 0x2bf.
- The line numbers are the internal-error sites of `FUN_00408090` above.
  The list is only inserted into and removed from here; who reads it was
  not traced.
- d2d: not ported (it uses the C++ allocator).

## More helpers (0x405a70 .. 0x40aca0)

In address order. Read the same way (decompile; the date routines and
`FUN_0040aa80` from the disassembly too). d2d ports none of them.

- **`FUN_00405a70`** (called by the run's set-up `FUN_00405c30`) writes
  the language code for Blizzard's system survey: the 4-byte code from
  `FUN_00525260(&code, 3)`, most significant byte first, into
  `<Local AppData>\Blizzard Entertainment\System Survey\ProductData\D2DV\locale`,
  and into `...\D2XP\locale` too with the expansion (`FUN_00408f20`).
  The folder comes from **`FUN_00406c40`** (`SHGetFolderPathA` with
  CSIDL 0x1c, `"\Blizzard Entertainment"`, a trailing `\`, the folders
  made by `FUN_00406a10`). Then, after `FUN_00406b60` (not read), it
  appends `"SystemSurvey.exe"` to a 0x400-byte buffer and, when
  `FUN_00516de1`'s signature check passes, calls `FUN_00516d8b`
  (bnclient.md names the check).
- **`FUN_00406040`** (called by the start-up `FUN_004064c0`): when HKLM
  `SOFTWARE\Blizzard Entertainment\Diablo II Beta` exists, copies each of
  its values into `...\Diablo II` (`RegEnumValueA`, `RegSetValueExA`,
  until one fails) and deletes the Beta key. Then `FUN_00406ba0` fills a
  0x104-byte path, and when `DAT_0074c720` is set the current directory
  becomes it.
- **`FUN_00407370`** (ECX = year, EDX = month, stack: day; `ret 4`) is
  the Julian day number in the form of Numerical Recipes' `julday`:
  `floor(365.25 × y) + floor(30.6001 × m) + day + 1720995`, with the
  Gregorian correction `2 − a + floor(a / 4)` (a = int(0.01 × y)) from
  15 October 1582 (`(month + 12 × year) × 31 + day >= 0x8fc1d`); year 0
  gives 0. **`FUN_00407440`** (ECX = the day number; out year, month,
  day) is the inverse, NR's `caldat` (`0x8fc1c` again, 4716 and 4715 as
  `0x126b` / `0x126c`).
- **`FUN_00407f80`** and **`FUN_00407f90`** return at once; QServer's
  functions call them (qserver.md).
- **`FUN_004080b0`** (stack: flags; ESI = a format, EDI = its `va_list`):
  a trace line. Flag 4 puts `"%02d:%02d:%02d.%03d    "` of the local
  time first; without flag 2 it goes to `OutputDebugStringA`; flag 1
  adds it to the `LOG` log (`FUN_00410740`); flags 8 and 0x10 read
  `GetKeyState(VK_CAPITAL)` and drop it. Its only callers are the two
  orphans below, so it never runs.
- **`FUN_00409220`** (ECX = a word): the number of 1 bits below its
  lowest 0 bit (0 for `0xffffffff`); `FUN_00409240` calls it nine times.
- **`FUN_004098b0`** (ECX = a pool, EDX = a block; stack: the new size)
  resizes a big block (`FUN_0040a1f0` calls it). Under the pool's lock
  (+0x4) it finds the block's header (block − 4) in its bucket, address %
  0x3ff of the 0x3ff lists at +0x7ac, unlinks it, `_realloc`s it to size
  + 4, links the result into its new bucket and returns result + 4. With
  the block not found it returns 0; a failed `_realloc` prints `"Unable
  to allocate free block of %s"` and is the internal error, line 0x421.
- **`FUN_0040abe0`** returns 0; `FUN_00477980` calls it — the "Async Files"
  line's constant counter, proven by oracle in async-files-zero-get.md.

### No caller

No call, jump or pointer reaches these (stubs.md):

- **`FUN_00407310`** (`vsprintf` into a buffer, returned) and
  **`FUN_00407330`** (`_vsnprintf` with the last byte cleared).
- **`FUN_00407570`** (ECX = a name) deletes ten old logs, from 5 to 14
  days before today: `"%s%s%02d%02d%02d.txt"` of the exe's folder
  (`FUN_0040c220`, with `\`), the name and the date
  (`FUN_00407370`, `FUN_00407440`). log-manager.md "Old logs" is the
  cleanup that runs.
- **`FUN_00407fc0`** (ECX = a log; stack: a flag): with the flag
  `FUN_004106b0`, else `FUN_00410740(log, "%s", ...)`.
- **`FUN_004082a0`** (flags, format, ...) and **`FUN_004082c0`**
  (format, ...; flags 1): the two entries of `FUN_004080b0`.
- **`FUN_00408a30`**, **`FUN_00408a90`** and **`FUN_00408af0`**:
  `WSACleanup`, `FUN_00408900(5, "", line, "Unrecoverable internal error
  %08x", code)` (class 7, or a class argument, for the other two), then
  the log shutdown (`FUN_0040f960`). **`FUN_00408ac0`** does the same
  with class 10, line 0x87f and `"Deadlocked in thread %X for %d
  ticks"`.
- **`FUN_00409000`** (ECX = a word): its bit length (0 for 0).
- **`FUN_0040aa80`** (`thiscall`, an AsyncData record; stack: a buffer,
  its size; `ret 8`): checks the record (null, line 0x27e; its tag at
  +0x48 masked with `~0xf` must be `0x41737960`, line 0x27f; bit 0 of
  it set, line 0x281), frees the old buffer at +0x3c from the pool at
  +0x4 (`FUN_0040b480`, AsyncData.cpp line 0x284) and stores the new one
  at +0x3c and its size at +0x40.
- **`FUN_0040abf0`** (ECX = an int array, EDX = its count; stack: an
  index): moves the element down a max-heap (a sift-down). Its only
  calls (`0x40ac76`, `0x40ac92`) are in the heap sort at `0x40ac60`
  (ECX = the array, EDX = the count; no entry in game-functions.tsv),
  which nothing references either.
- **`FUN_0040aca0`** (ECX = ascending weights, EDX = their count): turns
  them, in place, into code lengths for a minimum-redundancy (Huffman)
  code. Its steps are those of Moffat and Katajainen's published
  in-place algorithm (1995); a reading, not checked on inputs.

## The out-of-memory report's numbers (`FUN_00411540`)

`FUN_00409020` (format, ...) logs `"ERROR: Out of memory!"`, the message,
then `GlobalMemoryStatus`'s six sizes, each as `%s` of **`FUN_00411540`**
into a 0x20-byte stack buffer (`MOV EDX,0x20; LEA ECX,[EBP-0x24]` at
`0x409098`, the size pushed as a 64-bit value with a high word of 0). Read
from the disassembly:

- `fastcall`: ECX the output, EDX its size (above 0x20 it is cut to 0x20),
  stack the value as a 64-bit low/high pair; `RET 8`. EAX is the output.
- The digits go into a 32-byte local, least significant first
  (`CALL 0x6853b0` with 10, the remainder in CL, `ADD CL,0x30`), with a `,`
  after every third digit while the value left is not 0. The local is then
  copied to the output backwards and ended with a NUL: `1234567` becomes
  `"1,234,567"`.
- Before each digit, when the local already holds size − 1 characters, the
  output becomes size − 1 `*` (`_memset` with 0x2a) and a NUL instead.
- A value of 0 writes no digit: the output is the empty string, not `"0"`.

d2d has no out-of-memory report (it uses the C++ allocator), so nothing
ports it.

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_005173d3` | swaps the exit hook 0x881834 | its own error reporting, allocator and logging (no Windows error box, no pool list) |
| `FUN_005174c0`, `FUN_005174e2`, `FUN_0051752f`, `FUN_0051755c`, `FUN_005175f1`, `FUN_0051763c`, `FUN_00517669`, `FUN_005176b4`, `FUN_005176f8`, `FUN_005177b2`, `FUN_00517804`, `FUN_0051793e` | the TMESSAGESOURCE list behind the fault text, and the fault box's wrapper | its own error reporting, allocator and logging (no Windows error box, no pool list) |
| `FUN_00624780`, `FUN_006248e0` | a log line with time and ids, under a lock | its own error reporting, allocator and logging (no Windows error box, no pool list) |
