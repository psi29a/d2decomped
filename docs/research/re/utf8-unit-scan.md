# FUN_006c72f0 — `utf8_unit_scan`

A cdecl walker (ret 0xc) over a text, shaped like the reader documented in tbl-strings.md
("The second UTF-8 reader", `FUN_006c7410`) but with its own quirks: XrefsTo for this address
turns up no references, so nothing dispatches to it. *taken receives the bytes walked;
the return value reports how the walk ended (see below).

## The disassembly (0x6c72f0..0x6c73ee)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x6c72f3 / 0x6c72fe | `MOV EAX,[EBP+0xc]`, `MOV EDX,[EBP+8]` | args: text, length, *taken; either null stores 0 through *taken and returns -1 (0x6c73dd) |
| 0x6c7313 / 0x6c7318 | `OR ECX,-1` vs `LEA ECX,[EDX+EAX]` | a length of 0x7fffffff sets the end to 0xFFFFFFFF instead of text+len |
| 0x6c7324 | `JAE` on cur vs end | an empty range returns -1 with *taken = 0 |
| 0x6c7330 / 0x6c7333 | `MOVSX ESI,[EDX]`, `MOVZX EDI,[ESI+0x6fcca0]` | c is sign-extended, so the class index wraps: high bytes land on fixed data below the table (unlike the reader's MOVZX form) |
| 0x6c733a / 0x6c7340 | `LEA ECX,[EDI+EDX]`, `JAE` | cur + k at or past the end stops with -1-k after storing where it stood |
| 0x6c7348 / 0x6c734d | `CMP EDI,5`, `JMP [EDI*4+0x6c73f4]` | class 0..5 dispatch; above 5 the sums are skipped with an out-of-range bias read and cur does not move |
| 0x6c735c..0x6c738b | five load-add pairs of `SHL ECX,6` | base-64 sums over sign-extended bytes cur..cur+k (k+1 reads; the jump-table entry positions where a class starts) |
| 0x6c7390 / 0x6c739d | `SUB ECX,[EDI*4+0x6fcc88]`, range checks | v = sum - bias[k]; one token when v <= 0xFFFF, two for 0x10000..0x10FFFF, one beyond |
| 0x6c73a2 / 0x6c73a4 | `TEST ECX,ECX`, `JE` | a 0 unit stops the walk after counting it; the stop returns the token count so far |
| 0x6c73b8 / 0x6c73bb | `CMP EDX,end`, `JB` | loop while below the end; at the end -1 is returned with *taken = bytes walked |

The two-token branch sits outside anything generated cases reach: ASCII units stay under
0x10000 and the reachable wrapped classes (only 0xF7 takes a nonzero one here) sum to values
that land beyond it.

## The oracle

`tools/emu/utf8_unit_scan.py` runs each case against the real code and compares the return
value and the stored word with a Python model that reads the class table and bias offsets live
from the same emulated memory, wrapped index included. Cases draw only from bytes whose
wrapped class stays within 0..5 (heads stay walkable), covering plain strings, NUL-unit
stops, 0xF7 heads with tails, sequences cut short by the end, whole-sequence tails and the
null-argument shapes. Mutants `zero_extend_lead`, `short_sum`, `no_zero_stop` and `taken_zero`
model a reader-style zero-extended index (safe high bytes such as 0xE0 take different classes
on that route), a one-digit-short sum, a dropped zero stop and an untouched taken store; each
is caught by a generated case where the mutant disagrees with the real run.

Note: the Ghidra Disasm script printed `MOV ECX,[EBP+0x10]` at 0x6c73dd where the raw bytes
(`8b 45 10`) and an execution trace show `MOV EAX,[EBP+0x10]`; capstone agrees with the bytes.