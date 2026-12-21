# FUN_00419790 — `sfile_request_queue`

The enqueue half of the Storm request queue: it takes a request description and
links a freshly allocated REQUEST node into the list whose head pair lives at
{0x708364, 0x708368}. storm-file.md (2026-11-16) lists this entry among the
scripted request-queue entries and traces its release half — `sfile_request_release`
(FUN_0041a020, names.tsv row 0041a020), traced 2026-12-14 at storm-file.md line
199 — which unlinks a request through the same arithmetic this page's null-allocation
repair walks: slot `~C` when C is signed-negative, else `record + C - [P+4]`, the
slot taking P and `[P+4]` taking C back. Here the head pair takes the place of
that link pair. The image facts were read with pefile on 2026-12-19: `[0x708364]`
holds 0x00708364 (self-pointing), `[0x708368]` holds zero, and the string at
0x7083f0 is `".?AUREQUEST@@"` — the `file` argument `storm_mem_alloc` (names.tsv
row 00413020) receives. `XrefsTo 0x419790` on 2026-12-19 lists four call sites:
three in FUN_00419c00 (0x419de6, 0x419e9c, 0x419ef5) and one in FUN_0041aad0
(0x41aec3); neither caller has a names.tsv row yet. The file object arrives in EDI
immediately before the call — `MOV EDI,ECX` at 0x419de4, `MOV EDI,EBX` at
0x41aec1 — and at 0x419de6 the thirteen pushes are `[0, 0, 1, 0, 0, 0, EBX, ESI,
[ESI+0xc], [ESI+0x3c], 0, 0, EDX]`: the function's sixth word (index 5) is the
caller's ESI, a stream record, which matches the dereference at +0x4c below.

## The disassembly (0x419790..0x4198c8)

| Address | Instruction | Role |
|---------|-------------|------|
| 0x419790..0x4197a2 | `PUSH EBP`/`MOV EBP,ESP`/`PUSH ESI`/`XOR ESI,ESI`; `CMP [EBP+0xc],ESI` and `CMP [EBP+0x14],ESI` with `JNZ` to 0x4197a4 | the gate test on words two and four; both zero falls through an `XOR EAX,EAX`, either nonzero jumps past it |
| 0x4197a4..0x4197b6 | `OR EAX,0xffffffff`; `CMP EAX,ESI`/`JNZ` to the body at 0x4197b9; closed path: `PUSH 0x57`/`CALL 0x41c340`/`XOR EAX,EAX`/epilogue/`RET 0x34` | a computed branch: the open gate marks EAX -1 and leaves it there for the body to overwrite; the closed gate hands the reporter error code 0x57 (measured `RET 0x4`: one popped word) and answers zero |
| 0x4197b9..0x4197cf | `PUSH 0x779068`/`CALL [0x6cc218]`; `PUSH 8`/`PUSH -0x2`/`PUSH 0x7083f0`/`PUSH 0x44`/`CALL 0x413020` | EnterCriticalSection on the global, then storm_mem_alloc(0x44, ".?AUREQUEST@@", -2, 8) — measured `RET 0x10`, four argument words |
| 0x4197d4..0x4197e6 | `CMP EAX,ESI`/`JZ`; an answer zeroes `[EAX]` and `[EAX+4]` and sets `ESI=EAX`; the null sets `EAX=0x708364` | the allocation decides which node ESI carries |
| 0x4197e7..0x41980f | `PUSH EBX`; `T=[EAX]`; `C=[EAX+4]`; slot `~C` when C is signed-negative else `C+(EAX-[T+4])`; `[slot]=T`; `[T+4]=C`; both pseudo-node words cleared | the repair, reached on a null allocation only — an answer zeroed `[N]`, so `T=0` jumps past it; there EAX is still 0x708364, so C reads the HEAD_TWO word and EAX stands in for the record pointer of the release formula |
| 0x419816..0x419827 | `ECX=[0x708364]`; `[EAX]=ECX`; `EDX=[ECX+4]`; `[EAX+4]=EDX`; `[ECX+4]=ESI`; `[0x708364]=EAX` | the relink: the node takes the old head value as its prev and `[[old head]+4]` as its next, the old head's link word takes the node, 0x708364 becomes the node. On the null path ECX is 0 here, so absolute address four is read into HEAD_TWO, zeroed by the null ESI, and the immediate store puts 0x708364 back as the head |
| 0x41982c..0x41984f | `[ESI+8]←[EBP+0x2c]`; `[ESI+0xc]←EDI`; `[ESI+0x10]←[EBP+8]`; `CMP [EDI+0x110],-0x1` with `POP EBX` between the compare and the jump; on -1: `EAX=(EAX>>1)+[[EDI+0x118]]`; `[ESI+0x14]=EAX` | field stores through ESI, then the one adjust: word one shifts down one bit and adds the table word when the file object's handle word reads -1; EBX is preserved by the push/pop pair on both outcomes |
| 0x419852..0x419896 | `CALL [0x6cc260]` (GetTickCount); `ADD EAX,[EBP+0x24]`; `[ESI+0x18]=EAX`; then `[ESI+0x24]←[EBP+0x10]`, `[ESI+0x1c]←[EBP+0x28]`, `[ESI+0x20]←[EBP+0xc]`, `[ESI+0x34]←[EBP+0x20]`, `[ESI+0x28]←[EBP+0x14]`, `[ESI+0x2c]←[EBP+0x18]`, `[ESI+0x40]←[EBP+0x38]`, `[ESI+0x30]←[EBP+0x1c]`, `[ESI+0x38]←[EBP+0x30]` | the tick plus word eight lands at node+0x18; nine more words land at their offsets — node+0x3c is left alone by the function |
| 0x419899..0x4198a6 | `ADD [EDI+0x144],1`; `TEST EAX,EAX`/`JZ`; `ADD [word6+0x4c],1` | the counters: inside the body the file object's count goes up whichever way the allocation went; a nonzero sixth word (the stream record) takes +1 at its own +0x4c |
| 0x4198a6..0x4198c8 | `PUSH 0x779068`/`CALL [0x6cc214]`; `CMP [EBP+0x34],0`, else `EDX=[0x779054]`/`PUSH EDX`/`CALL [0x6cc130]` (SetEvent); `MOV EAX,ESI`/`POP ESI`/`POP EBP`/`RET 0x34` | LeaveCS, then SetEvent on the handle global when word twelve is set; the answer returned in EAX is the stored ESI — the node or zero — and the pop restores whatever ESI arrived with |

