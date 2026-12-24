# Page-size power-of-two initializer (`FUN_00411a20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00411a20` (48 bytes; cited in `docs/research/re/win32.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00411a20` | `page_size_pow2_init` | 48 bytes (`0x00411a20..0x00411a4f`), plain `RET`. Allocates a 0x24-byte `SYSTEM_INFO` buffer on the stack, calls `GetSystemInfo` (`IAT 0x006cc1f0`), reads `dwPageSize` at `+0x04`, initializes `EAX = 1` and `DAT_00776cb8 = 1`, and while `dwPageSize > 1` doubles `EAX` until `EAX >= dwPageSize` (unsigned) before storing `EAX` to `DAT_00776cb8` and returning `EAX`. Verified by `tools/emu/page_size_pow2_init.py --mutation-check` | not ported |

## `FUN_00411a20` (`page_size_pow2_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00411a20..0x00411a2f` | `sub esp, 0x24`; `GetSystemInfo(&si)` via `[0x006cc1f0]` | populate stack `SYSTEM_INFO` |
| `0x00411a30..0x00411a40` | `ecx = [ebp-0x20]`, `eax = 1`, `DAT_00776cb8 = 1`, `jbe` epilogue | store 1 and return when `dwPageSize <= 1` |
| `0x00411a41..0x00411a4f` | `do { eax += eax } while (eax < ecx)`; `DAT_00776cb8 = eax`; `ret` | round up to power of two and publish |

## Verification

```sh
cd tools/emu
.venv/bin/python page_size_pow2_init.py --exe /path/to/game.exe --mutation-check
```
