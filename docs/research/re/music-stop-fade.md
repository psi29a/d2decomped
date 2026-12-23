# SOUND: Stop music and fade out (`FUN_00514960`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00514960` (48 bytes; cited in
`docs/research/re/d2win-messages.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00514960` | `music_stop_fade` | 48 bytes (`0x00514960..0x0051498f`), no-arg plain `RET`: if `DAT_00881794` (active song) is non-null, clears `DAT_00881798` (playlist flag), queries `sample_streaming` (`FUN_00515c30(ecx=song)`), and if streaming calls `FUN_00515c60(ecx=DAT_00881794, edx=0, 0xc8)`. Verified by `tools/emu/music_stop_fade.py --mutation-check` | not ported |

## `FUN_00514960` (`music_stop_fade`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00514960..0x00514969` | `mov ecx, [0x881794]; test ecx, ecx; je 0x51498f` | no-op when no active song |
| `0x0051496a..0x0051497c` | `mov [0x881798], 0; call 0x515c30; test eax, eax; je 0x51498f` | clear playlist flag and check whether song is streaming |
| `0x0051497d..0x0051498f` | `mov ecx, [0x881794]; push 0xc8; xor edx, edx; call 0x515c60; ret` | fade song out over 200 ms (`0xc8`) |

## Verification

```sh
cd tools/emu
.venv/bin/python music_stop_fade.py --exe /path/to/game.exe --mutation-check
```
