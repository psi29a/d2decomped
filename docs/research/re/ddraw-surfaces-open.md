# DirectDraw window open — game.exe 1.14d

`FUN_00511210` (0x511210..0x5114c7, 696 bytes) is the window-open path of the
DirectDraw driver block documented in video-drivers.md (mode 3, code
0x510020..0x5135f0, sources `Src/ddCore.cpp`, `ddDebugFont.cpp`,
`ddSmack.cpp`). It takes one flag in EAX (the requested mode kind: zero for
the 640x480 window, nonzero for the wide mode), stashes the surface pointers in
three globals, and answers 1 on success or 0 after logging a driver error.
Two entry points reach it: the tail call at 0x511653 inside `FUN_005115e0`
(driver slot `+0x0c`) and the thunk at 0x511b60 (driver slot `+0x24`), the
second one arriving through `00511b74` (`XrefsTo`, 2026-12-13).

The flag drives three globals before any driver call: `DAT_0x7c9138`/
`DAT_0x7c913c` (the buffer width and height used by the 2D draw path) take
`0x280`/`0x1e0` when the flag is zero and `0x320`/`0x258` otherwise, and
`FUN_00511df0` (`ddraw_mode_width_set`) then stores 0 at `DAT_0x88129c` and
`0x320` or `0x280` at `DAT_0x8812a0`. The width and height globals that
`DAT_0x881258` and `DAT_0x881254` receive come from two four-row tables
indexed by the flag: widths `(0x280, 0x320, 0x320, 0)` at `0x72f7a8` and
heights `(0x1e0, 0x258, 0x258, 0)` at `0x72f7b8`.

From there the function walks a fixed sequence of vtable slots on the driver
object at `DAT_0x881270`, and each step has its own error string handed to the
driver logger `FUN_005103b0` (`ddraw_error_log`):

| step | slot | words | error string |
|---|---|---|---|
| cooperative level | `+0x50` | 3 | `SetCooperativeLevel failed!` |
| display mode | `+0x54` | 4 | `SetDisplayMode failed!` |
| primary surface, three descriptor rounds | `+0x18` | 4 | `CreateSurface (primary single buffered) failed!` |
| backbuffer attachment | `+0x30` | 3 | `GetAttachedSurface (backbuffer) failed!` |
| primary surface description | `+0x58` | 2 | `GetSurfaceDesc (primary) failed!` |
| render target surface | `+0x18` | 4 | `CreateSurface (render) failed!` |
| palette attach | `+0x7c` | 2 | `SetPalette failed!` |

Each descriptor round memsets a 0x6c-byte stack block to zero and fills it
before the `+0x18` call: the size dword `0x6c` at `+0`, the pixel format 0x21
at `+4`, the descriptor index at `+0x14` and a trailing dword at `+0x68`. The
rounds differ in the index they carry (`DAT_0x881294` is set to 2, then 1,
then 0) and in the trailing dword: 0x4218 for rounds 1 and 2, 0x4200 for round
3, which is also the only round that leaves the pixel format at 1. `DAT_0x881294`
therefore holds the index of the round that succeeded — 2 for the first round, 1
for the second and 0 for the third — and the backbuffer attachment step follows
whenever the primary surface exists (it runs only when it does not). The render-target round overwrites
the same block without a memset, carrying the pixel format 7 and the trailing
dword 0x840.

The cooperative-level step is the one step whose failure does not reach the
fatal path: a nonzero answer other than `0x88760245` sends that answer as the
result and returns 0 with only the log call. (`0x88760245` is the value the
model treats as a busy answer; the code compares against it and proceeds.)
The remaining steps funnel their failure through 0x511494, which logs the
driver result, logs `Opening DirectDraw window failed!` (`0x6ddfbc`), calls
the fatal handler `FUN_00410610` and returns 0. On success the function sets
`DAT_0x881264` to 1 (the surface gate `FUN_00511a80` (`direct3d_release`)
tests), clears `DAT_0x881268` and returns 1.

Two entry guards run before the flag is read. When `DAT_0x881264` is already
nonzero the internal error path runs (`PUSH 0x142`, `FUN_00408090`,
`FUN_00408a60` with `0x6cc837`, then `FUN_00681e09(-1)`); the variant carrying
the line `0x1da` is entered when `DAT_0x881270` is null at 0x5112c3. The
oracle traps both calls and asserts the re-entry guard fires on the busy gate
and that the null-driver arm is not taken by the paths the model exercises.

| Address | Name | Evidence |
|---|---|---|
| `FUN_00511210` | `ddraw_surfaces_open` | 696 bytes at 0x511210..0x5114c7 (objdump listing, 222 instructions, read 2026-12-13). Fastcall-style single flag in EAX: buffer width/height globals `DAT_0x7c9138`/`DAT_0x7c913c` take 0x280/0x1e0 on zero and 0x320/0x258 otherwise, `FUN_00511df0` runs on the flag, then `DAT_0x881258`/`DAT_0x881254` are loaded from the four-row tables at 0x72f7a8 and 0x72f7b8. Seven driver steps follow through vtable slots +0x50, +0x54, +0x18 (three rounds), +0x30, +0x58, +0x18 and +0x7c on `DAT_0x881270` and `DAT_0x881278`, each with its own error string given to `FUN_005103b0`. The cooperative-level failure returns 0 with the log call only; the steps past it return 0 through 0x511494 after `FUN_00410610`. Success stores 1 at `DAT_0x881264`, clears `DAT_0x881268` and returns 1. Reached from the tail call at 0x511653 in `FUN_005115e0` and from the thunk at 0x511b60 (`XrefsTo 0x511210`, 2026-12-13). Run: `tools/emu/ddraw_surfaces_open.py --mutation-check` (2026-12-13) |
