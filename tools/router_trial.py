"""Router trials on the committed router test boards (`<project>/hardware/router/<board>/`, from
tools/dsn_export.py): run an autorouter on a board's DSN, import the session into its pre-route board, grade the
result with KiCad, and keep the session and figures as results/<router>/ next to the board.

    $PY tools/router_trial.py kvm/hardware/router --router freerouting --minutes 20 [--board B ...]
    $PY tools/router_trial.py caliper/hardware/router --router ora --ora ~/oxr/bin/oxide-route [--ora-arg=--grid-mm=0.1]
    $PY tools/router_trial.py kvm/hardware/router --table          # RESULTS.md only

Per board and router, results/<router>/ holds:
* <board>.ses: the router's session (import it into <board>-preroute.kicad_pcb with pcbgen.import_ses); for
  `ora-kicad` (oxide-route's own KiCad reader on <board>-preroute.kicad_pcb, no DSN) the routed board instead,
  <board>-routed.kicad_pcb (open it in KiCad and refill the zones);
* result.json: router and version, arguments, wall time, the router's own summary where it has one, and the KiCad
  grading: DRC errors by type and unconnected items (all, and per net), plus the copper the router added. Also the
  DSN's sha256, so a result made from an older export shows up as stale in RESULTS.md.

Grading: the session is imported with pcbgen.import_ses (as the boards' own flows do: duplicate tracks merged,
dangling stubs trimmed, zones refilled), then `kicad-cli pcb drc` (errors only, no schematic parity). The plane net
is reported apart: its pads are closed by planes and pours, and a router may leave them to those.

Both routers get the same committed DSN. That is not each board's production flow (Freerouting there gets the plane
net dropped and its own clearance margin; the reference routing is that flow's result), so read Freerouting's
figures here as "same input as the other router", not as the best it does on the board."""
from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pcbnew  # noqa: E402

import pcbgen  # noqa: E402

JAR = os.environ.get("FREEROUTING_JAR", "/opt/freerouting/freerouting.jar")
PLANE_NETS = ("GND",)


def board_files(board_dir):
    """(name, dsn, sidecar, preroute pcb) of a router test board folder."""
    dsns = [p for p in glob.glob(os.path.join(board_dir, "*.dsn")) if not p.endswith("-reference.dsn")]
    if len(dsns) != 1:
        raise SystemExit(f"{board_dir}: expected one <board>.dsn, found {len(dsns)}")
    stem = dsns[0][:-4]
    return os.path.basename(stem), dsns[0], stem + ".constraints.toml", stem + "-preroute.kicad_pcb"


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def run_freerouting(dsn, ses, minutes, jar=JAR, threads=1, optimizer_passes=20):
    """Freerouting on `dsn` -> `ses`. Returns (info dict, seconds)."""
    out = subprocess.run(["java", "-version"], capture_output=True, text=True)
    ver = (out.stderr or out.stdout).splitlines()[0] if (out.stderr or out.stdout) else "?"
    args = ["-mt", str(threads), f"--router.job_timeout={minutes // 60:02d}:{minutes % 60:02d}:00",
            f"--router.optimizer.max_passes={optimizer_passes}", "--gui.enabled=false"]
    t = time.time()
    try:
        r = subprocess.run(["java", "-jar", jar, "-de", dsn, "-do", ses] + args, capture_output=True, text=True,
                           timeout=(minutes + 10) * 60)
        tail = (r.stdout + r.stderr).splitlines()[-5:]
    except subprocess.TimeoutExpired:
        tail = ["killed after the budget plus 10 minutes"]
    return {"router": "freerouting", "version": os.path.basename(jar), "java": ver, "args": args,
            "log_tail": tail}, time.time() - t


def run_ora(dsn, sidecar, ses, ora, extra=(), kicad_out=None):
    """oxide-route on `dsn` (+ sidecar) -> `ses`; or, with `kicad_out`, `dsn` is a .kicad_pcb read by ora's own
    KiCad reader and the routed board is written there. Returns (info dict with ora's own route summary, seconds)."""
    v = subprocess.run([ora, "--version"], capture_output=True, text=True).stdout.strip()
    args = ["--route"] + list(extra)
    with tempfile.TemporaryDirectory() as d:
        out = ["--kicad-out", kicad_out] if kicad_out else ["--ses", ses]
        cmd = [ora, "--json", "load", dsn, "--out-dir", d, "--log-format", "json"] + out + args
        if os.path.exists(sidecar):
            cmd[4:4] = ["--constraints", sidecar]
        t = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True)
        secs = time.time() - t
    try:
        summ = json.loads(r.stdout)
    except ValueError:
        summ = {"error": (r.stderr or r.stdout).strip().splitlines()[-3:]}
    route = summ.get("route", {})
    keep = {k: route.get(k) for k in ("converged", "routed", "failed", "tracks", "vias", "length_mm",
                                      "stitching_vias")}
    keep["failed_list"] = route.get("failed", [])[:200] if isinstance(route.get("failed"), list) else None
    if isinstance(route.get("failed"), list):
        keep["failed"] = len(route["failed"])
    return {"router": "ora", "version": v, "args": args, "exit": r.returncode, "summary": keep,
            "error": summ.get("error")}, secs


