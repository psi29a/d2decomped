# Log manager message list unlink (`FUN_0040fc60`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0040fc60` (66 bytes; cited in `docs/research/re/log-manager.md` and `docs/research/re/stubs.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040fc60` | `log_msg_list_unlink` | 66 bytes (`0x0040fc60..0x0040fca1`), `__thiscall` (`ECX = list`, stack `node`, `ret 4`). Selects `eax = node ? node : list + 4`; if `next = [eax] != 0`, resolves the predecessor link slot as `~prev` when signed `prev < 0` or `prev + (eax - [next + 4])` otherwise, stores `next` into that slot, updates `[next + 4] = prev`, and zeroes `[eax]` and `[eax + 4]`. Verified by `tools/emu/log_msg_list_unlink.py --mutation-check` | not ported |

## `FUN_0040fc60` (`log_msg_list_unlink`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0040fc60..0x0040fc73` | `eax = [ebp+8] ? [ebp+8] : ecx+4`; `esi = [eax]; test esi, esi; je done` | pick target link and bail out if unlinked |
| `0x0040fc74..0x0040fc87` | `edx = [eax+4]`; if `edx < 0` `not edx` else `edx += eax - [esi+4]`; `[edx] = esi` | stitch predecessor link to `next` |
| `0x0040fc88..0x0040fca1` | `[[eax]+4] = [eax+4]; [eax] = 0; [eax+4] = 0; ret 4` | update `next.prev` and clear unlinked node |

## Verification

```sh
cd tools/emu
.venv/bin/python log_msg_list_unlink.py --exe /path/to/game.exe --mutation-check
```
