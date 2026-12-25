# UI: the skill-icon state reset (`FUN_004a8a30`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `verified` on 2026-12-25
(`python3 tools/gaps.py`): `004a8a30` (452 bytes, `UI/?`; skills.md "The client HUD (D2Client) lives
at 004a8xxx..004aaxxx" names its load of `Spells\Skillicon`, and `apps/d2d/load.cpp:370` loads the
same DC6s). No oracle ran it: `tools/emu/ui_state.py` hooks `0x4A8A30` as one of the callbacks the
init page registers.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004a8a30` | `skill_icon_state_reset` | 452 bytes (`0x004a8a30..0x004a8bf3`), no arguments, plain `RET`, one caller: the init page `FUN_00453d90`. Loads `Spells\Skillicon` and a per-class DC6 handle's slot, then resets the client HUD's skill-icon globals to -1 / 0 over two runs and a 0x3c5-byte clear. Verified by `tools/emu/ui_skill_icon_state_reset.py --mutation-check` | loaded once a class in `apps/d2d/load.cpp`, which resets its own typed state instead of these globals |

## `FUN_004a8a30` (`skill_icon_state_reset`)

Rows in address order. `ui_dc6_load` is `FUN_004520c0` (ECX a relative name under
`DATA\GLOBAL\UI\`, plain `RET`; names.tsv), and the memset is `FUN_00681ef0`.

| Range | Instructions | Meaning |
|---|---|---|
| `0x004a8a31..0x004a8a3b` | `ui_dc6_load("Spells\Skillicon" at 0x6da460)`; `[0x7c07f8] = eax` | the generic 48-cel file's handle goes to `DAT_007c07f8` (skills.md) |
| `0x004a8a40..0x004a8a55` | class byte `[0x7a0522]`, ×34, then `ui_dc6_load(0x724ac4 + class*0x22)` | the loader is told one dword *into* the class table's slot |
| `0x004a8a5a..0x004a8a68` | the same index again, answer stored at `[class*34 + 0x724ac0]` | the slot's first dword takes the answer; the two index computations differ only by that one dword |
| `0x004a8a6f..0x004a8bc0` | `OR eax,0xffffffff`, then 68 `mov [addr], eax`: 16 dwords at `0x7c06c8..0x7c0704` and 52 at `0x7c0728..0x7c07f4` | the two runs of -1 |
| `0x004a8baf..0x004a8bc5` | `memset(0x7c0300, 0, 0x3c5)`, cdecl, cleaned by `add esp, 0xc` at `0x004a8bdb` | zeroes `0x7c0300..0x7c06c4`, which covers the first 0xf0 bytes of the -1 run above — so the order matters |
| `0x004a8bcd..0x004a8bd7` | `mov ecx, 0x3c; mov edi, 0x7c05d0; stosd rep` | writes -1 over `0x7c05d0..0x7c06bc`, inside the range just cleared: those bytes end up -1 and `0x7c06c0..0x7c06c4` stay zero |
| `0x004a8bd9..0x004a8bed` | `xor eax,eax`; four `mov [addr], eax` at `0x7c07a8..0x7c07b4` | those four dwords are zeroed last, from inside the second -1 run |

## Verification

```sh
cd tools/emu
.venv/bin/python ui_skill_icon_state_reset.py --exe /path/to/game.exe --mutation-check
```

The two `ui_dc6_load` calls and the memset are hooked at their entry: a load's name pointer is
recorded and answered from the case in call order, and the memset's three arguments are recorded with
the fill performed. Everything else runs as game.exe wrote it. The whole affected window
(`0x7c0300..0x7c07f8`) is prefilled with 0xa5 bytes so a byte the pass does not touch stays
recognisable, and afterwards each byte of that window plus both answer slots is compared against
the model's expectation — which pins the two runs' bounds, the memset's size, the STOSD count, the
order the clear and the -1 run happen in, the four zeroed dwords, which answer lands in which slot
and the class index's byte address.

Four fixed cases (a first class, a last class index, two classes whose neighbouring bytes differ so
the byte address is pinned, both answers equal) plus random cases; eight mutants plant a short memset,
a STOSD one dword short, the clear taken after the -1 run, one dword missing from the first run, the
four zeroed dwords skipped, the class byte read a byte away, the loader told the slot's first dword
instead of its second, and the two answers traded. Each was caught at 200 cases and at `--count 1`
on seeds 777 and 4242.