def grade(preroute, ses=None, plane_nets=PLANE_NETS, routed=None):
    """Import `ses` into a copy of `preroute` (or take the `routed` board a router wrote, zones refilled) and grade
    it with KiCad: {"drc": {type: n}, "drc_errors", "unconnected", "unconnected_signal" (without plane nets),
    "open": {net: n}, "added": copper the router added}."""
    with tempfile.TemporaryDirectory() as d:
        pcb = os.path.join(d, "graded.kicad_pcb")
        shutil.copy(os.path.splitext(preroute)[0] + ".kicad_pro", os.path.join(d, "graded.kicad_pro"))
        b0 = pcbnew.LoadBoard(preroute)
        n0 = collections.Counter(t.Type() for t in b0.GetTracks())
        l0 = sum(t.GetLength() for t in b0.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T)
        if routed:
            shutil.copy(routed, pcb)
            pcbgen.refill(pcb)
        else:
            pcbgen.import_ses(preroute, ses, pcb)
        b = pcbnew.LoadBoard(pcb)
        n1 = collections.Counter(t.Type() for t in b.GetTracks())
        l1 = sum(t.GetLength() for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T)
        rep = os.path.join(d, "drc.json")
        subprocess.run(["kicad-cli", "pcb", "drc", "--format", "json", "--severity-error", "--units", "mm",
                        "-o", rep, pcb], check=True, capture_output=True)
        with open(rep, encoding="utf-8") as f:
            r = json.load(f)
    drc = collections.Counter(v["type"] for v in r.get("violations", []))
    open_ = collections.Counter()
    for u in r.get("unconnected_items", []):
        nets = {i["description"].split("[", 1)[1].split("]", 1)[0] for i in u["items"] if "[" in i["description"]}
        open_[sorted(nets)[0] if nets else "?"] += 1
    sig = sum(n for net, n in open_.items() if net not in plane_nets)
    return {"drc": dict(drc.most_common()), "drc_errors": sum(drc.values()),
            "unconnected": sum(open_.values()), "unconnected_signal": sig,
            "open": dict(open_.most_common()),
            "added": {"tracks": n1[pcbnew.PCB_TRACE_T] - n0[pcbnew.PCB_TRACE_T],
                      "vias": n1[pcbnew.PCB_VIA_T] - n0[pcbnew.PCB_VIA_T],
                      "length_mm": round((l1 - l0) / 1e6)}}


