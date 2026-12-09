# Place an object through one factory, then give it its company

`FUN_0054e260` (region 0x54e260..0x54e298) takes EAX and EBX in registers plus one stack dword (`ret 4`). It calls the
object factory with two of those values as arguments, and when the unit comes back it passes that unit to the
champion-company routine.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x54e260` | `place_unit_then_company` | EAX and EBX in registers, one stack argument (`ret 4`). `FUN_005a43e0(ECX = arg, stack: EBX, EAX, 1, 0, 0, 1)`; a zero result returns that zero with no further call. Otherwise `FUN_0054e1e0(ESI = the unit, ECX = arg, stack: EAX, EBX)` runs and 1 comes back. XrefsTo found no reference (measured 2026-12-09) | none located; d2d spawns its own units through a different path |

## The disassembly

```asm
0054e265  mov    edi,[ebp+0x8]                 ; this function's own stack argument
0054e268  push   0x1 / push 0x0 / push 0x0 / push 0x1     ; the four constants, highest first
0054e270  mov    esi,eax                       ; the caller's EAX
0054e272  push   esi
0054e273  push   ebx                          ; so [ESP] holds EBX and [ESP+4] holds that EAX
0054e274  mov    ecx,edi
0054e276  call   FUN_005a43e0                  ; ret 0x18, so it pops those six dwords itself
0054e27b  test   eax,eax / jne 0x54e285
0054e27f  pop edi / pop esi / pop ebp / ret 0x4           ; the zero path: EAX already holds the result's zero
0054e285  push   esi                          ; still the caller's EAX at this point
0054e286  push   ebx
0054e287  mov    esi,eax                       ; now the unit the factory gave back
0054e289  call   FUN_0054e1e0                  ; ret 8: two dwords, and the unit travels in ESI
0054e28e  pop edi / mov eax,0x1 / pop esi / pop ebp / ret 0x4
```

## What belongs to it

- `FUN_005a43e0` (`ret 0x18`, gaps row `components/game/objgroups.cpp`) is the factory monsters.md documents for a unique
  or champion at a spot (`:265`, and `:516` for the pack variants). It reads only its stack arguments in its prologue, so
  ECX here carries this function's own argument rather than an object.
- `FUN_0054e1e0` (`ret 8`) is the company routine at monsters.md `:283`: it takes the unit in ESI and brings `rand(3) + 1`
  more of it within radius 4. Its result is not read here, so this function's answer is 1 whenever the factory gave a unit.

## How it is reached

Nothing reaches this code: XrefsTo lists no reference to 0x54e260 (measured 2026-12-09). Its argument and the two register
values would therefore have been chosen by code that no longer exists in this binary, so what they meant is unknown; the
two calls' order and arguments are what this trace records.

## d2d

No counterpart found in the tree: objgroups.cpp in d2decomped places units through its own spawn helpers rather than this
pair of functions.

## Oracle notes

- `tools/emu/place_unit_then_company.py` hooks both callees, so each records what reached it: ECX and the six stack words
  for the factory (in address order, which puts EBX first), and ESI, ECX and the two stack words for the company call. The
  factory answers with a value the case sets, which is what decides the branch.
- A watched block of 32 bytes is compared afterwards, since this function writes no memory of its own, and ESP is checked
  where `ret 4` leaves it. Cases pair a zero factory result with non-zero ones and give EAX and EBX different values so a
  swapped argument shows. Six mutants cover each exit's constant, the factory call dropped, the company call dropped, the
  company receiving the caller's EAX instead of the unit, and its two stack words swapped; the run catches those six on
  seeds 1, 5 and 9.

```sh
cd tools/emu
.venv/bin/python place_unit_then_company.py --exe /path/to/game.exe --mutation-check
```