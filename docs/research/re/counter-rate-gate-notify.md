# FUN_00581510 — `counter_rate_gate_notify`

A fastcall handler on an object P passed in EDX (ECX unused). XrefsTo shows a data reference
at the pointer table 0x6e19b8 and no code call sites, which is why dispatch leaves no direct
caller. The object points at X = [P+0x14]; the byte counter sits at [X+4] and word 0 of X
holds a second record Y whose word +0x180 carries a rate. The handler steps that counter
against the constant the draw function `FUN_00552ab0` (return_2) hands back, so each draw is
deterministic and the body's arithmetic runs for real; `FUN_00552aa0` (game_value_180x2)
reads ([Y+0x180]*2) with no state.

## The disassembly (0x581510..0x581610)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x58151a / 0x58151d | `MOV EAX,[ESI+0x14]`, `MOV BL,[EAX+0x4]` | X = [P+0x14]; the counter byte cnt_old at [X+4] |
| 0x581521 / 0x581522 | `PUSH ESI`, `CALL FUN_00621b30` | the getter validates word 0 of P is 2 (abort id 0xe43 otherwise) and answers *X, so EDI = Y |
| 0x58152f / 0x58153b | `CALL FUN_00552ab0`, `CDQ; IDIV [EDI+0x180]` | A = trunc(cnt_old / rate), the draw being the constant 2 zero-extended into ECX |
| 0x581543 / 0x581559 | two `JL`s around a second identical draw | A >= 2 confirmed by the repeat: it lands on the 0xdc abort at 0x58155f |
| 0x58155f..0x581579 | push 0xdc → NOTED_AT / PRINT_FATAL / EXIT_HERE trio | the rate-gate death; A < 2 falls through to the store path instead |
| 0x581581 / 0x581586 | `ADD BL,0x1`, `MOV [EDX+0x4],BL` | cnt_new = (cnt_old + 1) & 0xff stored back as a byte at [X+4] |
| 0x581589 / 0x581591 | `CALL FUN_00552aa0`, `SUB EAX,[EBP-0x8]` | L = ([Y+0x180]*2) & 0xff; diff = L - cnt_old, signed |
| 0x581596 / 0x5815b2 | `JNS`, then a second draw, byte store, and `PUSH 0xe3` | diff < 0 stores that low byte over the counter at [X+4]; the retry read is identical, so rescue cannot fire on this branch — id 0xe3 follows the store |
| 0x5815be / 0x5815c3 | `CMP BL,AL`, `JA` tail | diff >= 0: a counter above L skips the entry call straight to the tail |
| 0x5815d0..0x5815e1 | `IDIV` by the drawn 2, then by trunc(L >> 1) taken from that quotient | only a nonzero remainder against (L >> 1) escapes to the tail |
| 0x5815f4 / 0x5815f8 | `SUB ECX,EAX`, `CALL FUN_00624690` | a clean multiple calls it first with P and the value 2 - trunc(cnt_new / rate) |
| 0x5815fd / 0x581603 | `PUSH ESI; CALL FUN_0064c040`, `OR [ESI+0xc4],0x1` | the tail: notify, then bit 0 lands in the flag word at [P+0xc4] |
| 0x581610 | `RET` | plain return |

## The oracle

`tools/emu/counter_rate_gate_notify.py` builds its own P -> X -> Y records per case and runs
the real code — the getter, both draw functions and the body's arithmetic included —
hooking only the two callees whose own bodies reach state we do not control: `FUN_00624690`
records its (P, value) pair and answers 1, `FUN_0064c040` records its pointer and answers 0.
The abort trio is hooked inertly; the exit thunk raises so a case can assert which id fired.
Modes cover a wrong marker (0xe43), the rate gate (0xdc), the negative-diff death after its
byte store (0xe3), the two tail-only shapes (counter above L; nonzero remainder) and the
multiple path with its gamedata value. Per case verify reads the counter byte, the poisoned
flag word and both callback logs back from memory. Mutants `marker_returns_zero`,
`counter_not_increased`, `flag_bit_not_set` and `notify_skipped` plant a swallowed marker
check, an unstepped counter, an untouched flag word and a skipped notify; each is caught at
the default count and at `--count 1`.

Harness note: the poison word for [P+0xc4] must have bit 0 clear, otherwise the tail's
`OR ...,0x1` is invisible and the flag mutant escapes.