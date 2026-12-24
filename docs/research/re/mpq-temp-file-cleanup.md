# ComCallback: cleanup temp file context (`FUN_00506990`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00506990` (81 bytes; cited in
`docs/research/re/comcallback.md`, `docs/research/re/frontier-ring.md`, and
`docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00506990` | `mpq_temp_file_cleanup` | 81 bytes (`0x00506990..0x005069e0`), `int __stdcall(void *ctx)`, `RET 4`. Asserts `[ctx] == 9` (else logs error `0x66` and calls `exit(-1)`). Calls `FUN_004f5e80(ctx + 0x140)`; when `DAT_0087e968 == 0`, deletes `ctx + 0x40` via `KERNEL32!DeleteFileA`. Returns `1`. Verified by `tools/emu/mpq_temp_file_cleanup.py --mutation-check` | not ported |

## `FUN_00506990` (`mpq_temp_file_cleanup`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00506990..0x005069b7` | `cmp [esi], 9; je ok` else log `0x66` & `exit(-1)` | validate context tag |
| `0x005069b8..0x005069c3` | `lea eax, [esi+0x140]; push eax; call 0x4f5e80` | close/release inner object |
| `0x005069c4..0x005069e0` | if `[0x87e968] == 0` `DeleteFileA(esi+0x40)`; `mov eax, 1; ret 4` | optionally delete file and return 1 |

## Verification

```sh
cd tools/emu
.venv/bin/python mpq_temp_file_cleanup.py --exe /path/to/game.exe --mutation-check
```
