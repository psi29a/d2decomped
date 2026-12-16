# The video archive open — FUN_004fad10

`game.exe` 1.14d, 95 bytes at `0x4fad10`, `RET 0x4`. Oracle:
`tools/emu/video_archive_open.py`. `mpq-archives.md:111` lists this function among
the game-data archive opens whose priority table was left open; the callee is
`archive_open_with_retry` (`FUN_00517332`, `archive-open-with-retry.md`).

## Reading

Fastcall: ECX a callback address, EDX forwarded as it comes, and one stack word that
picks the archive. The body saves ESI and the caller's EDI, keeps EDX in EDI and ECX
in ESI, then calls `FUN_00406d20` (`get_74c82c`): a nonzero answer zeroes ESI, so
the callback word reaches the open as 0 when `DAT_0074c82c` is set.

The stack word then chooses:

- nonzero — `ECX = 0x6dc788`, the string `d2Xvideo.mpq`, and the block the open
  answers is kept at `0x7d562c`;
- zero — `ECX = 0x6d4c78`, the string `d2video.mpq`, kept at `0x7d5614`.

Either way the open runs as `FUN_00517332(archive name, the incoming EDX,
callback word, 1000)` and its answer is stored in the chosen global before the
branch on it: a zero answer returns with EAX holding that zero, a nonzero one
returns 1. ESI, the caller's EDI and EBP are restored; `RET 0x4` takes the stack
word.

The callers back this up. `XrefsTo 0x4fad10` lists `FUN_00434320` …`FUN_004344a0`
— five one-line wrappers that first call the video shutdown `FUN_004fad70`, then
push 0, zero EDX and set ECX to `0x431a00` — plus two sites in `FUN_00482ef0`.
The strings at the two name addresses sit in the same table: `d2Xvideo.mpq` at
`0x6dc788`, `d2video.mpq` at `0x6d4c78`, followed by `Data\Local\Video\BlizNorth64`.

## What the oracle checks

Each case writes `DAT_0074c82c` directly, so the real `get_74c82c` runs, zeroes the
two handle globals, then calls the wrapper with the stack word, the callback in ECX
and the name in EDX. `FUN_00517332` is hooked as a recorder, so the case compares
the recorded (name, EDX, callback, priority) tuple, both globals afterwards, the
answer, ESP (entry + 4 + 4), the return into the magic address and ESI, EDI and EBP.

Fixed cases cover both archive names with the open succeeding and failing, both
values of `DAT_0074c82c`, a null callback, a null name, a name pointer, a stack word
of 2 and one with the high bit set. The `--mutation-check` run (`tools/emu/video_archive_open.py --exe /path/to/game.exe --mutation-check`,
2026-12-15) prints one `caught` line per planted defect — the stack-word test inverted,
either name used for both branches, the name addresses swapped, the handle not stored or
stored at the neighbouring word, either answer flipped, the callback dropped or kept when
`DAT_0074c82c` is set, the priority off by one, EDX forwarded as zero and the handle
returned instead of 1.

| address | name | notes |
| --- | --- | --- |
| `004fad10` | `video_archive_open` | opens `d2Xvideo.mpq` or `d2video.mpq` through `FUN_00517332`, keeps the block at `0x7d562c` or `0x7d5614` |
