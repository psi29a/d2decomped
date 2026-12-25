#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The pad's Attack (RT) on what the field offers besides monsters (Steam Deck playtest 2026-10-21).

Usage: pad_use_d2d.py <path-to-d2d>

A headless d2d with a synthetic save and devctl's virtual pad: RT takes a
town portal cast in the Blood Moor back to camp, RT opens the camp's
waypoint, the d-pad steps its rows from the first (the cursor lands
there) and A travels to the Cold Plains. Skips without the MPQs.
"""
import atexit, math, os, struct, subprocess, sys, tempfile, time

import devctl_client

d2d = sys.argv[1]
identify_ux = "--identify-ux" in sys.argv[2:]
keyboard_ux = "--keyboard-ux" in sys.argv[2:]
seed_ux = "--seed-ux" in sys.argv[2:]
portal_ux = "--portal-ux" in sys.argv[2:]
controller_ux = "--controller-ux" in sys.argv[2:]
touch_ux = "--touch-ux" in sys.argv[2:]
corpse_ux = "--corpse-ux" in sys.argv[2:]
menus_ux = "--menus-ux" in sys.argv[2:]
skill_buttons = "--skill-buttons" in sys.argv[2:] or controller_ux or portal_ux or menus_ux
data = os.environ.get("D2_MPQ_DIR") or os.path.expanduser("~/Workspace/private/diablo2")
if not os.path.exists(os.path.join(data, "d2data.mpq")):
    print(f"SKIP: {data}/d2data.mpq not found")
    sys.exit(77)   # ctest's SKIP_RETURN_CODE (tests/CMakeLists.txt)

if (skill_buttons or seed_ux or keyboard_ux or identify_ux) and not os.path.isfile(os.environ.get("D2_PATCH_INSTALLER", "")):
    print("SKIP: skill-button check needs D2_PATCH_INSTALLER (1.14d)")
    sys.exit(77)

home = tempfile.mkdtemp(prefix="d2d_pad_use_")
user, env = devctl_client.isolated(home)   # the user dir d2d uses, on every OS
saves = os.path.join(user, "save")
os.makedirs(saves)
for index, name in enumerate(["Alpha", "Bravo", "Charlie"] if menus_ux else ["Alpha"]):   # expansion softcore, newest first: Alpha
    b = bytearray(0x2FD)
    struct.pack_into("<III", b, 0, 0xAA55AA55, 96, len(b))
    devctl_client.tag_sections(b)
    b[0x14:0x14 + len(name)] = name.encode()
    b[0x24], b[0x28], b[0x2B] = 0x20, (3 if controller_ux else 2 if corpse_ux else 1), 10
    struct.pack_into("<I", b, 0x30, 1_000_000 - index)   # last played
    with open(os.path.join(saves, name + ".d2s"), "wb") as f:
        f.write(b)
    stamp = 2_000_000_000 - index * 60     # char select lists newest file time first (FUN_00438ad0)
    os.utime(os.path.join(saves, name + ".d2s"), (stamp, stamp))
patch = os.environ.get("D2_PATCH_INSTALLER")
with open(os.path.join(user, "d2d.cfg"), "w") as f:
    if patch and os.path.exists(patch):
        f.write(f"patch = {patch}\n")
    if skill_buttons:
        f.write("pad_skill_buttons = 1\n")
    if controller_ux:
        f.write("pad_skill_right = left_shoulder\npad_skill_left = right_shoulder\n")
    if touch_ux:
        f.write("touch_controls = 1\n")

if portal_ux:
    with open(os.path.join(saves, "Alpha.padskills"), "w") as f:
        f.write("main 220\ns0 0\n")

sock_path = os.path.join(tempfile.gettempdir(), f"d2d_pad_use_{os.getpid()}.sock")
proc = subprocess.Popen([d2d, "--headless", *([] if portal_ux or seed_ux or keyboard_ux or menus_ux else ["--no-save"]), "--seed", "3", "--data", data, "--devctl", sock_path, "--start-screen", "charselect"],
                        env=env)
atexit.register(lambda: proc.poll() is None and proc.kill())

def cmd(line):
    with devctl_client.connect(sock_path, 10) as s:
        s.sendall((line + "\n").encode())
        out = ""
        while not out.endswith("\n") or not out.rsplit("\n", 2)[-2].startswith(("ok", "err")):
            chunk = s.recv(65536)
            assert chunk, f"{line!r}: connection closed after {out!r}"
            out += chunk.decode()
    assert not out.rsplit("\n", 2)[-2].startswith("err"), f"{line!r} -> {out!r}"
    return out

def frames(n):
    frame = lambda: int(cmd("info").split("frame=")[1].split()[0])
    want, deadline = frame() + n, time.time() + 20 + n / 10
    while frame() < want:
        assert time.time() < deadline, f"stuck waiting for frame {want}"
        time.sleep(0.005)

def players():
    rows = [line.split("\t") for line in cmd("debug players").splitlines() if "\t" in line]
    return {row[1]: (float(row[2]), float(row[3]), int(row[4])) for row in rows}
def modes():
    return {row.split("\t")[1]: int(row.split("\t")[5]) for row in cmd("debug players").splitlines() if "\t" in row}
def ghosts():
    return {row.split("\t")[1]: row.split("\t")[6] == "1" for row in cmd("debug players").splitlines() if "\t" in row}
def ids():
    return {row.split("\t")[1]: int(row.split("\t")[0]) for row in cmd("debug players").splitlines() if "\t" in row}

def walk(pad, frames_held=40):
    cmd(f"pad {pad} axis leftx 1"); frames(frames_held)
    cmd(f"pad {pad} axis leftx 0"); frames(10)

for _ in range(400):
    if os.path.exists(sock_path):
        break
    assert proc.poll() is None, "d2d exited during startup"
    time.sleep(0.1)
frames(1)
cmd("pad 0 plug"); frames(5)
if not menus_ux:
    cmd("key Return"); frames(40)

def press(button):
    cmd(f"pad 0 {button} down"); frames(3)
    cmd(f"pad 0 {button} up"); frames(3)
def mouse_to(pixel_x, pixel_y):
    """The mouse there. Moving it doesn't take the screen from a pad; a key (F13, bound to nothing) does."""
    cmd("key F13"); frames(2)
    cmd(f"move {pixel_x} {pixel_y}")
