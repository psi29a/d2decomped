# Log manager message list destructor (`FUN_0040fd40`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0040fd40` (65 bytes; cited in `docs/research/re/log-manager.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040fd40` | `log_msg_list_dtor` | 65 bytes (`0x0040fd40..0x0040fd80`), `__thiscall` (`ECX = list`), plain `RET`. Installs an MSVC SEH frame (`handler = 0x006c9d08`, `trylevel = -1`, security cookie XOR `EBP`), calls `FUN_0040faa0(ecx=list)`, restores `fs:[0]`, and preserves `EAX`. Verified by `tools/emu/log_msg_list_dtor.py --mutation-check` | not ported |

## `FUN_0040fd40` (`log_msg_list_dtor`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0040fd40..0x0040fd65` | link SEH frame (`0x6c9d08`) onto `fs:[0]`; save `ecx` to `[ebp-0x10]` | establish SEH prologue |
| `0x0040fd66..0x0040fd71` | `[ebp-4] = -1`; `call FUN_0040faa0` | clear/destroy list nodes with `this` in `ECX` |
| `0x0040fd72..0x0040fd80` | restore `fs:[0]` from `[ebp-0xc]`; epilogue; `ret` | unlink SEH frame and return |

## Verification

```sh
cd tools/emu
.venv/bin/python log_msg_list_dtor.py --exe /path/to/game.exe --mutation-check
```
