# The archive open's drive retry `FUN_00517128`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), traced
2026-12-13. `switches.md` and `mpq-archives.md` place the archive opens as
`FUN_00517332` → `FUN_00517299` → `FUN_0041ba60`, and note that `FUN_00517299`
has a fallback `FUN_00517128` that passes flags 2. This is that fallback.

The oracle is `tools/emu/archive_open_drive_retry.py`; it runs game.exe's own
code against scripted answers from the four Windows imports and from
`FUN_0041ba60`:

```sh
cd tools/emu && .venv/bin/python archive_open_drive_retry.py --exe /path/to/game.exe --mutation-check
```

## The reading

369 bytes, `0x517128..0x517295`, three stack arguments and `RET 0xc`. `ESI`
holds a 0x104-byte buffer the caller owns; the function writes into it and the
caller's copy is what the open sees.

```text
00517131  EAX = DAT_00749de0 ^ EBP                      ; the stack cookie
00517146  [EBP-0x10c] = arg1                            ; the path
00517152  [EBP-0x114] = arg3                            ; the out pointer
00517158  EAX = GetModuleFileNameA(0, ESI, 0x104)
0051715e  ESI[0x103] = 0
0051716c  EAX = EDI + 1 ; [EBP-0x110] = EAX
00517178  EAX = str_find_char(EAX, '\')                 ; FUN_00413490
00517189  EAX = str_find_char([EBP-0x110], '\')
0051718e  EDI = EAX ; loop while EDI[0] != 0
00517195  EDI[0] = 0                                    ; cut at the last separator
005171a4  FUN_00413800(ESI, "\", 0x7fffffff)            ; append
005171b1  FUN_00413800(ESI, [EBP-0x10c], 0x7fffffff)    ; append the path
005171c2  EAX = FUN_0041ba60(ESI, arg2, 2, arg3)
005171c9  JNZ -> return 1
005171db  EAX = GetLogicalDriveStringsA(0x104, [EBP-0x108])
005171e3  JZ  -> return 0 ; 0x5171eb JA -> return 0     ; length past 0x104
005171f7  while ([EBP-0x10c])[0] == '\' skip a byte     ; the leading separators
00517215  JZ  -> return 0                               ; an empty drive list
00517221  EAX = strlen(token) ; [EBP-0x110] = the byte past its NUL
0051722f  EAX = GetDriveTypeA(token) ; JNZ 0x51727c     ; 5 is DRIVE_FIXED
00517244  EAX = GetVolumeInformationA(token, 0, 0, 0, 0, 0, 0, 0) ; JZ 0x51727c
00517251  FUN_004135d0(ESI, token, 0x7fffffff)          ; copy over the buffer
0051725e  FUN_00413800(ESI, [EBP-0x10c], 0x7fffffff)    ; append the path
0051726f  EAX = FUN_0041ba60(ESI, arg2, 2, arg3) ; JNZ -> return 1
00517282  loop while [EBP-0x110][0] != 0
00517287  EAX = 0
```

`FUN_00413490` is `str_find_char` (`str-helpers.md`). The two copy helpers
differ and the difference is the whole point: `FUN_004135d0` writes from offset
0 of its destination, while `FUN_00413800` scans the destination to its NUL and
appends there, bounded by `destination + n - 1`. So the first open is asked for
the module folder plus a separator plus the path, and each retry for a drive
root plus the path.

The walk at `0x51716c` looks for a separator from `ESI + 1`, so a separator at
offset 0 is skipped, and it repeats while the byte it landed on is not the NUL,
which leaves `EDI` on the last separator of the module path and writes a NUL
over it: the folder without its trailing separator. A module path with no
separator at offset 1 or later leaves `EDI` at `ESI` and empties the buffer, so
the first open is asked for `\` plus the path.

The separator appended at `0x5171a4` is what joins the folder to the path. The
path argument is used twice, once as it stands and once with its leading
separators skipped (`0x5171f7`), and the skipped form is what the retries use,
so a path that leads with a separator opens under the drive root.

`GetLogicalDriveStringsA` writes one NUL-terminated root per drive and a final
NUL. A return of 0, or a return past 0x104, ends the function with 0 before the
list is read. The token walk steps past each token's NUL, so the walk ends at
the final empty string and returns 0.

## What belongs to it

`FUN_00517299` is the caller and the primary open: the same buffer handed over
in `ESI`, the same `GetModuleFileNameA` and the same two appends, and
`FUN_0041ba60` with flags 2 or 3 taken from its third argument rather than the
constant 2 here (`switches.md` "-direct and -txt"). `FUN_00517332` picks between
them. `FUN_0041ba60` (`sfile_open_plain`, `storm-file.md`) stores
`(flags >> 2) & 1` at the archive's `+ 0x114`, and flags 2 leaves it 0, so
Storm's search checks loose files at the first archive only.

The drive walk is the part d2d has no counterpart for: `game::open_game_data`
(`components/game/gamedata/gamedata_load.cpp`) resolves one data directory and
opens the archives under it, while game.exe retries the same path under each
fixed drive that reports volume information.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00517128` | `archive_open_drive_retry` | Three stack arguments (path, selector, out pointer) plus a 0x104-byte buffer in `ESI`, `RET 0xc`. Cuts the module path at its last separator, appends a separator and the path, and asks `FUN_0041ba60` to open it with flags 2; a nonzero answer returns 1. Otherwise `GetLogicalDriveStringsA` fills a local (0 or a length past 0x104 returns 0), the leading separators of the path are skipped, and each root whose `GetDriveTypeA` says 5 and whose `GetVolumeInformationA` succeeds gets that root copied over the buffer with the path appended and the same open retried. The first success returns 1, the walk running to its end returns 0. Sole caller `FUN_00517299` at `0x51731f` (XrefsTo, measured 2026-12-13). Run: `cd tools/emu && .venv/bin/python archive_open_drive_retry.py --exe /path/to/game.exe --mutation-check` | `game::open_game_data` opens one data directory; the fixed-drive retry has no counterpart there |