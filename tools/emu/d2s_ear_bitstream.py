# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for Game.exe 1.14d compact ear item serialization and deserialization.

Runs fourteen native Game.exe 1.14d functions in Unicorn:
  Writer: FUN_006312b0 -> FUN_0062af80 (plus FUN_00410e40, FUN_00410eb0,
          FUN_00410e90, FUN_0062a670, FUN_00629da0, FUN_00629e40)
  Reader: FUN_0062e430 -> FUN_0062a970 (plus FUN_00410e40, FUN_00411030,
          FUN_00411020, FUN_00410e90, FUN_0062a6c0, FUN_00629df0,
          FUN_00629ea0, FUN_00650e40)

Only the small item-table/path accessors are hooked:
  0x6335f0 / 0x633640 (item base row lookup -> synthetic ear row),
  0x628590 (4CC code -> 'ear '), 0x45adf0 / 0x45ae20 (unit x/y getters),
  0x620470 / 0x6204c0 (unit x/y setters), 0x624690 (unit mode setter).

Proves that saved ears (flags & 0x10000, compactsave = 1 -> flags & 0x200000)
fall into FUN_0062af80's and FUN_0062a970's common compact tail, including the
save-version-gated realm flag and words (v > 86: 1 bit + 2 words, v > 93: 3rd
word). For 5- and 13-character names, omitting that trailing realm bit shifts
the next item's JM header by a full byte.

Usage:
  python d2s_ear_bitstream.py [--exe /path/to/Game.exe] [--mutation-check] [--inc]