def level():
    return int(cmd("debug level").split()[1])
def game_clock():
    """The session's game clock in ms, or None before d2d answers."""
    try:
        return int(state()["clock"])
    except (OSError, KeyError, ValueError):
        return None
def game_deadline(seconds):
    """Expired after `seconds` of the game's clock (it slows when the machine can't keep up: game time is
    the World's ticks), or ten times that of wall time, so a stopped game still fails; before d2d
    answers, after `seconds` of wall time."""
    began, start = time.time(), [game_clock()]

    def expired():
        now = game_clock()
        if start[0] is None:
            start[0] = now
        if start[0] is None or now is None:
            return time.time() - began >= seconds
        return now - start[0] >= seconds * 1000 or time.time() - began >= seconds * 10
    return expired
def open_wheel():
    """View held is the skill wheel; let go early it's the map (kHoldMenuSeconds, 0.45 s)."""
    cmd("pad 0 back down")
    until("View held opens the wheel", lambda: state()["picker"] == "3")
    cmd("pad 0 back up"); frames(2)
def until(what, test, seconds=20):
    expired = game_deadline(seconds)
    while not test():
        assert not expired(), f"timed out: {what}"
        frames(5)
def face(x, y):
    """The aiming stick toward world (x, y) for a moment: A's target is there."""
    px, py = players()["Alpha"][:2]
    dx, dy = x - px, y - py
    sx, sy = dx - dy, (dx + dy) / 2
    n = max((sx * sx + sy * sy) ** 0.5, 1e-3)
    cmd(f"pad 0 axis rightx {sx / n:.2f}"); cmd(f"pad 0 axis righty {sy / n:.2f}"); frames(3)
    cmd("pad 0 axis rightx 0"); cmd("pad 0 axis righty 0"); frames(2)

def state():
    """Read the devctl state response as named string fields for input assertions."""
    return dict(word.split("=", 1) for word in cmd("state").split() if "=" in word)

def skill_panel(skill):
    """Open the skill tree on the requested skill page and move the pointer over its icon."""
    cmd("key t"); frames(5)
    page, pixel_x, pixel_y = map(int, cmd(f"debug skillat {skill}").split()[1:])
    cmd(f"click 675 {430 if page == 1 else 325 if page == 2 else 220}"); frames(3)
    mouse_to(pixel_x, pixel_y); frames(3)
    return pixel_x, pixel_y

def screenshot(name):
    """Save an optional review screenshot when D2_SCREENSHOT_DIR is configured."""
    directory = os.environ.get("D2_SCREENSHOT_DIR")
    if directory:
        os.makedirs(directory, exist_ok=True)
        cmd(f"screenshot {os.path.join(directory, name)}")

if menus_ux:
    def push(axis, value):
        cmd(f"pad 0 axis {axis} {value}"); frames(3)
        cmd(f"pad 0 axis {axis} 0"); frames(3)
    def lit():
        """The box the pad is on (`snaps`): left, top, width, height, side, item."""
        return next((tuple(int(part) for part in line[1:].split()[:6]) for line in cmd("snaps").splitlines() if line.startswith("*")), None)
    def items(code):
        """Where each item of a code is: location, then its cell or belt place."""
        rows = [dict(word.split("=", 1) for word in line.strip("[]").split()[1:] if "=" in word)
                for line in cmd("items").splitlines() if line.startswith(f"[{code} ")]
        return sorted((row["loc"], row["at"]) for row in rows)

    # Character select: the d-pad only ever picks a character, and Y deletes the one picked, after its question.
    press("dpright"); press("dpdown"); press("dpdown"); press("dpup"); press("dpleft"); press("dpright")   # Bravo, whatever is under it
    press("y"); press("b")
    assert os.path.exists(os.path.join(saves, "Bravo.d2s")), "No deleted a character"
    press("y"); press("dpright"); press("a"); frames(10)
    assert sorted(name for name in os.listdir(saves) if name.endswith(".d2s")) == ["Alpha.d2s", "Charlie.d2s"], os.listdir(saves)
    press("x"); frames(10)
    assert state()["screen"] == "charcreate", "X makes a new character"
    press("b"); frames(10)
    press("dpleft"); press("dpup"); press("a")
    until("A plays the picked character", lambda: state().get("pad_field") == "1")

    # An NPC's lines have a button by their place; the stick that walked up to her picks nothing till it's let go.
    cmd("debug goto 1"); frames(20)
    akara = next(line.split("\t") for line in cmd("npcs").splitlines() if line.startswith("Akara\t"))
    def talk():
        cmd(f"debug warp {float(akara[5]) + 1} {akara[6]}"); frames(8)
        cmd(f"cmd interact {akara[4]}")
        for _ in range(20):
            frames(10)
            if state()["speech"] != "0":
                press("b")
            elif state()["menu"] != "0":
                return
            else:
                cmd(f"cmd interact {akara[4]}")
        raise AssertionError("no menu: " + cmd("state"))
    talk()
    first = lit()
    push("lefty", 1)
    assert lit()[1] > first[1], (first, lit())
    push("lefty", -1); press("dpdown")
    assert lit()[1] > first[1], (first, lit())
    press("y"); until("Y is the second line, trade", lambda: state()["store"] != "-1")
    press("b"); until("B leaves the store", lambda: state()["store"] == "-1")
    talk(); press("b")
    assert state()["menu"] == "0", "B is Cancel"

    # A tap of RT on a bag potion picks its place in the belt; what was there goes to the bag, and B leaves all as it was.
    for code in ("hp1", "hp1", "hp1", "hp1", "mp1"):
        cmd("debug give " + code); frames(10)
        for line in cmd("ground").splitlines():
            if "#" in line:
                cmd("cmd pickup " + line.split("#")[1].split("\t")[0]); frames(15)
    until("four in the belt, one in the bag", lambda: [place[0] for place in items("hp1")] == ["2"] * 4 and [place[0] for place in items("mp1")] == ["0"])
    bag = items("mp1")
    press("start"); frames(5)
    until("the inventory", lambda: state()["inventory"] == "1" or press("rightshoulder"))
    boxes = [line.lstrip("*").split() for line in cmd("snaps").splitlines() if line.split()[0].lstrip("*").isdigit()]
    potion = next(box for box in boxes if box[4] == "1" and int(box[5]) >= 0 and int(box[1]) < 540)
    for _ in range(30):
        if lit()[:2] == (int(potion[0]), int(potion[1])):
            break
        here = lit()
        press("dpright" if here[0] < int(potion[0]) else "dpleft" if here[0] > int(potion[0]) else "dpdown" if here[1] < int(potion[1]) else "dpup")
    press("righttrigger"); frames(15)
    assert state()["held"].startswith("mp1") and lit()[5] >= 0, cmd("state")
    press("b"); until("B puts it back", lambda: state()["held"] == "-" and items("mp1") == bag)
    press("righttrigger"); frames(15); press("dpright"); press("righttrigger")
    until("RT swaps the second place", lambda: items("mp1") == [("2", "1,0")] and state()["held"] == "-")
    until("the health potion went to the bag", lambda: [place[0] for place in items("hp1")] == ["0", "2", "2", "2"])
    print("ok: character select's, an NPC's and the belt's pad buttons")
    sys.exit(0)