Three facts pin the model. First, the gate is a computed branch: both sides set
EAX explicitly (zero for the closed path, -1 for the open one), so neither
outcome depends on the incoming register value and the reporter receives its
0x57 code as a pushed word — a model that runs the body over a closed gate, or
reports another code, fails in the log at once. Second, the null-allocation path
carries EAX = 0x708364 through the repair and the relink: C is read from
`[pseudo+4]`, which is the HEAD_TWO word rather than a node field, the pair clear
zeroes both head words, and the relink then runs with ECX = 0 — absolute address
four feeds HEAD_TWO and takes the null ESI back, while the immediate store at
0x419827 reinstates 0x708364 as the head. The returned `MOV EAX,ESI` is zero on
that path and each field store lands through a null ESI at an absolute address.
Third, the callee stack accounting was measured for this page: storm_mem_alloc
pops its four words (`RET 0x10`) and the reporter pops its one (`RET 0x4`), so
the hooks pin those exact counts — with any other pop count the body's later
stack reads come from the wrong slots — while `PUSH ESI`/`POP ESI` bracket both
outcomes, leaving final ESI equal to what arrived.

## The oracle

`tools/emu/sfile_request_queue.py` replays the function under Unicorn with
storm_mem_alloc hooked at four words (returning a scripted node or zero and
logging its four arguments) and the reporter hooked at one word (logging the
error code). The four imports run as slot replacements: EnterCS, LeaveCS and
SetEvent answer `(value, 1)` — stdcall, popping their pushed word — and
GetTickCount answers `(tick, 0)`. A page is mapped at absolute zero so the
failure path's writes land somewhere visible; its words carry a per-address
pattern that makes the HEAD_TWO hand-off from absolute four readable. The head
pair is planted in three shapes: the self-pointing empty list from the image, a
negative-slot pair whose HEAD_TWO is `~target` so the repair's slot formula
resolves onto a planted target word, and a positive-slot pair whose first-node
link encodes `POS_C + 0x708364 - target` for the same resolution through the
other branch. The event handle global is planted per run with a sentinel value.

Twelve fixed cases cover both gate outcomes, the three head shapes over an
allocation answer or null, the -1 handle adjust with a high-bit word one,
high-bit values across the words and the tick, and the stream count; random
draws extend to the default count of 60. Each case compares the call log (the
ENTER/ALLOC/TICK/LEAVE entries with their arguments and the EVENT entry with its
handle), state probes over the node block — including the untouched +0x3c word —
the old head's words, the slot target, the head pair, both counters, the low-page
hand-off and the registers (EAX the answer, EBX a canary, ESI the incoming
sentinel, EDI the file object), plus final ESP against BASE. Sixteen planted
model defects are each caught by that run at the default count and at `--count 1`
(2026-12-19): the body over a closed gate, the silent closed gate, the wrong
report code, the null answer stored as a success, the repair slot left unwritten,
the missing restore, the prev sourced from HEAD_TWO, the old head's next word not
updated, the new head not installed, the dropped tick addend, the inverted adjust
condition, the arithmetic shift, the skipped event, the wrong event handle and
the two skipped counters.