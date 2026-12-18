# FUN_0051755c — `list_slot_insert`

The insertion step of the archive list library (archive-list.md). ECX is the
container L and three stack words follow (RET 0xc): w1 = `[ebp+8]`, w2 =
`[ebp+c]`, w3 = `[ebp+10]`. XrefsTo on 2026-12-17 lists one caller, node_create
FUN_00517669 at 0x5176a7, which pushes the zeroed block it just allocated from
storm_mem_alloc as w1, its own a1 as w2 and 0 as w3 — so through that path w3
stays zero and the slot starts empty (frontier-ring.md:296). The library's other
rows carry the three callees: list_node_ptr FUN_0051752f (the slot lookup),
list_remove FUN_005174e2 (node_drain's remover, a plain RET thiscall) and list_pos
FUN_005174c0 (archive-list.md:29).

## The disassembly (0x51755c..0x5175ca)

| Address   | Instruction                          | Reading                                                |
|-----------|--------------------------------------|--------------------------------------------------------|
| 0x517562  | `PUSH [EBP+8]; CALL 0x51752f`        | list_node_ptr(L, w1): ESI = the slot for w1            |
| 0x51756e  | `CMP [ESI],0; JZ`                    | an occupied slot is unlinked: list_remove(ESI) at 0x517575 |
| 0x51757a  | `CMP [EBP+0x10],0; JZ local`         | w3 zero targets L itself; otherwise list_node_ptr(L, w3) answers EDI |
| 0x51758e  | `LEA EDI,[EBX+4]`                    | the w3 = 0 target: the container's own second word     |
| 0x517591  | `MOV EAX,[EBP+0xc]; DEC; JZ single`  | w2 == 1 takes the single link, any other value the splice |
| 0x517597  | splice                               | A = [EDI]; `[ESI] = A`, `[ESI+4] = [A+4]`, `[A+4] = w1`, `[EDI] = ESI` |
| 0x5175ab  | single                               | `[ESI] = EDI`, `[ESI+4] = [EDI+4]`, then list_pos(EDI, [L]) with the pushed container word; its answer takes the old slot (`[answer] = ESI`) and `[EDI+4] = w1` (re-read from its stack word) |
| 0x5175c8  | `RET 0xc`                            | EBX, ESI and EDI come back as they went in |

The final EAX is A on the splice path — the register the target read at 0x517597
leaves behind — and w1 on the single path, reloaded at 0x5175be.

## The oracle

`tools/emu/list_slot_insert.py` plants the container, the slot block, the target,
the node A's word points through and a stale list_pos answer into emu memory; the
three callees are hooked — list_node_ptr answers the planted pointers in call
order, list_remove is logged side-effect free, list_pos answers the planted
pointer. Six fixed cases cover the splice with a remote target, the single link
into L itself, the splice through w3 = 0, the single link with a remote target, a
negative w2 and a zeroed word set; random padding brings the total to 60. The
comparison is the ordered log, EAX, ESP after `RET 0xc`, EBX/ESI/EDI as sent, and
the words each path writes: the slot's two dwords, A+4, the target's word (the
replacement, or the backlink store on the single path). Six planted defects — an
inverted occupancy gate, an inverted branch test, the slot replacement dropped, the
backlink store dropped, the w1 word written as w2 and EAX answering the last hook
instead of the reload — each diverge on a fixed case; caught at the default count
and at `--count 1`. No counterpart in d2d: the archive list is not ported.