if keyboard_ux:
    for skill in (36, 39):
        cmd(f"debug points {skill} 5")
    frames(5)
    def bindings():
        """Decode the current character hotkey words from the published client state."""
        return list(map(int, state()["hotkeys"].split(",")))
    def bind_spell(skill, slot, left):
        """Assign a picker hotkey and verify it survives later world updates."""
        cmd(f"click {141 if left else 659} 575"); frames(3)
        assert state()["picker"] == ("1" if left else "2")
        pixel_x, pixel_y = map(int, cmd(f"debug pickerat {skill}").split()[1:])
        mouse_to(pixel_x, pixel_y); frames(3)
        cmd(f"key F{slot + 1}"); frames(40)
        assert bindings()[slot] == (skill | (0x8000 if left else 0)), "binding was overwritten by world updates"
        screenshot(f"keyboard-bind-{slot}.png")
        cmd("key Escape"); frames(3)
        return pixel_x, pixel_y
    point = bind_spell(36, 0, True)
    print(f"picker Fire Bolt left: {point}", flush=True)
    bind_spell(39, 1, False)
    bind_spell(36, 2, True)
    assert bindings()[0] == 0xffff, "duplicate old slot was not cleared"
    cmd("debug skill left 0"); frames(4)
    cmd("key F3"); frames(12)
    assert state()["lskill"] == "36", "F3 did not select the bound left skill"
    cmd("key F2"); frames(12)
    assert state()["rskill"] == "39", "F2 did not select the bound right skill"
    expected = bindings()
    cmd("key Escape"); frames(3); cmd("key Up"); frames(3); cmd("key Return"); frames(25)
    assert state()["screen"] == "charselect"
    cmd("key Return"); frames(30)
    assert bindings() == expected, "save/reload lost keyboard bindings"
    # The stock New Stats button on the control panel takes a click only while there are points (UI 6).
    cmd("debug statpts 0"); frames(3)
    cmd("click 222 578"); frames(3)
    assert state()["character_panel"] == "0", "invented permanent Character shortcut remains"
    cmd("debug statpts 5"); frames(3)
    screenshot("retail-new-stats.png")
    cmd("click 222 578"); frames(4)
    assert state()["character_panel"] == "1", "retail New Stats button did not open Character"
    cmd("key a"); frames(3)
    for tab, close_x in ((1, 415), (2, 415), (3, 571)):
        cmd("key t"); frames(3)
        cmd(f"click 675 {430 if tab == 1 else 325 if tab == 2 else 220}"); frames(3)
        screenshot(f"retail-tree-{tab}.png")
        cmd(f"click {close_x + 17} 460 down"); frames(3)
        mouse_to(close_x + 60, 420); frames(3)
        cmd(f"click {close_x + 60} 420 up"); frames(3)
        assert state()["tree"] != "0", "dragging off Close should cancel"
        cmd(f"click {close_x + 17} 460"); frames(4)
        assert state()["tree"] == "0", "retail tree close did not close"
    print("ok: keyboard assignment/reassignment survives updates and reload; retail controls use real input")
    sys.exit(0)

if seed_ux:
    sheet = os.path.join(saves, "Alpha.padskills")
    assert not os.path.exists(sheet), "play without a pad created a controller sheet"
    for skill in (36, 37, 39, 42, 54):
        cmd(f"debug points {skill} 5")
    frames(4)
    cmd("key Escape"); frames(3); cmd("key Up"); frames(3); cmd("key Return"); frames(25)
    assert state()["screen"] == "charselect", "fixture must save before patching its own header"
    proc.kill(); proc.wait()
    path = os.path.join(saves, "Alpha.d2s")
    with open(path, "rb") as f:
        saved = bytearray(f.read())
    struct.pack_into("<II", saved, 0x78, 36, 54)
    for index in range(16):
        struct.pack_into("<I", saved, 0x38 + index * 4, [39, 36, 54, 37, 1, 39, 42][index] if index < 7 else 0xffffffff)
    struct.pack_into("<I", saved, 12, 0)
    checksum = 0
    for value in saved:
        checksum = (((checksum << 1) & 0xffffffff) + (checksum >> 31) + value) & 0xffffffff
    struct.pack_into("<I", saved, 12, checksum)
    with open(path, "wb") as f:
        f.write(saved)
    def restart_seed():
        """Restart the temporary-character game and wait for input readiness before checking persisted bindings."""
        global proc
        if os.path.exists(sock_path):
            os.unlink(sock_path)
        proc = subprocess.Popen(proc.args, env=env)
        for _attempt in range(400):
            if os.path.exists(sock_path):
                break
            assert proc.poll() is None, "restart exited"
            time.sleep(.05)
        frames(1); cmd("key Return"); frames(30)
        cmd("pad 0 plug"); frames(2)                 # the pad playing seeds the sheet
        cmd("pad 0 axis rightx .5"); frames(3); cmd("pad 0 axis rightx 0"); frames(3)
    restart_seed()
    with open(sheet) as f:
        bindings = f.read()
    assert "initialized 1" in bindings and "main 36\n" in bindings and "s5 54\n" in bindings, bindings
    assert "s0 -3\n" in bindings and "s1 39\n" in bindings and "s2 42\n" in bindings and "s3 -1\n" in bindings, bindings
    assert state()["statpts"] == "0", "shortcut fixture needs no unspent stat points"
    cmd("click 222 578"); frames(4)
    assert state()["character_panel"] == "0", "invented Character shortcut must not remain"
    cmd("key t"); frames(4)
    screenshot("seed-skill-tree-close.png")
    cmd("click 432 460"); frames(4)
    assert state()["tree"] == "0", "visible skill-tree close did not close"
    if state().get("mini") == "0":
        cmd("click 399 575"); frames(4)
    assert state()["mini"] == "1", "main-bar panel shortcuts did not open"
    cmd("pad 0 axis rightx .5"); frames(3); cmd("pad 0 axis rightx 0"); frames(3)   # the pad last, after the clicks
    screenshot("seed-mainbar-controls.png")
    proc.kill(); proc.wait()
    with open(sheet, "w") as f:
        f.write(bindings.replace("s0 -3\n", "s0 -1\n"))
    restart_seed()
    with open(sheet) as f:
        assert "s0 -1\n" in f.read(), "restart reseeded deliberately empty A"
    proc.kill(); proc.wait()
    with open(sheet) as f:
        cleared = f.read()
    restart_seed()
    with open(sheet) as f:
        assert f.read() == cleared, "a restart reseeded an existing layout"
    proc.kill(); proc.wait()
    os.chmod(sheet, 0)
    try:
        restart_seed()
        proc.kill(); proc.wait()
    finally:
        os.chmod(sheet, 0o600)
    with open(sheet) as f:
        assert f.read() == cleared, "unreadable existing layout was replaced as a first-time setup"
    with open(sheet, "w") as f:
        f.write("main 54\ns0 -1\n")
    restart_seed()
    with open(sheet) as f:
        assert f.read() == "main 54\ns0 -1\n", "legacy sheet was reseeded"
    print("ok: initial hands/hotkeys, filtering, reload/clear/legacy preservation, tree close and main-bar screenshot")
    sys.exit(0)

