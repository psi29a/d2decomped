# d2d for D2Vita

## Which file do I need?

On a PS Vita: `d2d.vpk`, from a release's `d2vita-vita` zip.

1. Install D2Vita and copy your Diablo II files as its own guide says. d2d
   reads the same folder, `ux0:data/d2vita/1.14d/`.
2. Install `d2d.vpk` with VitaShell. It's an app of its own, beside D2Vita.
3. Start d2d from the home screen, not D2Vita.

Leave the original `Game.exe` where it is. Don't replace it with the one from
the `d2vita-win32` zip: D2Vita can't run that one (see "Win32" below), and
D2Vita itself then stops working too.

Nobody has told us yet how far d2d gets on a real Vita. If it crashes, open an
issue with the newest `psp2core-*.psp2dmp` from `ux0:data/` and
`ux0:data/d2vita/1.14d/d2d.log`. Read the log first; it has file paths in it.

## The two builds

[D2Vita](https://github.com/Franckrst/D2Vita) runs Diablo II on the PS Vita.
It runs game.exe 1.14d through its own PE loader and an x86-to-ARMv7 dynarec,
out of `ux0:data/d2vita/1.14d/`. d2d comes in two builds for it, both d2d
alone (`-DD2D_GAME_ONLY=ON`: no launcher, d2proxy, Sentry, tools or tests).
FFmpeg's Bink decoder is in both, for the cinematics.

| Build | Files | Made by |
|---|---|---|
| Win32 | `Game.exe`, `SDL3.dll`, `OpenAL32.dll` | `tools/porter.sh win32` (MinGW i686) |
| PS Vita | `eboot.bin`, `d2d.vpk` | `tools/porter.sh vita` (VitaSDK) |

CI builds both on every code change: the `D2Vita (Win32)` and
`D2Vita (PS Vita)` jobs, as the `d2vita-win32` and `d2vita-vita` artifacts. A
release has them as zips. Locally, with Docker: `make vita` and
`make win32` (the Makefile has what they fetch).

## Win32: Game.exe

A 32-bit d2d in place of game.exe, with SDL3 and OpenAL Soft beside it.
libstdc++, winpthread and zlib are linked in. It runs on Windows (and Wine).
D2Vita doesn't run it, for two reasons:

- Its loader takes the official 1.14d alone, by file size and link date
  (`src/runtime/exe_identity.cpp` there, read 2026-12-29): it patches that
  file at fixed addresses, which are something else in ours.
- It serves the Windows functions game.exe imports (`docs-site/shims.md`
  there) and draws through Glide. SDL3.dll needs Win32 and graphics imports
  beyond those. `i686-w64-mingw32-objdump -p` lists what these three files
  import.

It would be emulated x86 too. The way for D2Vita to run d2d is the native
build below: start its `eboot.bin` in place of the emulator.

## PS Vita: d2d.vpk

d2d built natively for the Vita's ARMv7 by VitaSDK: SDL3's Vita backend
(GXM), OpenAL Soft, no dynarec. `eboot.bin` is the unsafe self; `d2d.vpk`
installs it as its own app (title `DDEC00001`, in VitaShell). It asks for the
extended-memory app mode (`ATTRIBUTE2=12`), as D2Vita does.

It uses D2Vita's folder: the MPQs come from `ux0:data/d2vita/1.14d/`, and
`d2d.cfg`, `d2d.log` and `save/` go there too, beside game.exe's `Save`.
A `data =` line in `d2d.cfg` points it at other MPQs.

Not there yet:

- It hasn't run on a Vita. The newlib heap (300 MiB, `apps/d2d/main.cpp`) is
  a guess.
- No network: the Vita needs `sceNetInit` before sockets, and d2d doesn't
  call it. LAN and TCP/IP join fail.
- devctl is off: the Vita has no Unix sockets.
