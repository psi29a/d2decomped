# BNET: load Realms.bin table (`FUN_005182b0`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `005182b0` (72 bytes; cited in `docs/research/re/gateway-ini.md` and `tools/emu/bnetgw.py`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005182b0` | `bnet_load_realms_bin` | 72 bytes (0x005182b0..0x005182f7), __fastcall void(ECX=obj), RET. Initializes local size=0, calls FUN_0041b650('Data\\Global\\Realms.bin', obj+0x20, &size, 0, 0), and asserts (line 0x188) if the load returns 0. Verified by tools/emu/bnet_load_realms_bin.py --mutation-check | not ported |

## `FUN_005182b0` (`bnet_load_realms_bin`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x005182b0..0x005182d0` | `out_sz = 0; eax = FUN_0041b650(0x6decf0, ecx+0x20, &out_sz, 0, 0)` | load Data\Global\Realms.bin into obj+0x20 |
| `0x005182d1..0x005182f3` | `if (!eax) assert(0x188)` | abort on load failure |
| `0x005182f4..0x005182f7` | `mov esp, ebp; pop ebp; ret` | return on success |

## Verification

```sh
cd tools/emu
.venv/bin/python bnet_load_realms_bin.py --exe /path/to/game.exe --mutation-check
```