if portal_ux:
    cmd("debug clearinv"); frames(4)
    cmd("debug equip tbk 12"); frames(4)
    item = cmd("items").split("[tbk ")[1].split(" id=")[1].split()[0].rstrip("]")
    cmd(f"cmd hand {item}"); frames(4)
    cmd("cmd grid 0 0"); frames(4)
    cmd("debug goto 2"); frames(10)
    assert state()["inventory"] == "0"
    cmd("pad 0 righttrigger down"); frames(40)
    cmd("pad 0 righttrigger up"); frames(3)
    assert any(line.startswith("0\t") for line in cmd("debug portals").splitlines()), "bound tome did not open a portal in the field"
    print("ok: saved RT tome binding uses a carried tome without opening Inventory")
    sys.exit(0)

if controller_ux:
    open_wheel()
    assert state()["pad_south"] == "-3", "without saved hotkeys, A starts as Interact"
    press("a"); press("back")  # explicitly assign Attack/Use for the held-attack checks
    cmd("key i"); frames(5)
    for expected in (4, 7, 5, 0, 1, 2, 3):   # skills, help, the game menu, party, quests, character, inventory
        press("rightshoulder")
        assert int(state()["panel_tab"]) == expected, "RB panel cycle: " + cmd("state")
    press("leftshoulder")
    assert state()["panel_tab"] == "2", "LB must cycle backward"
    screenshot("controller-panel-tabs.png")
    press("b")
    screenshot("controller-run-hint.png")

    cmd("debug stat 12 99")
    for skill in range(96, 126):
        cmd(f"debug points {skill} 1")
    cmd("debug points 98 20"); frames(5)
    skill_panel(98)
    page, origin_x, origin_y = map(int, cmd("debug skillat 98").split()[1:])
    below = []
    for skill in range(96, 126):
        tab, pixel_x, pixel_y = map(int, cmd(f"debug skillat {skill}").split()[1:])
        if tab == page and pixel_x == origin_x and pixel_y > origin_y:
            below.append((pixel_y, skill))
    assert below, "tree fixture needs a skill below Might"
    expected = min(below)[1]
    press("dpdown"); press("y")
    assert int(state()["radial_skill"]) == expected, "tree Down skipped the node in its column"
    press("back")  # Done restores the tree
    mouse_to(origin_x, origin_y); frames(3)
    press("y")
    assert state()["picker"] == "3", "Assign from the skill panel did not open the editor"
    original = int(state()["radial_at"])
    press("dpdown")
    assert int(state()["radial_at"]) // 8 != original // 8, "D-pad Down must change radial page"
    press("dpup")
    assert int(state()["radial_at"]) == original, "D-pad Up must return to original page"
    cmd("pad 0 axis rightx .2"); frames(3)
    assert int(state()["radial_at"]) == original, "radial centre drift changed selection"
    cmd("pad 0 axis rightx 0"); frames(3)
    screenshot("controller-assign.png")
    press("leftshoulder")
    assert "LB Might" in cmd("state"), "assignment feedback did not use the remapped destination"
    cmd("pad 0 lefttrigger down"); frames(3)
    press("leftshoulder")
    screenshot("controller-bank-II.png")
    cmd("pad 0 lefttrigger up"); frames(3)
    press("back"); press("b")
    for key, field in (("c", "character_panel"), ("t", "tree"), ("q", "quests"), ("h", "help"), ("i", "inventory")):
        cmd(f"key {key}"); frames(5)
        assert state()[field] != "0", (key, cmd("state"))
        press("b")
        assert state()[field] == "0", (key, cmd("state"))
    cmd("debug goto 2"); frames(20)
    start = players()["Alpha"][:2]
    cmd("pad 0 leftshoulder down"); frames(35)
    assert state()["aura"] == "98", "Might did not activate"
    assert players()["Alpha"][:2] == start and state()["walking"] == "0", "holding Might chased an enemy"
    cmd("pad 0 leftshoulder up"); frames(3)
    press("leftshoulder")
    assert state()["aura"] == "0", "Might did not toggle off"
    # Hold Attack across an enemy death and an item appearing underneath.
    # The kill is fixture setup; the held/released inputs take the real path.
    cmd("debug stat 7 256000"); cmd("debug stat 6 256000")
    cmd("debug kill 1"); frames(5)
    foes = [line.split("\t") for line in cmd("monsters").splitlines() if "\t" in line and int(line.split("\t")[5].split("/")[0]) > 0]
    assert foes, "held-attack test needs a living target"
    foe = foes[0]
    cmd(f"debug warp {float(foe[1]) + 1} {foe[2]}"); frames(5)
    face(float(foe[1]), float(foe[2]))
    before = int(state()["items"])
    cmd("pad 0 a down"); frames(3)
    cmd("debug kill"); frames(40)
    cmd("debug give r01"); frames(5)
    drop = next(line.split("\t") for line in cmd("ground").splitlines() if line.startswith("r01\t"))
    face(float(drop[5]), float(drop[6])); frames(15)
    assert int(state()["items"]) == before, "held Attack turned into pickup after the kill"
    cmd("pad 0 a up"); frames(3)
    # The hold swings Attack at the air (World's attack at a spot); the World takes no command
    # till that swing ends, so the fresh press comes after it.
    until("the held swing over", lambda: state()["pmode"] == "-")
    press("a")
    until("fresh Attack/Use picks up the rune", lambda: int(state()["items"]) == before + 1)
    shrines = [line.split("\t") for line in cmd("debug objects").splitlines() if "\tshrine\t" in line]
    if not shrines:
        cmd("debug goto 3"); frames(20)
        shrines = [line.split("\t") for line in cmd("debug objects").splitlines() if "\tshrine\t" in line]
    if not shrines:
        extent = cmd("debug level").split()
        for grid_y in range(4, int(extent[5]), 12):
            for grid_x in range(4, int(extent[4]), 12):
                cmd(f"debug warp {grid_x} {grid_y}"); frames(3)
                shrines = [line.split("\t") for line in cmd("debug objects").splitlines() if "\tshrine\t" in line]
                if shrines:
                    break
            if shrines:
                break
    if not shrines:
        print("SKIP: this generated level supplied no shrine fixture; shrine input remains unverified")
    else:
        shrine = shrines[0]
        shrine_x, shrine_y = float(shrine[1]), float(shrine[2])
        for offset_x, offset_y in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            cmd(f"debug warp {shrine_x + offset_x} {shrine_y + offset_y}"); frames(5)
            cmd("debug kill"); frames(5)
            face(shrine_x, shrine_y); press("a"); frames(10)
            mode = next(line.split("\t")[-1] for line in cmd("debug objects").splitlines() if line.startswith(shrine[0] + "\t"))
            if mode != shrine[-1]:
                break
        assert mode != shrine[-1], "Attack/Use did not activate the shrine"
    # Clear is explicit and survives subsequent assignments to other slots.
    open_wheel(); press("dpright"); press("a"); press("back")
    assert state()["pad_south"] == "-1", "Clear was not preserved"
    print("ok: panel assignment, remapped glyphs, both banks, B closes panels, stationary held Might, held attack across kill, shrine use, explicit clear")
    sys.exit(0)

