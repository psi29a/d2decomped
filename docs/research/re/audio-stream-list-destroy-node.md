# Storm Audio: Destroy and free audio-stream list node (`FUN_00419b90`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00419b90` (64 bytes; cited in
`docs/research/re/audio-stream-dtor.md` and `docs/research/re/storm-file.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00419b90` | `audio_stream_list_destroy_node` | 64 bytes (`0x00419b90..0x00419bcf`), `__thiscall void *(ECX=list, node)`, `RET 4`, two callees (`audio_stream_dtor`, `FUN_00412650`). Reads the next pointer at `[src+4]` (with `src = node`, or `list+4` when `node == 0`), clamps signed `<= 0` to `0` for the return value, runs `audio_stream_dtor(ECX=node)`, frees `node` via `FUN_00412650(node, 0x708408, -2, 0)`, and returns the saved next pointer. Verified by `tools/emu/audio_stream_list_destroy_node.py --mutation-check` | replaced (StormLib) |

## `FUN_00419b90` (`audio_stream_list_destroy_node`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00419b90..0x00419bb1` | `src = node ? node : list+4; edi = ([src+4] > 0) ? [src+4] : 0` | read and clamp successor pointer before destruction |
| `0x00419bb2..0x00419bc7` | `audio_stream_dtor(ECX=node); FUN_00412650(node, 0x708408, -2, 0)` | destroy audio stream and free its record |
| `0x00419bc8..0x00419bcf` | `mov eax, edi; ret 4` | return saved successor pointer or 0 |

## Verification

```sh
cd tools/emu
.venv/bin/python audio_stream_list_destroy_node.py --exe /path/to/game.exe --mutation-check
```