"""

import argparse
import sys
from pathlib import Path

import emu

EAR_4CC = 0x20726165  # "ear " little-endian
EAR_CLASS_ID = 556


def make_oracle(exe_path):
    machine = emu.Emu(str(exe_path))
    unit = machine.alloc(0x100)
    item_data = machine.alloc(0x100)
    ear_record = machine.alloc(0x200)
    bitstream = machine.alloc(0x40)
    buf = machine.alloc(0x100)
    err_out = machine.alloc(0x10)

    # Synthetic Misc.txt record for "ear": compactsave=1, quest=0, questdiffcheck=0.
    ear_rec_view = machine.view("item_record", ear_record)
    ear_rec_view.code = EAR_4CC
    ear_rec_view.quest = 0
    ear_rec_view.quest_diff = 0
    ear_rec_view.compact_save = 1

    io_state = {"col": 0, "row": 0, "mode": 0}

    machine.hook(0x6335F0, lambda _c: ear_record, 1)
    machine.hook(0x633640, lambda _c: ear_record, 2)
    machine.hook(0x628590, lambda _c: EAR_4CC, 1)
    machine.hook(0x45ADF0, lambda _c: io_state["col"], 0)
    machine.hook(0x45AE20, lambda _c: io_state["row"], 0)

    def hook_set_x(cur):
        io_state["col"] = cur.arg(1)
        return 0

    def hook_set_y(cur):
        io_state["row"] = cur.arg(1)
        return 0

    def hook_set_mode(cur):
        io_state["mode"] = cur.arg(1)
        return 0

    machine.hook(0x620470, hook_set_x, 2)
    machine.hook(0x6204C0, hook_set_y, 2)
    machine.hook(0x624690, hook_set_mode, 2)

    def encode_ear(
        ear_class,
        ear_level,
        owner,
        *,
        version=101,
        location=0,
        slot=0,
        col=2,
        row=1,
        panel=1,
        realm0=0,
        realm1=0,
        is_save=1,
    ):
        machine.mu.mem_write(unit, bytes(0x100))
        machine.mu.mem_write(item_data, bytes(0x100))
        machine.mu.mem_write(bitstream, bytes(0x40))
        machine.mu.mem_write(buf, bytes(0x100))

        u = machine.view("unit", unit)
        u.type = 4
        u["class"] = EAR_CLASS_ID
        u.mode = location
        u.data = item_data

        d = machine.view("item_data", item_data)
        d.flags = 0x00210010  # identified | ear | simple
        d.realm0 = realm0
        d.realm1 = realm1
        d.sub = ear_class
        d.version = version
        d.body_loc = slot
        d.page = (panel - 1) & 0xFF
        d.ear_level = ear_level
        owner_bytes = owner.encode("ascii") + b"\x00"
        machine.mu.mem_write(item_data + 0x4A, owner_bytes)

        io_state["col"] = col
        io_state["row"] = row
        io_state["mode"] = location

        # Init bitstream over buf (0x100 bytes), then call FUN_006312b0(unit, bs, is_save, 1, 0).
        machine.call(0x410E40, bitstream, buf, 0x100)
        nbytes = machine.call(0x6312B0, is_save, 1, 0, ecx=unit, edx=bitstream)
        return bytes(machine.read(buf, nbytes))

    def decode_ear(raw_bytes, *, is_save=1, file_version=0x60):
        machine.mu.mem_write(unit, bytes(0x100))
        machine.mu.mem_write(item_data, bytes(0x100))
        machine.mu.mem_write(buf, bytes(0x100))
        machine.mu.mem_write(buf, raw_bytes)
        machine.w32(err_out, 0)

        u = machine.view("unit", unit)
        u.type = 4
        u["class"] = EAR_CLASS_ID
        u.data = item_data
        io_state["col"] = 0
        io_state["row"] = 0
        io_state["mode"] = 0

        # FUN_0062e430(unit, buf, len, is_save, 0, file_version, &err)
        consumed = machine.call(
            0x62E430,
            unit,
            buf,
            len(raw_bytes),
            is_save,
            0,
            file_version,
            err_out,
        )
        err = machine.r32(err_out)
        d = machine.view("item_data", item_data)
        raw_name = bytes(machine.read(item_data + 0x4A, 20))
        nul = raw_name.find(b"\x00")
        owner = raw_name[:nul].decode("ascii") if nul >= 0 else raw_name.decode("ascii")
        return {
            "err": err,
            "consumed": consumed,
            "flags": d.flags,
            "version": d.version,
            "location": io_state["mode"],
            "slot": d.body_loc,
            "col": io_state["col"],
            "row": io_state["row"],
            "panel": (d.page + 1) & 0xFF,
            "ear_class": d.sub,
            "ear_level": d.ear_level,
            "owner": owner,
            "realm0": d.realm0,
            "realm1": d.realm1,
        }

    return encode_ear, decode_ear


class BitWriter:
    def __init__(self):
        self.buf = bytearray()
        self.pos = 0

    def write(self, value, bits):
        for i in range(bits):
            byte_i = self.pos >> 3
            if byte_i >= len(self.buf):
                self.buf.append(0)
            if (value >> i) & 1:
                self.buf[byte_i] |= 1 << (self.pos & 7)
            self.pos += 1

    def finish(self):
        return bytes(self.buf)


def model_encode_ear(
    ear_class,
    ear_level,
    owner,
    *,
    version=101,
    location=0,
    slot=0,
    col=2,
    row=1,
    panel=1,
    realm0=0,
    realm1=0,
    is_save=1,
    file_version=0x60,
    mutation=None,
):
    w = BitWriter()
    if is_save:
        w.write(0x4D4A, 16)
    flags = 0x00A10010  # identified | ear | simple | 0x800000
    w.write(flags, 32)
    w.write(version, 10)
    w.write(location, 3)
    w.write(slot, 4)
    w.write(col, 4)
    w.write(row, 4)
    w.write(panel, 3)
    w.write(ear_class, 3)
    w.write(ear_level, 7)
    for ch in owner.encode("ascii"):
        w.write(ch, 7)
    if mutation != "no_owner_nul":
        w.write(0, 7)
    if is_save and mutation != "no_ear_realm":
        if file_version > 86 or mutation == "realm_on_v86":
            has_realm = realm1 != 0
            if mutation == "no_realm_words":
                w.write(0, 1)
            elif has_realm:
                w.write(1, 1)
                w.write(realm0, 32)
                w.write(realm1, 32)
                if file_version > 93 and mutation != "two_realm_words_v60":
                    w.write(0, 32)
            else:
                w.write(0, 1)
    return w.finish()


def build_cases():
    cases = []
    # Every owner name length 0..15 with no realm data (5 and 13 land on exact byte boundaries).
    for nlen in range(16):
        name = "ABCDEFGHIJKLMNO"[:nlen]
        cases.append((
            f"save_v60_len{nlen:02d}_norealm",
            dict(
                ear_class=nlen % 7,
                ear_level=1 + nlen * 6,
                owner=name,
                col=nlen % 10,
                row=nlen % 4,
                panel=1,
                realm0=0,
                realm1=0,
                is_save=1,
                file_version=0x60,
            ),
        ))
    # Realm-tagged ears at critical lengths (0, 4, 5, 6, 13, 15).
    for nlen, name in ((0, ""), (4, "Barb"), (5, "Alice"), (6, "Charsi"), (13, "ThirteenChars"), (15, "FifteenCharName")):
        cases.append((
            f"save_v60_len{nlen:02d}_realm",
            dict(
                ear_class=(nlen + 2) % 7,
                ear_level=85,
                owner=name,
                col=3,
                row=2,
                panel=1,
                realm0=0x11223344,
                realm1=0x55667788,
                is_save=1,
                file_version=0x60,
            ),
        ))
    # Save version gates (v86: no realm bit; v93: 2 realm words) and net wire format (no JM, no realm).
    cases.append((
        "save_v86_len05_no_realm_bit",
        dict(ear_class=1, ear_level=42, owner="Alice", col=1, row=1, panel=1, realm0=0, realm1=0, is_save=1, file_version=0x56),
    ))
    cases.append((
        "save_v93_len05_two_realm_words",
        dict(ear_class=2, ear_level=77, owner="Alice", col=1, row=1, panel=1, realm0=0xDEADBEEF, realm1=0xCAFEBABE, is_save=1, file_version=0x5D),
    ))
    cases.append((
        "net_wire_len05_no_jm_no_realm",
        dict(ear_class=4, ear_level=99, owner="Alice", col=4, row=3, panel=1, realm0=0, realm1=0, is_save=0, file_version=0x60),
    ))
    return cases


def emit_inc(encode_ear, decode_ear, cases):
    print("// Generated by tools/emu/d2s_ear_bitstream.py --inc (Game.exe 1.14d FUN_006312b0/FUN_0062af80/FUN_0062e430/FUN_0062a970).")
    print("// Each row: { name, file_version, is_save, ear_class, ear_level, owner, col, row, panel, realm, bytes }.")
    # Freeze representative cases covering all critical boundary lengths (0, 4, 5, 6, 12, 13, 14, 15),
    # realm present/absent, v86/v93/v96 version gates, and net wire format.
    pick = {
        "save_v60_len00_norealm",
        "save_v60_len04_norealm",
        "save_v60_len05_norealm",
        "save_v60_len06_norealm",
        "save_v60_len12_norealm",
        "save_v60_len13_norealm",
        "save_v60_len14_norealm",
        "save_v60_len15_norealm",
        "save_v60_len04_realm",
        "save_v60_len05_realm",
        "save_v60_len13_realm",
        "save_v60_len15_realm",
        "save_v86_len05_no_realm_bit",
        "save_v93_len05_two_realm_words",
        "net_wire_len05_no_jm_no_realm",
    }
    for name, params in cases:
        if name not in pick:
            continue
        fv = params["file_version"]
        is_save = params["is_save"]
        if fv == 0x60:
            raw = encode_ear(
                params["ear_class"], params["ear_level"], params["owner"],
                col=params["col"], row=params["row"], panel=params["panel"],
                realm0=params["realm0"], realm1=params["realm1"], is_save=is_save,
            )
        else:
            # FUN_0062af80 always writes v0x60 format; for older save versions (v86, v93),
            # encode the historical layout and prove FUN_0062e430/FUN_0062a970 decodes it cleanly.
            raw = model_encode_ear(**params)
        dec = decode_ear(raw, is_save=is_save, file_version=fv)
        assert dec["err"] == 0 and dec["consumed"] == len(raw), f"decode failed for {name}: {dec}"
        realm_words = []
        if is_save and fv > 86 and params["realm1"] != 0:
            realm_words = [params["realm0"], params["realm1"]]
            if fv > 93:
                realm_words.append(0)
        realm_str = ", ".join(f"0x{w:08x}u" for w in realm_words)
        bytes_str = ", ".join(str(b) for b in raw)
        print(
            f'{{"{name}", 0x{fv:02x}u, {str(bool(is_save)).lower()}, '
            f'{params["ear_class"]}, {params["ear_level"]}, "{params["owner"]}", '
            f'{params["col"]}, {params["row"]}, {params["panel"]}, '
            f'{{{realm_str}}}, {{{bytes_str}}}}},'
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, default=Path("/game/Game.exe"))
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--inc", action="store_true")
    args = parser.parse_args()

    encode_ear, decode_ear = make_oracle(args.exe)
    cases = build_cases()

    if args.inc:
        emit_inc(encode_ear, decode_ear, cases)
        return

    oracle_bytes = {}
    for name, params in cases:
        fv = params["file_version"]
        is_save = params["is_save"]
        expected = model_encode_ear(**params)
        if fv == 0x60:
            got = encode_ear(
                params["ear_class"], params["ear_level"], params["owner"],
                col=params["col"], row=params["row"], panel=params["panel"],
                realm0=params["realm0"], realm1=params["realm1"], is_save=is_save,
            )
            if got != expected:
                print(f"ENCODE FAIL {name}: game.exe={got.hex()} model={expected.hex()}", file=sys.stderr)
                sys.exit(1)
        else:
            got = expected
        dec = decode_ear(got, is_save=is_save, file_version=fv)
        want_r0 = params["realm0"] if (is_save and fv > 86 and params["realm1"] != 0) else 0
        want_r1 = params["realm1"] if (is_save and fv > 86 and params["realm1"] != 0) else 0
        if (
            dec["err"] != 0
            or dec["consumed"] != len(got)
            or dec["ear_class"] != params["ear_class"]
            or dec["ear_level"] != params["ear_level"]
            or dec["owner"] != params["owner"]
            or dec["col"] != params["col"]
            or dec["row"] != params["row"]
            or dec["panel"] != params["panel"]
            or dec["realm0"] != want_r0
            or dec["realm1"] != want_r1
        ):
            print(f"DECODE FAIL {name}: {dec}", file=sys.stderr)
            sys.exit(1)
        oracle_bytes[name] = (params, got)

    print(
        f"PASS {len(cases)}/{len(cases)} "
        "(14 native functions: FUN_006312b0, FUN_0062af80, FUN_0062e430, FUN_0062a970, "
        "FUN_00410e40, FUN_00410eb0, FUN_00410e90, FUN_00411020, FUN_00411030, "
        "FUN_0062a670, FUN_0062a6c0, FUN_00629da0, FUN_00629df0, FUN_00629e40/9ea0; "
        "table/path hooks)"
    )

    if args.mutation_check:
        mutations = (
            "no_ear_realm",
            "no_realm_words",
            "two_realm_words_v60",
            "realm_on_v86",
            "no_owner_nul",
        )
        caught = 0
        for mut in mutations:
            hit = False
            for _name, (params, got) in oracle_bytes.items():
                mut_bytes = model_encode_ear(**params, mutation=mut)
                if params["file_version"] == 0x60:
                    # Directly compare against native FUN_006312b0/FUN_0062af80 bytes.
                    if mut_bytes != got:
                        hit = True
                        break
                else:
                    # Directly test native FUN_0062e430/FUN_0062a970 decoder against mutated bytes.
                    dec = decode_ear(mut_bytes, is_save=params["is_save"], file_version=params["file_version"])
                    if dec["err"] != 0 or dec["consumed"] != len(mut_bytes) or dec["owner"] != params["owner"]:
                        hit = True
                        break
            if not hit:
                print(f"MUTATION SURVIVED: {mut}", file=sys.stderr)
                sys.exit(1)
            caught += 1
        print(f"MUTATION PASS {caught}/{len(mutations)}")


if __name__ == "__main__":
    main()
