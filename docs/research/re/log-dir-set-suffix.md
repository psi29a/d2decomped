# Log Manager: Set log directory suffix (`FUN_0040f5a0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0040f5a0` (84 bytes; cited in
`docs/research/re/log-manager.md` and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040f5a0` | `log_dir_set_suffix` | 84 bytes (`0x0040f5a0..0x0040f5f3`), fastcall `ECX` suffix string: queries base log path into a 0x104-byte stack buffer via `gamelogs_path` (`FUN_0040f000(buf, 0x104)`), then formats `"%s%s"` (`0x006ce200`) with `(buf, suffix)` into `DAT_00708018` (`max 0x104`) via `FUN_00413a40`. Verified by `tools/emu/log_dir_set_suffix.py --mutation-check` | replaced (d2d uses its own `d2d.log`) |

## `FUN_0040f5a0` (`log_dir_set_suffix`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0040f5a0..0x0040f5b5` | stack frame `0x108`, stack cookie from `0x749de0` | prologue + GS cookie |
| `0x0040f5b6..0x0040f5c5` | `call 0x40f000(ecx=buf, edx=0x104)` | fetch base log path |
| `0x0040f5c6..0x0040f5e7` | `call 0x413a40(0x708018, 0x104, "%s%s", buf, esi); add esp, 0x14` | concatenate prefix + suffix into `DAT_00708018` |
| `0x0040f5e8..0x0040f5f3` | `call 0x681a48; mov esp, ebp; pop ebp; ret` | cookie check + return |

## Verification

```sh
cd tools/emu
.venv/bin/python log_dir_set_suffix.py --exe /path/to/game.exe --mutation-check
```