if touch_ux:
    def finger(identity, phase, pixel_x, pixel_y):
        """Inject one logical finger event and advance frames so the normal input path consumes it."""
        cmd(f"touch {identity} {phase} {pixel_x} {pixel_y}"); frames(3)
    def tap(pixel_x, pixel_y):
        """Send a complete tap with a second finger without releasing the movement finger."""
        finger(2, "down", pixel_x, pixel_y); finger(2, "up", pixel_x, pixel_y)
    aimed = 70 if corpse_ux else 54
    cmd("debug stat 12 99"); cmd(f"debug points {aimed} 20")
    cmd("debug stat 9 256000"); cmd("debug stat 8 256000")
    cmd("debug stat 7 256000"); cmd("debug stat 6 256000"); frames(5)
    pixel_x, pixel_y = skill_panel(aimed)
    tap(pixel_x, pixel_y)   # the tree previews the skill
    tap(136, 570)           # Assign (touch::kTreeAssign)
    tap(598, 530)           # onto skill ring 1
    screenshot("touch-assignment-corpse.png" if corpse_ux else "touch-assignment.png")
    tap(768, 30); tap(768, 30)  # Done, then Back from the tree
    tap(30, 30)
    assert state()["inventory"] == "1", "Inventory touch toggle did not open"
    tap(30, 30)
    assert state()["inventory"] == "0", "Inventory touch toggle did not close"
    tap(100, 30)
    assert state()["tree"] != "0", "Skill touch toggle did not open"
    tap(100, 30)
    assert state()["tree"] == "0", "Skill touch toggle did not close"
    tap(170, 30)  # Stats from the field, outside the NPC dispatch branch.
    assert state()["character_panel"] == "1", "Stats did not open Character from the field"
    tap(768, 30)
    tap(30, 30)
    assert state()["inventory"] == "1", "Inventory fixture did not open"
    tap(170, 30)
    assert state()["character_panel"] == "1" and state()["inventory"] == "0", "Stats did not replace Inventory"
    tap(768, 30)
    cmd("debug goto 2"); frames(20)
    cmd("debug kill"); frames(40)
    if corpse_ux:
        until("death animations become selectable corpses", lambda: any("\tDD\t" in line for line in cmd("monsters").splitlines()))
        bodies = [line.split("\t") for line in cmd("monsters").splitlines() if "\t" in line and line.split("\t")[6] == "DD"]
        assert bodies, "corpse test has no dead monsters"
        cmd(f"debug warp {float(bodies[0][1]) + 2} {bodies[0][2]}"); frames(10)
    # Aiming and cancellation travel through injected SDL finger events.
    mana = state()["mana"]
    finger(1, "down", 90, 460); finger(1, "move", 140, 460)
    finger(2, "down", 591, 556)
    assert state()["touch_aiming"] == "1" and state()["touch_skill"] == str(aimed), cmd("state")
    if corpse_ux:
        assert int(state()["touch_target"]) >= 0, "corpse skill did not select a corpse"
    finger(2, "move", 636, 450)
    screenshot("touch-corpse-aim.png" if corpse_ux else "touch-teleport-aim.png")
    finger(2, "cancel", 636, 450)
    assert state()["touch_aiming"] == "0" and state()["touch_move"] != "0.000000,0.000000", "cancellation interrupted movement"
    assert state()["mana"] == mana, "cancelled skill spent mana"
    finger(3, "down", 774, 445); finger(3, "up", 774, 445)
    assert state()["touch_page"] == "1" and state()["touch_move"] != "0.000000,0.000000", "page switch interrupted movement"
    finger(1, "up", 140, 460)
    # A pointer that moves, then clicks, is a non-touch mouse: it takes the seat and
    # the overlay leaves it alone; the next finger brings it back (controller-touch.md).
    cmd("click 774 445"); frames(4)
    assert state()["touch_page"] == "1", "a mouse click switched the touch page"
    finger(3, "down", 774, 445); finger(3, "up", 774, 445)
    assert state()["touch_page"] == "0", "the next finger did not switch the touch page"
    finger(2, "down", 591, 556)
    cmd("key i"); frames(5)
    finger(2, "up", 640, 500)
    assert state()["touch_aiming"] == "0" and state()["mana"] == mana, "opening a panel committed the pending skill"
    screenshot("touch-inventory.png")
    tap(768, 30)
    finger(2, "down", 591, 556)
    if not corpse_ux:
        finger(2, "move", 640, 500)
    preview = tuple(map(float, state()["touch_point"].split(",")))
    before_cast = players()["Alpha"][:2]
    finger(2, "up", 640 if not corpse_ux else 591, 500 if not corpse_ux else 556)   # a corpse skill: a tap, no drag
    frames(35)
    if corpse_ux:
        assert state()["pets"] != "-", "touch corpse skill did not raise a minion"
    else:
        assert players()["Alpha"][:2] != before_cast, "touch Teleport did not cast"
        position = players()["Alpha"][:2]
        assert abs(position[0] - preview[0]) < .3 and abs(position[1] - preview[1]) < .3, (position, preview)
    if not corpse_ux:
        def carried(code, column, row):
            """Create a carried item at the requested inventory cell and return its generated item ID."""
            cmd(f"debug equip {code} 12"); frames(5)
            item = cmd("items").split(f"[{code} ")[1].split(" id=")[1].split()[0]
            cmd(f"cmd hand {item}"); frames(4)
            cmd(f"cmd grid {column} {row}"); frames(4)
            return item
        def item_point(item):
            """Read the screen coordinates of an inventory item for touch interaction."""
            words = cmd(f"debug itemat {item}").split()
            return int(words[1]), int(words[2])
        cmd("debug clearinv"); frames(4)
        identify = carried("ibk", 0, 0)
        target = carried("cap", 2, 0)
        portal = carried("tbk", 4, 0)
        cmd("debug unid"); frames(4)
        def sheet(action, rows=1):
            """Choose an action, then the Confirm below all rows (including a separate Sell row)."""
            tap(400, 208 + 48 * action); tap(340, 208 + 48 * rows + 6)
        cmd("key i"); frames(5)
        before = int(state()["unid"])
        tap(*item_point(identify)); sheet(0)                   # Use, Confirm
        assert int(state()["identify"]) >= 0, "touch did not activate the identify tome"
        tap(*item_point(target)); tap(340, 208)                # the target, then Confirm (make_confirm_sheet)
        assert int(state()["unid"]) == before - 1, "touch identify target was not applied"
        tap(*item_point(portal)); sheet(0)
        until("touch opened a portal", lambda: any(line.startswith("0\t") for line in cmd("debug portals").splitlines()))
        tap(768, 30)
        cmd("debug goto 1"); frames(20)
        akara = next(line.split("\t") for line in cmd("npcs").splitlines() if line.startswith("Akara\t"))
        cmd(f"debug warp {float(akara[5]) + 1} {akara[6]}"); frames(6)
        cmd("debug stat 14 100000"); cmd(f"cmd trade {akara[4]}"); frames(8)
        def buy(drag=False):
            """Buy on release or drag; discover occupied stock through the real touch adapter."""
            before = int(state()["items"])
            stock_point = None
            for row in range(10):
                for col in range(10):
                    point = (110 + 29 * col, 137 + 29 * row)
                    finger(2, "down", *point)
                    if state()["touch_item_finger"] == "2":
                        stock_point = point
                        break
                    finger(2, "cancel", *point)
                if stock_point is not None:
                    break
            assert stock_point is not None, "no stock captured"
            if drag:   # into the bag's grid (touch_trade_drop: the grid, not the whole panel)
                finger(2, "move", *grid_cell); finger(2, "cancel", *grid_cell)
                assert int(state()["items"]) == before, "cancelled drag bought stock"
                finger(2, "down", *stock_point); finger(2, "move", *grid_cell)
                finger(2, "up", *grid_cell)
            else:
                finger(2, "up", *stock_point); tap(400, 208)
            assert int(state()["items"]) == before + 1, "touch stock gesture did not buy"
            bought = [line for line in cmd("items").splitlines() if line.startswith("[") and "panel=1 " in line][-1]
            return item_point(bought.split(" id=")[1].split()[0])
        # A sellable potion retains Use, and using it must not sell it instead.
        potion = carried("hp1", 6, 0)
        grid_cell = item_point(potion)                         # a cell of the bag's grid, where a stock drag buys
        cmd("debug stat 6 256"); frames(3)
        before = int(state()["items"])
        before_gold = state()["gold"]
        before_life = int(state()["life"].split("/")[0])
        tap(*item_point(potion)); sheet(0, rows=2)
        assert int(state()["items"]) == before - 1, "shop potion Use did not consume the potion"
        assert state()["gold"] == before_gold, "shop potion Use sold the potion"
        until("shop potion Use heals", lambda: int(state()["life"].split("/")[0]) > before_life, 2)   # on the World's ticks, not the frames
        # Sellable bag items must still move within inventory while a vendor is open.
        movable = carried("cap", 6, 0)
        origin = item_point(movable)
        destination = (origin[0] + 58, origin[1] + 58)
        finger(2, "down", *origin); finger(2, "move", *destination)
        finger(2, "up", *destination)
        assert item_point(movable) != origin, "shop drag did not rearrange the bag item"
        before = int(state()["items"])
        sale_gold = int(state()["gold"])
        finger(2, "down", *item_point(movable)); finger(2, "move", 110, 137)
        finger(2, "up", 110, 137)
        assert int(state()["items"]) == before - 1, "drag into vendor grid did not sell"
        assert state()["held"] == "-" and int(state()["gold"]) > sale_gold, "sale left the item on the cursor"
        pixel_x, pixel_y = buy()
        before = int(state()["items"])
        finger(2, "down", pixel_x, pixel_y)
        assert state()["touch_item_finger"] == "2", "sale test did not capture the finger"
        held_from = time.time()
        while time.time() - held_from < .8:
            frames(3)
        finger(2, "up", pixel_x, pixel_y)
        assert int(state()["items"]) == before - 1, "hold did not sell"
        # Cancelled item holds must not sell, including after the hold threshold.
        pixel_x, pixel_y = buy(drag=True)
        before = int(state()["items"])
        finger(2, "down", pixel_x, pixel_y)
        finger(2, "cancel", pixel_x, pixel_y)
        assert state()["touch_item_finger"] == "-1", "cancel kept the item pointer"
        frames(50)
        assert int(state()["items"]) == before, "cancelled touch hold sold an item"
        finger(2, "down", pixel_x, pixel_y)
        finger(3, "down", 768, 30); finger(3, "up", 768, 30)   # Done with another finger
        assert state()["touch_item_finger"] == "-1", "closing the shop kept the item finger"
        frames(50)
        finger(2, "up", pixel_x, pixel_y)
        assert int(state()["items"]) == before, "closing the shop committed a held sale"
        tap(768, 30)
    # Android's Back: Esc, it closes the game menu and opens it again; the touch controls stay.
    frames(5)
    assert state()["touch_last"] == "1", "touch was not the last device before Back"
    if not state()["gamemenu"].startswith("0:"):
        cmd("key AC_Back"); frames(5)
        assert state()["gamemenu"].startswith("0:"), "Back did not close the game menu"
    cmd("key AC_Back"); frames(5)
    assert not state()["gamemenu"].startswith("0:"), "Back did not open the game menu"
    assert state()["touch_last"] == "1", "Back switched the touch controls off"
    screenshot("touch-back-menu.png")
    cmd("key AC_Back"); frames(5)
    assert state()["gamemenu"].startswith("0:"), "Back did not close the game menu"
    print("ok: touch assignment, independent page/movement, aim/cancel, actual cast, tomes and separate buy/sell where applicable")
    sys.exit(0)

