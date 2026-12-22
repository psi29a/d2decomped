# Log Manager: Intrusive list head constructor (`FUN_0040fb50`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0040fb50` (84 bytes; cited in
`docs/research/re/log-manager.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040fb50` | `log_list_head_init` | 84 bytes (`0x0040fb50..0x0040fba3`), thiscall `ECX` object: installs an SEH frame, sets `[ecx] = 0`, `[ecx+4] = ecx+4`, `[ecx+8] = ~(ecx+4)` (Storm sentinel tail), restores `fs:[0]`, and returns `ecx`. Verified by `tools/emu/log_list_head_init.py --mutation-check` | not ported |

## `FUN_0040fb50` (`log_list_head_init`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0040fb50..0x0040fb77` | SEH frame setup (`fs:[0]`) + save `this` | standard MSVC EH prologue |
| `0x0040fb78..0x0040fb8d` | `[ecx+4]=ecx+4; [ecx]=0; [ecx+8]=~(ecx+4)` | initialize empty Storm intrusive list head |
| `0x0040fb8e..0x0040fba3` | restore `fs:[0]`; return `eax = this` | epilogue |

## Verification

```sh
cd tools/emu
.venv/bin/python log_list_head_init.py --exe /path/to/game.exe --mutation-check
```
