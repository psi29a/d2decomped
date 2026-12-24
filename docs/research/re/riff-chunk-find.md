# RIFF chunk scanner (`FUN_005166d0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005166d0` (67 bytes; cited in `docs/research/re/src-frontier.md`, `docs/research/re/names.tsv`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005166d0` | `riff_chunk_find` | 67 bytes (`0x005166d0..0x00516710`), custom register (`EAX` = buffer, `EBX` = FourCC tag, `ECX` = `uint32_t *rem`, `[ESP+4]` = `uint32_t *size_out`), `RET 4`. Leaf scanner walking 8-byte `(tag, size)` RIFF chunks while `*rem >= 8`; on tag match stores `size` in `*size_out`, updates `*rem`, and returns payload pointer (`ptr + 8`), else returns `0`. Verified by `tools/emu/riff_chunk_find.py --mutation-check` | replaced (audio) |

## `FUN_005166d0` (`riff_chunk_find`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005166d0..0x005166df` | `cmp dword [ecx], 8`; `jb 0x516700` | fail if fewer than 8 bytes remain |
| `0x005166e0..0x005166ff` | subtract 8, read `(tag, size)`, compare `tag == ebx`, else advance by `size` while `rem >= 8` | walk RIFF chunk headers |
| `0x00516700..0x00516710` | miss returns `0`; hit stores `size` to `[[ebp+8]]` and returns payload ptr; `ret 4` | return payload pointer or null |

## Verification

```sh
cd tools/emu
.venv/bin/python riff_chunk_find.py --exe /path/to/game.exe --mutation-check
```
