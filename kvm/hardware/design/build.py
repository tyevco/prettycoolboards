#!/usr/bin/env python3
"""Generate the PrettyCool KVM KiCad schematics (and libraries) from the sheet modules.

usage: python3 kvm/hardware/design/build.py [--board base|module2|module4|bridge|bridge-hop] [--only SHEET ...]
                                            [--out DIR] [--no-erc] [--render]

Adapted from caliper/hardware/design/build.py. The sheet modules are shared between boards: module2 and module4
build the same modules with 2 or 4 host ports (d.ports), and every board with video carries two heads (d.heads);
head 2's parts are an assembly variant ("Variants" field "2H", see tools/fab.py).
"""

from __future__ import annotations

import argparse
import importlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.dirname(HERE)                                  # kvm/hardware
REPO = os.path.dirname(os.path.dirname(HW))                 # repo root
sys.path.insert(0, os.path.join(REPO, "tools"))
sys.path.insert(0, HERE)

import fpgen  # noqa: E402
import pcbgen  # noqa: E402
import schgen  # noqa: E402
import symgen  # noqa: E402
import symlib  # noqa: E402

import nets  # noqa: E402
from sheets import BOARD_PARAMS, PROJECTS  # noqa: E402

LIB = "kvm"
UUID_NS = "prettycool-kvm"
DEFAULT_OUT = os.path.join(HW, "kicad")
TITLES = {
    "base": "PrettyCool KVM base (console: PD power, control, monitors, USB hub)",
    "module2": "PrettyCool KVM 2-port host module",
    "module4": "PrettyCool KVM 4-port host module",
    "bridge": "PrettyCool KVM link bridge",
    "bridge-hop": "PrettyCool KVM hop-emulator bridge",
}

schgen.set_uuid_namespace(UUID_NS)
pcbgen.UUID_NAMESPACE = UUID_NS


def project_name(board):
    return f"prettycool-kvm-{board}"


def load_modules(names):
    return [importlib.import_module(f"sheets.{n}") for n in names]


def build_libraries(mods, out):
    libdir = os.path.join(out, "lib")
    os.makedirs(libdir, exist_ok=True)
    sym_path = os.path.join(libdir, LIB + ".kicad_sym")
    fp_dir = os.path.join(libdir, LIB + ".pretty")
    os.makedirs(fp_dir, exist_ok=True)
    syms, seen = [], set()
    for m in mods:
        for spec in getattr(m, "SYMBOLS", []):
            if spec["name"] in seen:
                continue
            seen.add(spec["name"])
            syms.append(symgen.box_symbol(**spec))
        if hasattr(m, "footprints"):
            m.footprints(fpgen, fp_dir)
    symgen.write_library(sym_path, syms, generator="prettycool_kvm_symgen")
    symlib.register_library(LIB, sym_path)
    return {
        "sym": {LIB: "${KIPRJMOD}/lib/" + LIB + ".kicad_sym"},
        "fp": {LIB: "${KIPRJMOD}/lib/" + LIB + ".pretty"},
    }


def make_design(board, mods, partial=False):
    d = schgen.Design(project_name(board), TITLES[board], nets.REV, nets.DATE, "PrettyCool Boards")
    d.power(*nets.POWER_NETS)
    params = BOARD_PARAMS[board]
    d.board = board
    d.ports = params["ports"]
    d.heads = params["heads"]
    d.root_notes = list(nets.ROOT_NOTES)
    for m in mods:
        m.build(d)
    if partial:
        # a scratch build of some sheets: nets that cross to the missing sheets keep their global labels
        full = make_design(board, load_modules(PROJECTS[board]))
        d.intersheet = {n for n, s in full.net_sheets().items() if len(s) > 1}
    return d


# Intended connections that KiCad's pin-type matrix flags: (violation, {(ref, pin), ...} or "*", reason).
ERC_WAIVERS = []
_USB3B_GND = "KiCad's Connector:USB3_B types the receptacle's GND pin (4) as power output: several receptacles on GND"
BOARD_ERC_WAIVERS = {b: [] for b in PROJECTS}
_EDID_EN = ("EDID_ENp is the PCA9306s' VREF2 supply node (200k from the host's +5V, datasheet Fig. 13), flagged as "
            "driven; the MCU's open-drain pin pulls it low to disable the DDC gate")
_EDID_EN_PINS = {1: "42", 2: "43", 3: "44", 4: "47"}            # PB3, PB4, PB5, PB8 on U80
# Phase 2 only: the link slot and USB-B footprints are generated with the boards (phase 3); remove this then.
_FP_PENDING = ("footprint_link_issues", "*", "phase 2: kvm:PCIe_x8_Vertical_THT_P1.0mm and "
               "kvm:USB3_B_Receptacle_Horizontal are generated with the board layout (phase 3)")