def trial(board_dir, router, minutes=20, ora=None, ora_args=(), version=None, log=print):
    """Run `router` on one board folder and write results/<router>/ (see the module docstring)."""
    name, dsn, sidecar, preroute = board_files(board_dir)
    out = os.path.join(board_dir, "results", router)
    os.makedirs(out, exist_ok=True)
    ses = os.path.join(out, name + ".ses")
    routed = os.path.join(out, name + "-routed.kicad_pcb") if router == "ora-kicad" else None
    for f in (ses, routed):
        if f and os.path.exists(f):
            os.remove(f)
    if router == "freerouting":
        info, secs = run_freerouting(dsn, ses, minutes)
    elif router == "ora":
        info, secs = run_ora(dsn, sidecar, ses, ora, ora_args)
    elif router == "ora-kicad":
        info, secs = run_ora(preroute, sidecar, None, ora, ora_args, kicad_out=routed)
        info["router"] = "ora-kicad"
    else:
        raise SystemExit(f"unknown router {router}")
    if version:                        # e.g. the commit, when the binary reports only its crate version
        info["version"] = version
    info.update(board=name, seconds=round(secs, 1), dsn_sha256=_sha(dsn),
                date=time.strftime("%Y-%m-%d"))
    try:
        if routed:
            info["grade"] = grade(preroute, routed=routed) if os.path.exists(routed) else None
        else:
            info["grade"] = grade(preroute, ses) if os.path.exists(ses) else None
    except RuntimeError as e:          # KiCad refuses the session (seen: an empty one on a board without nets)
        info["grade"], info["error"] = None, [f"session import: {e}"]
    if info["grade"]:
        g = info["grade"]
        log(f"{name} / {router}: {secs:.0f} s, {g['drc_errors']} DRC errors, {g['unconnected_signal']} unconnected "
            f"(+{g['unconnected'] - g['unconnected_signal']} plane-net)")
    else:
        info["grade"] = None
        log(f"{name} / {router}: no session ({secs:.0f} s)")
    with open(os.path.join(out, "result.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(info, f, indent=1, sort_keys=True)
        f.write("\n")
    return info


def write_table(router_dir):
    """<router_dir>/RESULTS.md: every board's results side by side, with the reference routing's figures from the
    folder README for comparison; a result whose DSN hash no longer matches the board's DSN is marked stale."""
    rows = []
    for board_dir in sorted(d for d in glob.glob(os.path.join(router_dir, "*")) if os.path.isdir(d)):
        try:
            _name, dsn, _s, _p = board_files(board_dir)
        except SystemExit:
            continue
        sha = _sha(dsn)
        for res in sorted(glob.glob(os.path.join(board_dir, "results", "*", "result.json"))):
            with open(res, encoding="utf-8") as f:
                r = json.load(f)
            g = r.get("grade")
            stale = " (stale: DSN changed)" if r.get("dsn_sha256") != sha else ""
            if g:
                drc = ", ".join(f"{k} {v}" for k, v in g["drc"].items()) or "–"
                top = ", ".join(f"{k.rsplit('/', 1)[-1]} {v}" for k, v in list(g["open"].items())[:6])
                cells = (f"{g['drc_errors']} ({drc})", f"{g['unconnected_signal']}",
                         f"{g['unconnected'] - g['unconnected_signal']}",
                         f"+{g['added']['tracks']} tracks, +{g['added']['length_mm']} mm, +{g['added']['vias']} vias",
                         top or "–")
            else:
                cells = ("no session", "–", "–", "–", "; ".join(r.get("error") or r.get("log_tail") or [])[:120])
            extra = ""
            if r["router"] == "ora" and r.get("summary"):
                s = r["summary"]
                extra = f"; ora: routed {s.get('routed')}, failed {s.get('failed')}, converged {s.get('converged')}"
            rows.append(f"| `{os.path.basename(board_dir)}` | {r['router']} {r.get('version', '')}{stale} | "
                        f"{r['seconds']} s | " + " | ".join(cells) + f" | {' '.join(r.get('args', []))}{extra} |")
    lines = ["# Router trials", "",
             "Generated by `tools/router_trial.py --table`; do not edit. Each row: one router on one board's committed "
             "DSN (same input for every router), its session imported into the pre-route board and graded with "
             "KiCad's DRC (errors only, no schematic parity). The reference routing's figures are in README.md.", "",
             "| Board | Router | Time | DRC errors | Unconnected | Plane-net unconnected | Copper added | "
             "Most open nets | Arguments / router's own summary |",
             "|---|---|---|---|---|---|---|---|---|"] + rows + [""]
    with open(os.path.join(router_dir, "RESULTS.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("router_dir", help="a project's hardware/router folder")
    ap.add_argument("--router", choices=("freerouting", "ora", "ora-kicad"))
    ap.add_argument("--board", action="append", help="board folder name (repeat; default all)")
    ap.add_argument("--minutes", type=int, default=20, help="Freerouting budget")
    ap.add_argument("--ora", default=os.path.expanduser("~/oxr/bin/oxide-route"), help="oxide-route binary")
    ap.add_argument("--ora-arg", action="append", default=[], help="extra oxide-route argument (repeat)")
    ap.add_argument("--version-label", help="router version to record (e.g. a commit), instead of --version")
    ap.add_argument("--table", action="store_true", help="only rewrite RESULTS.md")
    a = ap.parse_args(argv)
    if not a.table:
        if not a.router:
            ap.error("--router is required unless --table")
        boards = a.board or sorted(os.path.basename(d) for d in glob.glob(os.path.join(a.router_dir, "*"))
                                   if os.path.isdir(d) and glob.glob(os.path.join(d, "*.dsn")))
        for board in boards:
            trial(os.path.join(a.router_dir, board), a.router, a.minutes, a.ora, a.ora_arg, a.version_label)
    write_table(a.router_dir)


if __name__ == "__main__":
    main()