if skill_buttons:
    # Issue #144: assign Inventory from the wheel, then open it without Start.
    open_wheel()
    press("dpright")  # Actions tab
    cmd("pad 0 axis rightx .382683"); cmd("pad 0 axis righty .923880"); frames(3)
    cmd("pad 0 axis rightx 0"); cmd("pad 0 axis righty 0"); frames(3)  # RS selects Inventory on Actions
    press("a")
    press("back")
    press("a")
    until("the assigned Inventory button opens the panel", lambda: state()["inventory"] == "1")
    cmd("debug equip cap 1"); frames(5)
    cap = cmd("items").split("[cap ")[1].split(" id=")[1].split()[0].rstrip("]")
    words = cmd(f"debug itemat {cap}").split()
    mouse_to(words[1], words[2]); frames(3)
    press("a")
    assert state()["held"] == "cap", "the assigned Inventory button did not open the panel"
    press("rightshoulder")
    assert state()["panel_tab"] == "3" and state()["held"] == "cap", "panel switch lost a held item"
    cmd("cmd grid 0 0"); frames(5)
    cmd("key Escape"); frames(5)
# RT is Attack (skill 0) until assigned, which must also use things on a fresh press.
attack_button = "righttrigger"

if identify_ux:
    def identify_item(code, column):
        """Place an identified fixture item in inventory and return its generated ID."""
        cmd(f"debug equip {code} 12"); frames(4)
        item = cmd("items").split(f"[{code} ")[1].split(" id=")[1].split()[0].rstrip("]")
        cmd(f"cmd hand {item}"); frames(4)
        cmd(f"cmd grid {column} 0"); frames(4)
        return item

    def point_identify_item(item):
        """Position the pointer over a carried item before controller input."""
        pixel_x, pixel_y = cmd(f"debug itemat {item}").split()[1:3]
        mouse_to(pixel_x, pixel_y); frames(3)

    cmd("debug clearinv"); frames(4)
    book = identify_item("ibk", 0)
    scroll = identify_item("isc", 2)
    target = identify_item("cap", 4)
    cmd("key i"); frames(4)
    for available in (False, True):
        if available:
            cmd("debug unid"); frames(4)
        for item, code, column in ((book, "ibk", 0), (scroll, "isc", 2)):
            point_identify_item(item); press("a")
            assert state()["held"] == code, f"A cannot move {code} with identify available={available}"
            assert state()["identify"] == "-1", "pickup unexpectedly entered Identify mode"
            cmd(f"cmd grid {column} 0"); frames(4)
    if skill_buttons:
        point_identify_item(book); press("rightstick")
        assert int(state()["identify"]) >= 0, "Use did not activate Identify"
        point_identify_item(target)
        before = int(state()["unid"])
        press("a")
        assert int(state()["unid"]) == before - 1, "A did not confirm the Identify target"
    print("ok: Identify books/scrolls remain movable with and without valid targets; Use then A identifies")
    sys.exit(0)

