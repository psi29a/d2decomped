# STORM: Intrusive TSLink unlink helper B (`FUN_00418c20`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00418c20` (50 bytes; cited in `docs/research/re/storm-file.md`
and `docs/research/re/replaced.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418c20` | `storm_link_unlink_b` | 50 bytes (`0x00418c20..0x00418c51`), `__thiscall void(ECX=link)`, `RET`. If `[ECX] == 0` returns immediately. Otherwise reads `prev = [ECX+4]`: when `prev < 0` (signed) computes `slot = ~prev`, else computes `slot = prev + (ECX - [[ECX]+4])`; writes `[slot] = [ECX]`, `[[ECX]+4] = [ECX+4]`, and zeroes `[ECX]` and `[ECX+4]`. Verified by `tools/emu/storm_link_unlink_b.py --mutation-check` | replaced (StormLib) |

## `FUN_00418c20` (`storm_link_unlink_b`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418c20..0x00418c26` | `mov esi, [ecx]; test esi, esi; je end` | no-op when link is not linked (`next == 0`) |
| `0x00418c27..0x00418c39` | `edx = [ecx+4]`; `edx < 0 ? ~edx : edx + (ecx - [esi+4])`; `[edx] = esi` | splice predecessor's `next` slot to `esi` |
| `0x00418c3b..0x00418c51` | `[[ecx]+4] = [ecx+4]; [ecx] = 0; [ecx+4] = 0` | update successor's `prev` link and clear this link |

## Verification

```sh
cd tools/emu
.venv/bin/python storm_link_unlink_b.py --exe /path/to/game.exe --mutation-check
```