for _b, _n in (("module2", 2), ("module4", 4)):
    BOARD_ERC_WAIVERS[_b] = ([("pin_to_pin", {(f"J5{p}", "4") for p in range(1, _n + 1)}, _USB3B_GND)]
                             + [("pin_to_pin", {(f"#FLG3{p}", "1"), ("U80", _EDID_EN_PINS[p])}, _EDID_EN)
                                for p in range(1, _n + 1)]
                             + [_FP_PENDING])
BOARD_ERC_WAIVERS["base"] = ([("pin_to_pin", {(f"#FLG{h}2", "1"), ("U10", pin)},
                               "DDC_TAPh is the tap PCA9306's VREF2 supply node (200k from +5V), flagged as driven; "
                               "the ESP32's open-drain pin pulls it low to close the tap")
                              for h, pin in ((1, "11"), (2, "17"))] + [_FP_PENDING])


def erc(out, project, waivers=ERC_WAIVERS):
    sch = os.path.join(out, project + ".kicad_sch")
    rpt = os.path.join(out, "erc.rpt")
    subprocess.run(["kicad-cli", "sch", "erc", "--severity-all", "-o", rpt, sch], capture_output=True, text=True)
    found = []
    with open(rpt, encoding="utf-8") as f:
        for line in f:
            if line.startswith("["):
                found.append([line.split("]")[0][1:], set()])
            elif found and line.startswith("    @("):
                m = re.search(r"Symbol (\S+) Pin (\S+)", line)
                if m:
                    found[-1][1].add((m.group(1), m.group(2)))
    counts = {}
    for kind, pins in found:
        waived = any(kind == w[0] and (w[1] == "*" or pins and pins <= w[1]) for w in waivers)
        key = "waived " + kind if waived else f"[{kind}]"
        counts[key] = counts.get(key, 0) + 1
    return rpt, counts


def netlist(out, project):
    sch = os.path.join(out, project + ".kicad_sch")
    path = os.path.join(out, project + ".net")
    subprocess.run(["kicad-cli", "sch", "export", "netlist", "-o", path, sch], check=True, capture_output=True)
    return path


def render(out, project, dpi=110):
    """Schematic -> PDF -> one PNG per sheet (for visual review)."""
    sch = os.path.join(out, project + ".kicad_sch")
    rdir = os.path.join(out, "render")
    os.makedirs(rdir, exist_ok=True)
    for f in os.listdir(rdir):
        if f.endswith(".png"):
            os.remove(os.path.join(rdir, f))
    pdf = os.path.join(rdir, project + "-schematic.pdf")
    subprocess.run(["kicad-cli", "sch", "export", "pdf", "-o", pdf, sch], check=True, capture_output=True)
    subprocess.run(["pdftoppm", "-r", str(dpi), "-png", pdf, os.path.join(rdir, "sheet")], check=True)
    return rdir


def build_board(board, sheets, out, run_erc=True, do_render=False, partial=False):
    mods = load_modules(sheets)
    libs = build_libraries(mods, out)
    d = make_design(board, mods, partial)
    errs = d.check()
    if partial:
        errs = [e for e in errs if not any(f"net {n} has only one" in e for n in d.intersheet)]
    for e in errs:
        print(f"[{board}] CHECK:", e)
    for w in d.warnings:
        print(f"[{board}] READABILITY:", w)
    d.write(out, extra_sym_libs=libs["sym"], extra_fp_libs=libs["fp"])
    project = project_name(board)
    print(f"[{board}] schematic written to", out)
    if run_erc:
        rpt, counts = erc(out, project, ERC_WAIVERS + BOARD_ERC_WAIVERS.get(board, []))
        print(f"[{board}] ERC:", counts or "clean", "->", rpt)
        if any(k.startswith("[") for k in counts):
            errs.append(f"{board}: ERC violations {counts}")
        print(f"[{board}] netlist:", netlist(out, project))
    if do_render:
        print(f"[{board}] render:", render(out, project))
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", choices=sorted(PROJECTS), help="build one board only")
    ap.add_argument("--only", nargs="*", help="build only these sheet modules (scratch builds; use --out)")
    ap.add_argument("--out", help="output dir (default kvm/hardware/kicad/<board>)")
    ap.add_argument("--no-erc", action="store_true")
    ap.add_argument("--render", action="store_true", help="also export PDF + PNG per sheet")
    a = ap.parse_args()
    errs = []
    for board, sheets in PROJECTS.items():
        if a.board and board != a.board:
            continue
        sel = [s for s in sheets if not a.only or s in a.only]
        if not sel:
            continue
        out = a.out or os.path.join(DEFAULT_OUT, board)
        if a.out and not a.board:
            out = os.path.join(a.out, board)
        errs += build_board(board, sel, out, not a.no_erc, a.render, partial=bool(a.only))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