# A town portal: read in the Blood Moor, A at its mouth takes it to camp.
cmd("debug goto 2"); frames(20)
cmd("debug equip tsc 12")
until("the scroll in items", lambda: "[tsc " in cmd("items"))   # the client's copy, published on a tick
scroll = cmd("items").split("[tsc ")[1].split(" id=")[1].split()[0].rstrip("]")
if skill_buttons:
    def bag_item(code, column, row):
        """Create an inventory item, place it in the requested cell, and return its generated ID."""
        cmd(f"debug equip {code} 12"); frames(5)
        item = cmd("items").split(f"[{code} ")[1].split(" id=")[1].split()[0].rstrip("]")
        cmd(f"cmd hand {item}"); frames(5)
        cmd(f"cmd grid {column} {row}"); frames(5)
        return item

    def point_item(item):
        """Move the pointer to an inventory item and let the hover state update."""
        words = cmd(f"debug itemat {item}").split()
        mouse_to(words[1], words[2]); frames(3)

    # RS uses tomes via the inventory's right-click path, including the
    # two-step Identify selection (FUN_004917c0 / FUN_00487740).
    cmd("debug clearinv"); frames(5)
    identify = bag_item("ibk", 0, 0)
    target = bag_item("cap", 2, 0)
    portal_book = bag_item("tbk", 4, 0)
    cmd("debug unid"); frames(5)
    press("a")
    before = int(state()["unid"])
    point_item(identify); press("rightstick")
    assert int(state()["identify"]) >= 0, "Use did not select identify tome"
    press("rightstick")
    assert int(state()["identify"]) >= 0, "RS on invalid target cancelled identification"
    point_item(target); press("rightstick")
    assert int(state()["unid"]) == before - 1, cmd("state")
    point_item(portal_book); press("rightstick")
    cmd("key Escape"); frames(5)
