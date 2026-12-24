# EXCEPTIONS: Imagehlp teardown (`FUN_0040b500`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0040b500` (53 bytes; cited in `docs/research/re/exceptions.md`
and `docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040b500` | `imagehlp_teardown` | 53 bytes (`0x0040b500..0x0040b534`), `int()`, `RET`. Clears `DAT_0075d014 = 0`; if `hmod = DAT_0075cfd8` is non-null, calls IAT `[0x6cc14c](hmod)` (`FreeLibrary`) and clears `DAT_0075cfd8 = 0`; calls IAT `[0x6cc1fc](0x75cfbc)` (`DeleteCriticalSection`) and returns `1`. Verified by `tools/emu/imagehlp_teardown.py --mutation-check` | not ported |

## `FUN_0040b500` (`imagehlp_teardown`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0040b500..0x0040b523` | `DAT_0075d014 = 0`; if `DAT_0075cfd8 != 0`: `FreeLibrary(hmod); DAT_0075cfd8 = 0` | unload `imagehlp.dll` if loaded |
| `0x0040b524..0x0040b534` | `DeleteCriticalSection(0x75cfbc); return 1` | destroy critical section and return `1` |

## Verification

```sh
cd tools/emu
.venv/bin/python imagehlp_teardown.py --exe /path/to/game.exe --mutation-check
```
