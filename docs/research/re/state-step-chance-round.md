# One LCG state step at the record's +0xc, and a twenty-one-in-a-hundred roll into the chest round

`FUN_00586680` (region 0x586680..0x5866bf, 64 bytes) is a fastcall over one record in ECX. It advances the sixty-four
bit LCG seed the record points at and, when the new low word falls in the first twenty-one residues (0 through 20) of a hundred, it
tail-jumps into the chest treasure round; otherwise it answers zero.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x586680` | `state_step_chance_round` | Fastcall (record in ECX), plain `ret`. Reads the seed block at `[[ecx+0xc]]` (low word +0, high word +4): `new = state * 0x6AC690C5 + state_hi` as a 64-bit sum, stores the high word to +4 and the low to +0; when `(new_low % 100) <= 20` it tail-jumps `FUN_00585b90` (record in ECX, EDX = 0) — the chest treasure round of objects.md:370 — else returns 0. The seed advances on both branches. XrefsTo: none; an absolute-dword scan of the initialized sections found none either (measured 2026-12-09) | no reference located |

## The disassembly

```asm
00586680  push ebx / push esi / push edi
00586683  mov    edi,[ecx+0xc]          ; the seed block pointer, the same field FUN_005869f0 reads
00586686  mov    eax,[edi]              ; seed low
00586688  mov    edx,0x6ac690c5         ; the LCG multiplier (objects' seeds use the same one)
0058668d  mul    edx                    ; edx:eax = product
0058668f  mov    esi,eax                ; product low
00586691  mov    eax,[edi+0x4]          ; seed high, added in as the step's addend
00586694  xor    ebx,ebx
00586696  add    esi,eax                ; new low = product low + addend ...
00586698  adc    edx,ebx                ; ... carry into the high: new high = product high + carry
0058669a  mov    [edi+0x4],edx          ; the state is stored before the gate either way
0058669d  mov    eax,0x51eb851f         ; reciprocal of 100 ...
005866a2  mul    esi
005866a4  shr    edx,0x5                ; ... (new_low // 100), checked against floor(x/100) on a wide sample
005866a7  imul   edx,edx,0x64           ; times 100: the largest multiple of 100 under new_low
005866aa  mov    [edi],esi              ; and the low word lands at +0
005866ac  sub    esi,edx                ; what is left is new_low % 100
005866af  cmp    esi,0x14 / ja skip     ; unsigned: twenty or less passes
005866b6  xor    edx,edx                ; the flag word the round takes (objects.md: "with EDX 0, nothing forced")
005866b8  jmp    FUN_00585b90           ; a tail jump: the round's answer is this function's answer
skip:
005866bd  xor    eax,eax / ret          ; zero otherwise
```

## What belongs to it

- The record layout matches `FUN_005869f0`, the trapped-soul operate function (objects.md:410ff): that one reads its
  seed block from param +0xc too, performs the same step, and gates on `new_low % 100 < 90` before calling the same
  round, then sets mode 5 when the round dropped something. This handler gates at 20 or less, sets no mode and queues
  nothing; whether it ever served an operate function slot is not established — no reference to it exists anywhere in
  the binary.
- `FUN_00585b90` (objects.md:370) picks a chest treasure class table by difficulty, act and area level, and with EDX
  zero nothing is forced. Its own prologue takes no stack argument, which is why the tail jump can carry only the two
  registers.
- The step's addend is the seed's own high word: the update `state*M + state_hi` is what objects.md's "seed" section
  describes for the game-wide object seed, drawn here from a per-record block instead of game +0x10f0.

## Oracle

`tools/emu/state_step_chance_round.py` hooks the round and checks the event log (its ECX and the zeroed EDX), the
returned value on both branches, and both words of the seed block afterwards, so a missing addend or store shows.
The model computes the step in plain integers and `new_low % 100`; fixed cases sit at residues 0, 19, 20, 21, 40, 55
and 99 around the gate (55 separates a mod-35 reading from this function's mod-100), plus a step whose low addend
carries into the high word. Six mutants — gate inverted, threshold 21, gate on the mod-35 residue, addend dropped,
high word not stored, round skipped — are each caught at the default count and at `--count 1`.