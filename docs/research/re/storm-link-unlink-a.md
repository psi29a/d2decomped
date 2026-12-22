# STORM: Intrusive TSLink unlink helper A (`FUN_00418be0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00418be0` (50 bytes; cited in `docs/research/re/storm-file.md`
and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418be0` | `storm_link_unlink_a` | 50 bytes (`0x00418be0..0x00418c11`), `__thiscall void(ECX=link)`, `RET`. If `[ECX] == 0` returns immediately. Otherwise reads `prev = [ECX+4]`: when `prev < 0` (signed) computes `slot = ~prev`, else computes `slot = prev + (ECX - [[ECX]+4])`; writes `[slot] = [ECX]`, `[[ECX]+4] = [ECX+4]`, and zeroes `[ECX]` and `[ECX+4]`. Verified by `tools/emu/storm_link_unlink_a.py --mutation-check` | replaced (StormLib) |

## `FUN_00418be0` (`storm_link_unlink_a`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418be0..0x00418be6` | `mov esi, [ecx]; test esi, esi; je end` | no-op when link is not linked (`next == 0`) |
| `0x00418be7..0x00418bf9` | `edx = [ecx+4]`; `edx < 0 ? ~edx : edx + (ecx - [esi+4])`; `[edx] = esi` | splice predecessor's `next` slot to `esi` |
| `0x00418bfb..0x00418c11` | `[[ecx]+4] = [ecx+4]; [ecx] = 0; [ecx+4] = 0` | update successor's `prev` link and clear this link |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_link_unlink_a.py --exe /path/to/game.exe --mutation-check
```
