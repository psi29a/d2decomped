# Storm: Clear intrusive TSExplicitList (`FUN_00418900`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00418900` (61 bytes; cited in
`docs/research/re/celcmp.md`, `docs/research/re/replaced.tsv`,
and `docs/research/re/storm-file.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00418900` | `ts_explicit_list_clear` | 61 bytes (`0x00418900..0x0041893c`), thiscall (`ECX` list), plain `RET`, leaf function. Repeatedly reads head link `eax = [ECX + 8]` while signed `eax > 0`, unlinks it from the Storm doubly-linked list (handling negative `~head` sentinel pointers and positive predecessor pointers), updates `[next + 4]`, and zeros both link fields of each removed node. Verified by `tools/emu/ts_explicit_list_clear.py --mutation-check` | replaced by StormLib |

## `FUN_00418900` (`ts_explicit_list_clear`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00418900..0x00418908` | `eax = [ecx + 8]; test eax, eax; jle 0x41893a` | terminate when head is null or negative sentinel |
| `0x00418909..0x0041892a` | unlink `eax` between `prev` (`~esi` or `esi + eax - [edi+4]`) and `edi = [eax]` | splice head out and update `[edi + 4]` |
| `0x0041892b..0x0041893c` | `[eax] = 0; [eax + 4] = 0; jmp 0x418902` | zero detached node link pointers and repeat |

## Verification

```sh
cd tools/emu
.venv/bin/python ts_explicit_list_clear.py --exe /path/to/game.exe --mutation-check
```
