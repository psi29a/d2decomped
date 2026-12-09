# An thiscall that compares one object field against its argument

`FUN_004df770` (region 0x4df770..0x4df782) is a thiscall with one stack dword: it returns 1 when the dword at `[ECX+4]`
equals that argument, and 0 otherwise.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4df770` | `object_field_four_equality` | thiscall, one stack argument (`ret 4`): `EDX = [ECX+4]`, then `sete al` against `[EBP+8]`. The two exits are `mov eax,1`-shaped in effect: EAX holds 0 or 1 and nothing else runs. No write to the object or to the argument; ECX is not stored. XrefsTo found no reference, and no absolute pointer in the initialised data sections (measured 2026-12-09) | no counterpart located; d2d writes its own comparisons inline |

## The disassembly

```asm
004df770  push ebp / mov ebp,esp
004df773  mov    edx,[ecx+0x4]         ; the object's field, as a dword
004df776  xor    eax,eax
004df778  cmp    edx,[ebp+0x8]         ; this function's own argument
004df77b  sete   al                    ; EAX holds the comparison's zero flag, inverted
004df77e  pop ebp / ret 0x4
```

`sete al` is an unsigned-equal test that leaves only a byte in EAX, so the result is exactly 1 for equal and 0 otherwise;
the `xor eax,eax` before it makes the other exit's value unambiguous.

## What belongs to it

Nothing else. The function has no callee, reads one dword of its object and one dword of the stack, and writes neither.

## How it is reached

Nothing reaches this code: XrefsTo lists no reference to 0x4df770 and a scan of the initialised data sections finds no
absolute pointer to it (measured 2026-12-09). Which object carries that field, and what the argument would have been, is
therefore unknown; the comparison is what this trace records. The 0x4df7xx neighbourhood holds unrelated code (for example
`FUN_004df6c0`, which fills a local frame from a unit's fields), so no grouping of this predicate with its neighbours
follows from the address alone.

## d2d

No counterpart found in the tree.

## Oracle notes

- `tools/emu/object_field_four_equality.py` gives the fake object a guard on each side and sets one dword at +4, so the
  read's offset is measurable: ECX points just past the leading guard. Cases cover equal pairs, pairs one apart, pairs
  that differ in the high half only, and random pairs; both guards and each remaining byte of the block are compared after
  the call, since nothing in it may change.
- The observations are EAX, ESP where `ret 4` leaves it (where the frame plus its argument pops) and EBP restored to
  zero. Six mutants cover the read taken from the dword before the one used, from the dword after it, as a word instead
  of a dword, the comparison inverted, and each constant exit forced; the run catches those six on seeds 1, 5 and 9.

```sh
cd tools/emu
.venv/bin/python object_field_four_equality.py --exe /path/to/game.exe --mutation-check
```