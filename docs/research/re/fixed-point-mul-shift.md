# Overflow-guarded fixed-point multiply-shift (`FUN_0057e350`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `0057e350` (64 bytes; cited in `docs/research/re/collision.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0057e350` | `fixed_point_mul_shift` | 64 bytes (`0x0057e350..0x0057e38f`), `__fastcall` (`ECX = a`, `EDX = b`, stack `shift`, `ret 4`). When `shift` is outside `1..31` (`(uint)(shift - 1) > 0x1e`), returns `a` unchanged. Otherwise computes `thresh = 0x7fffffff >>s (((b >>s shift) + shift) & 31)`; if signed `a > thresh`, returns `(a >>s shift) * b` to avoid 32-bit multiply overflow, else returns `(a * b) >>s shift`. Verified by `tools/emu/fixed_point_mul_shift.py --mutation-check` | not ported |

## `FUN_0057e350` (`fixed_point_mul_shift`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x0057e350..0x0057e360` | `lea ecx, [esi-1]; cmp ecx, 0x1e; ja epilogue` | return `a` unchanged unless `1 <= shift <= 31` |
| `0x0057e361..0x0057e37b` | `edi = (b >>s shift) + shift`; `ebx = 0x7fffffff >>s edi`; `cmp eax, ebx; jle` | compute signed overflow threshold and compare with `a` |
| `0x0057e37c..0x0057e38f` | `(a >>s shift) * b` vs `(a * b) >>s shift`; `ret 4` | shift before multiply when `a > thresh`, else multiply then shift |

## Verification

```sh
cd tools/emu
.venv/bin/python fixed_point_mul_shift.py --exe /path/to/game.exe --mutation-check
```
