# CRYPTO: Free SRP context bignums (`FUN_00528630`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00528630` (48 bytes; cited in
`docs/research/re/srp-sha.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00528630` | `srp_context_free_numbers` | 48 bytes (`0x00528630..0x0052865f`), thiscall `ECX` pointer-to-context, plain `RET`: loads `ctx = [ecx]`; when `[ctx] != 0`, frees `[ctx+8]` then `[ctx+4]` via `FUN_0052a600`, and clears `[ctx] = 0`. Verified by `tools/emu/srp_context_free_numbers.py --mutation-check` | not ported |

## `FUN_00528630` (`srp_context_free_numbers`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00528630..0x00528639` | `push esi; mov esi, ecx; mov eax, [esi]; cmp dword [eax], 0; je 0x528656` | load context pointer and check initialized flag |
| `0x0052863a..0x0052864b` | `mov ecx, [eax+8]; call 0x52a600; mov eax, [esi]; mov ecx, [eax+4]; call 0x52a600` | free second then first SRP bignum |
| `0x0052864c..0x0052865f` | `mov dword [[esi]], 0; pop esi; ret` (both paths) | clear initialized flag and return |

## Verification

```sh
cd tools/emu
.venv/bin/python srp_context_free_numbers.py --exe /path/to/game.exe --mutation-check
```