else:
    cmd(f"cmd use {scroll}")
until("the portal opens", lambda: any(line.startswith("0\t") for line in cmd("debug portals").splitlines()))
portal = [line.split("\t") for line in cmd("debug portals").splitlines() if line.startswith("0\t")][0]
cmd(f"debug warp {int(float(portal[2])) + 2} {int(float(portal[3]))}"); frames(10)
face(float(portal[2]), float(portal[3]))
press(attack_button)
until("through the portal to camp", lambda: level() == 1)

if skill_buttons:
    # The vague trade report in #144: exercise the documented skill-preset
    # controls too. X buys, holding A sells, RS on our tome never leaves shop.
    akara = next(line.split("\t") for line in cmd("npcs").splitlines() if line.startswith("Akara\t"))
    cmd(f"debug warp {float(akara[5]) + 1} {akara[6]}"); frames(10)
    cmd("debug stat 14 100000")
    cmd(f"cmd trade {akara[4]}"); frames(10)
    assert state()["store"] != "-1", cmd("state")
    before = int(state()["items"])
    mouse_to(90, 137); frames(3)
    press("dpright"); press("x"); frames(5)
    assert int(state()["items"]) == before + 1, "X did not buy stock"
    bought = [line for line in cmd("items").splitlines() if line.startswith("[") and "panel=1 " in line][-1]
    bought_id = bought.split(" id=")[1].split()[0]
    point_item(bought_id)
    cmd("pad 0 a down"); frames(3)
    held_from = time.time()
    while time.time() - held_from < 0.8:
        frames(3)
    cmd("pad 0 a up"); frames(5)
    assert int(state()["items"]) == before and state()["held"] == "-", "hold A did not sell"
    point_item(identify); press("rightstick")
    assert state()["store"] != "-1", "using our tome closed the store"
    press("b")   # B cancels; RS now confirms a valid target
    assert state()["identify"] == "-1", cmd("state")
    press("b"); frames(5)
    assert state()["store"] == "-1", "B did not leave the store"
    open_wheel()   # the field isn't blocked after trading
    press("back")

# The waypoint: RT opens it, the cursor on its first row; down and A travel.
cmd("debug wp 1")                                   # the Cold Plains' is on
waypoint = [line.split("\t") for line in cmd("debug presets").splitlines() if line.endswith("\tWaypoint")][0]
wp_x, wp_y = float(waypoint[2]), float(waypoint[3])
cmd(f"debug warp {int(wp_x) + 2} {int(wp_y)}"); frames(10)
face(wp_x, wp_y)
assert state()["pad_field"] == "1", "field before waypoint: " + cmd("state")
press(attack_button); frames(20)
assert " waypoint=9 " in cmd("state"), cmd("state")[:400]
press("dpdown"); press("a")
until("by waypoint to the Cold Plains", lambda: level() == 3)
if skill_buttons:
    # Holding Attack/Use must finish walking to a drop, not replace the
    # queued pickup with an attack (FUN_00462930's held-unit gate).
    cmd("debug kill"); frames(5)
    # The killed drop their loot, and the pad takes the nearest drop it faces: the rune goes where
    # none lies within six cells (which pack stands by the waypoint is the game seed's).
    loot = [(float(r[5]), float(r[6])) for line in cmd("ground").splitlines() if len(r := line.split("\t")) == 7]
    here_x, here_y = (float(v) for v in state()["cam"].split(","))
    spots = ((here_x + dx, here_y + dy) for reach in range(0, 24, 2) for dx in range(-reach, reach + 1, 2) for dy in (-reach, reach))
    clear = next((x, y) for x, y in spots
                 if all(math.hypot(x - lx, y - ly) >= 6 for lx, ly in loot) and cmd(f"debug blocked {x} {y}").split()[1] == "0")
    cmd(f"debug warp {clear[0]} {clear[1]}"); frames(5)
    before = int(state()["items"])
    rune_id = cmd("debug give r01").split()[1]
    frames(5)
    def rune_on_ground():
        return next((row for line in cmd("ground").splitlines()
                     if len(row := line.split("\t")) == 7 and row[4] == rune_id), None)

    drop = rune_on_ground()
    assert drop is not None, "the spawned rune did not appear on the ground"
    drop_x, drop_y = float(drop[5]), float(drop[6])
    # Keep the start outside pickup distance and inside targeting range,
    # with a clear route to this drop instead of warping through scenery.
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if all(cmd(f"debug blocked {drop_x + dx * step / 5} {drop_y + dy * step / 5}").split()[1] == "0"
               for step in range(1, 13)):
            cmd(f"debug warp {drop_x + dx * 2.4} {drop_y + dy * 2.4}")
            break
    else:
        raise AssertionError("could not place the player on a clear approach to the rune")
    frames(5)
    until("the player can act after the waypoint", lambda: state()["pad_field"] == "1" and state()["pmode"] == "-")
    face(drop_x, drop_y)
    cmd("pad 0 righttrigger down")
    try:
        until("held Attack/Use picks up the spawned rune",
              lambda: int(state()["items"]) == before + 1 and rune_on_ground() is None)
    finally:
        cmd("pad 0 righttrigger up"); frames(5)

# A cave mouth: Interact (the right stick's click) facing one takes it, as a click on it does.
until("the player can act in the Cold Plains", lambda: level() == 3 and state()["pad_field"] == "1" and state()["pmode"] == "-")
cave = next(row for line in cmd("debug warps").splitlines() if len(row := line.split("\t")) == 6)
cave_to, unit_x, unit_y = int(cave[3]), float(cave[4]), float(cave[5])
start = next((unit_x + dx * 2.5, unit_y + dy * 2.5) for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1))
             if cmd(f"debug blocked {unit_x + dx * 2.5} {unit_y + dy * 2.5}").split()[1] == "0")
cmd(f"debug warp {start[0]} {start[1]}"); frames(5)
face(unit_x, unit_y)
press("rightstick")
until(f"Interact takes the warp to level {cave_to}", lambda: level() == cave_to)

print("ok: pad Attack/Use takes portals, waypoints and cave mouths" + ("; wheel inventory and both tomes work" if skill_buttons else ""))
