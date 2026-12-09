# A thiscall that stores ECX into one global

`FUN_004e0690` (region 0x4e0690..0x4e0696) is seven bytes: it writes ECX into `DAT_0x72ae24` and returns.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x4e0690` | `set_72ae24` | thiscall, no argument on the stack: `[DAT_0x72ae24] = ECX`, then `ret`. No frame, so EBP is untouched; EAX keeps whatever the caller had. XrefsTo lists three call sites, the three inside `FUN_0047cef0` (measured 2026-12-09) | `FUN_0047cef0` at 0x47cf17, 0x47cf28 and 0x47cf3c | no counterpart located; d2d writes its own globals inline |

## The disassembly

```asm
004e0690  mov    dword ptr [ds:0x72ae24],ecx   ; the store
004e0696  ret                                 ; pops only the caller's frame word; no ebp, no argument to clean
```

## Where it is called from

`FUN_0047cef0` reads the word at `[esi+0x124]`, calls `npc_speech_set` (`FUN_00514d60`) on that field, and then branches on
the same word's value:

```asm
0047cf37  mov    ecx,0x1        ; the word is 0
0047cf3c  call   FUN_004e0690   ; stores 1
0047cf26  xor    ecx,ecx        ; the word is 1
0047cf28  call   FUN_004e0690   ; stores 0
0047cf14  lea    ecx,[eax+0x1]  ; the word is 2
0047cf17  call   FUN_004e0690   ; stores that word plus one, so 3
```

Each of the three then reaches `FUN_0049d570` with ECX = 1 or 0. What that global means was not traced here: nothing in
this repo documents `DAT_0x72ae24`, and the two other instructions that touch it are `mov eax,[ds:0x72ae24]; ret` at
0x4e0680 (no callers) and a test against zero at 0x4e0650 inside an unlinked block.

## d2d

No counterpart found in the tree. The neighbouring sound-state helpers do have ported readers on the audio side, but this
store has no counterpart there.

## Oracle notes

- `tools/emu/set_72ae24.py` watches a span of 16 dwords that starts eight dwords before the target and ends after it, so a
  store that lands beside the global is visible rather than assumed away. Each case writes that span with a pattern that
  has no zero word in it, puts `0x13579BDF` at the target beforehand, then calls with ECX set by the case and EDX set to
  something different.
- The observations compare each dword of the span against the block the case installed, plus EAX (which the real
  function leaves alone) and ESP where the bare `ret` leaves it. Six mutants cover the store dropped, taken from EDX,
  landing one dword later, storing the value plus one, and each of two variants that set EAX; the run catches those six on
  seeds 1, 5 and 9.

```sh
cd tools/emu
.venv/bin/python set_72ae24.py --exe /path/to/game.exe --mutation-check
```