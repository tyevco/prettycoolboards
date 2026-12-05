# oxide-route: findings from real boards (prettycool KVM base, caliper slider)

You are working on **oxide-route** (`ora`), branch `claude/oxide-route-pcb-autorouter-ffwode`. The findings below
come from trial runs at commit `3d00a08` (findings 1-8 on the KVM base, 9-15 on the caliper slider). Within each
board they are in priority order; the highest overall are 1, 9, 11, 12 and 2. Fix them each with a test in the crate it touches,
and keep `cargo test --workspace` and `cargo clippy --workspace --all-targets -- -D warnings` clean.

## Status at `99b76b2` (2026-12-04)

Re-run on the committed router test boards with `tools/router_trial.py`. Results are in
`caliper/hardware/router/RESULTS.md` and `kvm/hardware/router/RESULTS.md`; `ora` reads the DSN, `ora-kicad` reads
the pre-route `.kicad_pcb` through ora's own KiCad reader, and both use `--optimize`.

* **Through the DSN** nothing changed from `3d00a08`:
  * the slider still routes nothing (finding 9: keepout windows; "polygons have no holes" is gap 4 in ora's own
    `docs/architecture.md`);
  * the KVM base still fails 84 connections, every one reported as "no path".
* **Through the KiCad reader**:
  * The slider routes completely: 11 s, 0 KiCad DRC errors, 0 signal connections open (1 GND item). Freerouting,
    given 20 minutes on the same board, leaves 23 open.
  * The KVM base has **16 KiCad DRC errors, 12 of them shorts**. They are all at one spot: an RT_OE via 0.2 mm from
    a +3V3 via at (93.4, 70.4) mm, with RT_OE crossing LOC_SDA on In3 next to it. This looks like finding 12
    (conflicting routes committed when negotiation does not converge).
  * The base also has one **hole-clearance** error: VBUS_PD on F.Cu passes too close to J1's NPTH mounting hole at
    (38.1, 36.3) mm. NPTH holes are not treated as obstacles with clearance.
  * The base still leaves 84 connections open (+1V2, +3V3, +1V1_HUB, +3V3_HUB, +5V and a few control nets: the
    split-plane islands, finding 3).

## The test board

The KVM base from `tyevco/prettycoolboards` (`kvm/hardware/design/pcb_base.py`). It is 140 × 80 mm with 167 parts,
988 pads, 211 nets and 6 copper layers:

* **Layers:** F.Cu / In1 GND / In2 (split plane: +3V3, +1V2 and +5V islands) / In3 signal (stripline pairs) /
  In4 GND / B.Cu.
* **Pre-routed:** 36 differential pairs (HDMI 2.0 TMDS, USB 3, USB 2), locked (`(type fix)`), plus the GND fan-out
  vias.
* **Net classes** in the DSN:
  * `kicad_default`: 0.12 mm width, 0.15 mm clearance.
  * `HDMI`: 0.13 mm. `USB3` and `USB2`: 0.15 mm.
  * `Supply`: 0.4 mm. `Power`: 1.0 mm, with `(circuit (use_layer F.Cu B.Cu))`.
  * `Ground`.
  * The DSN clearances carry a +10 µm margin.
* **Sidecar** (`constraints.toml`) supplies the per-layer pair geometry:
  * HDMI: 0.13 / 0.18 mm on the outer layers, 0.125 / 0.325 mm on In3.
  * USB: 0.15 / 0.15 mm on the outer layers, 0.15 / 0.30 mm on In3.
  * In1, In2 and In4 are declared as GND planes.

Command used:

```sh
ora --json load gnd.dsn --constraints kvm.toml --route --ses out/gnd.ses --log-format json
```

The session was then imported into the board with KiCad 10.0.8's importer (`ImportSpecctraSES`) and graded with
`kicad-cli pcb drc`.

## What already works well (keep it that way)

| | Freerouting 2.1.0 | ora |
|---|---|---|
| Time | 45 min | **4 min 46 s** (0.2 mm grid), 4 min (0.1 mm) |
| Open connections after routing | 249 | **84** (0.2 mm), 78 (0.1 mm) |
| KiCad DRC errors after `.ses` import | 0 | **0** |
| Locked pre-routes disturbed | 0 | 0 of 1,930 |

* Everything else checked out:
  * 3,012 of 3,016 new segments are multiples of 45°;
  * the class widths were applied (1.0 / 0.4 / 0.12 mm);
  * `wire_keepout` was honoured.
* Loading, DRC and the SVG render take about 40 ms. Peak memory while routing is about 1 GB.

## Findings, by priority

### 1. `(circuit (use_layer …))` is ignored (high: puts copper on the wrong layers)

`router-dsn/src/dsn.rs` around line 292 reads `use_via` from a class's `circuit` but not `use_layer`. The Power
class allows F.Cu and B.Cu only, yet ora put **62 segments of 1 mm power track on In3**: +5V 38, VBUS_PD 22,
VLINK 2. In3 is the stripline layer for the high-speed pairs, and one +5V trunk runs the full width of the board
on it.

* Parse `use_layer` and store it as an allowed-layer set per class.
* Apply it in the router's layer list, in the A* moves and in the via spans.
* Also allow it in `constraints.toml` (for example `layers = ["F.Cu", "B.Cu"]` on a class).
* Test: a two-net board where the shortest path is on an inner layer the class does not allow. The route must stay
  on the allowed layers, or fail.

### 2. A pair without a gap falls back to two plain nets without a warning (high)

Name inference finds `USB_DP` / `USB_DN`, which is correct. Its class (`kicad_default`) has no `diff_pair_gap`, so
`ribbon_on` fails ("class has no diff_pair_gap on this layer") and `route_pair` falls back to routing it uncoupled
(`pair.rs` around line 426).

* The result was 61.6 mm across three layers with **no coupled stretch at all**.
* The summary's `route.pairs` was empty.
* The "routed uncoupled (…)" note was never logged.
* Expected:
  * a `warn!` per pair that falls back, with the reasons;
  * the pair listed in `route.pairs` with `coupled: false`;
  * the load step warning about an inferred pair whose class has no pair gap.
* Optional: a `--strict-pairs` option that turns the fallback into a failure.

### 3. A plane layer can only carry one net (medium: blocks connecting pins to split-plane islands)

`[[stackup.layers]]` takes `net = "GND"` for the whole layer. Real boards split a plane into islands of several
nets. Here In2 has +3V3, +1V2 and +5V islands, and most of the 71 open power connections are pins that should
drop a via onto their island.

* Support several regions per plane layer, each with a polygon and a net, in the sidecar.
* Read them from DSN `(plane NET (polygon LAYER …))` shapes where present.
* Treat a via inside its own net's region as reaching that net.
* Treat the other regions as obstacles to that net.

### 4. Failures carry no location (medium)

Every failure in `route.failed` reads `NET: no path`. Add:

* the two terminals: pad names (`U210-12`) and coordinates;
* the layer set that was tried;
* the deepest reason seen, such as blocked by keepout, blocked by locked copper of net X, out of iterations, or no
  allowed layer.

A JSON list of `{net, from, to, xy, reason}` lets a user plot the failures or fix the placement.

### 5. `converged: true` with 84 failures reads as success (low)

`converged` means no conflicts remain among what was routed. Add `complete: bool` (no failures), or report
`converged` together with the failed count in the final log line, so a script can't mistake one for the other.

### 6. Where ora's DRC disagrees with KiCad's (medium: false positives hide real errors)

On the same board KiCad reports 0 errors; ora reported 818 without the sidecar and 258 with it. The causes:

* **Class width treated as a minimum.** 169 hits, such as "track width 0.25 < 0.30 (Ground on F.Cu)". In KiCad a
  net class width is the default for new tracks; the minimum is the board rule (`min_trace_width_nm`). Flag a track
  only below the board minimum, or below an explicit per-class minimum.
* **Pads of one footprint checked against each other.** About 50 hits, such as U120-6 against U120-7 at
  0.149 mm < 0.16 mm on a 0.5 mm pitch part. KiCad and Freerouting leave those to the footprint. Skip pad-pad
  pairs with the same component (or make it optional).
* **Duplicate pad names.** KiCad's DSN export names repeated pad numbers `49@1`, `49@2` and so on: the thermal vias
  of an exposed pad, or the USB-C shield pins `SH@1…`. With the net absent from the DSN they showed up as 124
  "short between pad U210-49 (<no net>) and pad U210-49@13". Treat `N@k` as the same pin as `N` when matching
  pins, and never report pads of one pin as a short.
* **No rounding tolerance.** "clearance 0.1498 < 0.1500" between P and N on diagonal segments, with the DSN at
  resolution `um 10`. Add an epsilon of about 1 µm, as KiCad does.
* **Pair halves checked with ordinary clearance.** Before the sidecar, P against N of a pair was checked with the
  class clearance (0.15 < 0.16). Check the space between the two halves of a pair against `diff_pair_gap` minus
  tolerance where the class has one, and otherwise not at all.

Test: a fixture board for each of these that KiCad passes, which ora's DRC must pass too.

### 7. Command-line tool (low)

* **Truncated DRC output.** `router-cli/src/main.rs:316` logs only 20 violations, and `report.rs:44` keeps 10
  samples. Add `--drc-json FILE` to write the full list, with kind, items, nets, layer and position.
* **Plane-net warning.** The sidecar warns "plane `In1.Cu` carries net `GND`, which is not in the design" when the
  DSN has left out the plane net on purpose, which is normal for Freerouting-style exports. Downgrade it to info,
  or accept the plane net as implicit.
* **Route results missing from the console log.** Failures and pair notes appear in the console log only as
  warnings without a `kind` field. Add `kind = "unrouted"` and `kind = "pair"` so they can be filtered like DRC
  rows.

### 8. Later passes get much slower (investigate)

Pass times at 0.2 mm, in seconds (the `elapsed_ms` of each "negotiation pass" line; they add up to the 286 s
total): 2.9, 4.4, 21.6, 23.7, 110.7, 122.7, 0.1.

* Passes 5 and 6 reroute only 113 and 93 connections, yet take 40 times as long as pass 1, which rerouted 287.
* The 0.1 mm grid shows the same pattern: 2.8, 3.9, 19.1, 20.1, 96.1, 97.0 s.
* The times jump every second pass. That fits `boost` being multiplied by 4 after a connection has failed in both
  directions, but that is a guess.

Profile where the time goes (probably A* searches on connections that cannot be routed, such as power nets with no
allowed path), and consider capping the A* node expansions per connection per pass, or giving up early on a
connection that has failed with the same reason several times.

## Second board: caliper slider (4 layers, 135 parts, 158 connections)

Setup:
* The committed board with its unlocked copper and post-route pours removed: 656 locked items kept, GND_PLANE on In1
  kept unfilled, every rule area kept.
* The `CAP_EL_*` electrode nets dropped (their locked copper becomes keep-outs), plus the board's own router
  keep-outs.

| Run | Time / RSS | Result | KiCad DRC after import |
|---|---|---|---|
| DSN as exported | 0.09 s | 0 routed, 158 failed, `converged: true` | – |
| Windowed keepouts removed, multi-point path keepouts split, GND and CAP_EL dropped, 0.2 mm grid | 4.5 s / 79 MB | 158/158 | 238 clearance errors |
| Same, but GND kept with In1 as its plane, 0.2 mm grid | 6.6 s / 86 MB | 158 routed, "failed 0", 2 conflicts through 30 passes | 1 short (tracks_crossing) |
| Same, but GND kept with In1 as its plane, 0.1 mm grid | 10.5 s / 155 MB | 158/158, converged in 11 passes | **0 violations** |

On the best run:
* Every class width and via size is right, nothing went on the plane layer, and every new segment is at a multiple
  of 45°.
* It used 1906 mm of track and 223 vias; the committed Freerouting + finish_route route used 2034 mm and 235.
* One bundle of about 6 nets detours roughly 60 mm around the board edge on B.Cu.

### 9. Keepout windows are ignored (high: the board routed nothing)

`router-dsn/src/dsn.rs:134` `parse_keepout` → `find_shape` takes only the first shape. KiCad writes an edge-band
rule area as an outline polygon with a `(window …)` hole, so the whole board became a keepout (1,321 Keepout DRC
hits on load). Subtract windows from the keepout shape: a polygon with holes, or the ring split into pieces.

### 10. A multi-point path keepout becomes its convex hull (medium)

`router-dsn/src/load.rs:155-160` warns "multi-segment path approximated by its convex hull". Three-point paths
(a dropped net's routed copper, written as keep-outs) turn into large triangles that block real channels. Split a
path into one 2-point capsule per segment.

### 11. Keepouts are checked with zero clearance (high: real DRC errors after import)

`router-core/src/board.rs` ~1119-1125 tests keepouts by intersection only. Freerouting keeps the class clearance
from keepouts, and the common flow of turning a dropped net's copper into keepouts depends on it. ora's tracks ended
up touching the dropped nets' vias and tracks: 238 KiCad clearance errors. Inflate keepouts by the routed net's
clearance on that layer.

### 12. Conflicting routes are committed when negotiation does not converge (high: a real short)

`router-engine/src/pathfinder.rs` ~357-372 commits every route, and `failed` is filled only when there is no path
(~395). After 30 passes with 2 conflicts left, both routes were committed and reported as `routed 158, failed 0`.
KiCad found a short. When conflicts remain, rip up the losing routes and report them as failed with the reason
"unresolved conflict with NET".

### 13. A plane net's SMD pads get no via or stub without `--fanout` (medium)

`access.rs:36` `is_plane_net` filters them out at `pathfinder.rs:236`. Six GND pads stayed unconnected (U10 pad 64,
J50 pad 8, U60 pads 2/3, U61 pad 8), with routed and failed both 0 for them and only "incomplete_nets 1" in the
ratsnest. Drop a via from each such pad to its plane, the way `--fanout` does for BGA power balls, or at least
report them.

### 14. Pair naming and failure text (low)

* `_DP` / `_DM` (USB's own naming) is not inferred (`router-core/src/board.rs:958`). Add it to the suffix list.
* When a pair's ribbon fails, the uncoupled fallback reports "P leg unroutable" for both nets, even though it
  explains the ribbon failure well ("F.Cu: no ribbon path; In2.Cu: breakout blocked; B.Cu: leg blocked after
  mitring").

### 15. Wasted passes on a fully blocked board (low)

With every net failing it still ran 6 identical passes (rerouted 157, conflicts 0). Stop when a pass changes
nothing. Minor: an empty board's summary shows `length_mm: -0.0`.

On this board several of the KVM findings came up again:
* `converged: true` with failures;
* failures that say only "no path";
* class width treated as a minimum;
* `N@k` duplicate pads reported as shorts;
* clearance checked between pads of one footprint;
* no rounding tolerance (USB_DP / USB_DM at 0.1596 < 0.16).

The later-pass slowdown did not show up (every pass took 0.1–1.5 s). The USB pair had a pair gap, and its fallback
to uncoupled routing was reported rather than silent.

## Not ora's problem (for context)

* The DSN declares only one via padstack (0.45 / 0.25 mm), so power nets got small vias. That comes from the
  board's own export, and is being fixed on the prettycoolboards side.
* About 293 of the unconnected items after import are GND pads that the plane pours connect later in that flow.

## Test inputs

Ready-made boards in `tyevco/prettycoolboards` (main): `kvm/hardware/router/` and `caliper/hardware/router/`,
generated by `hardware/design/export_dsn.py`. Each folder's README.md lists the boards with their figures. Per board:

* `<board>.dsn`: the pre-route state, with GND kept in the DSN;
* `<board>.constraints.toml`: stack-up and planes, layer-aware classes, explicit pairs;
* `<board>-preroute.kicad_pcb`: the board to import a `.ses` back into, then grade with `kicad-cli pcb drc`;
* `<board>-reference.dsn`: the committed routed board exported the same way. Its wiring is the known-good routing
  (0 KiCad DRC errors, 0 unconnected) to compare a result against.

| Board | Layers | What there is to route | Reference |
|---|---|---|---|
| `kvm/base` | 6 | the full test: 36 locked pairs, ~287 connections, Power class limited to F.Cu / B.Cu, In2 split into supply islands (wire keep-outs off the islands) | none yet |
| `kvm/bridge`, `kvm/bridge-hop` | 6 | passive gold-finger bridges: the pairs are locked; the GND stitching vias and VLINK links are left to the router | yes |
| `caliper/slider` | 4 | 158 connections, the edge-band keepout with a window, CAP_EL nets dropped as keep-outs | yes (Freerouting + finish_route) |
| `caliper/scale` | 2 | no nets (a load test only) | trivial |

## Done when

* The caliper slider DSN, exactly as KiCad exports it, routes with 0 KiCad DRC errors.
* The KVM base routes with power held to its allowed layers.
* Every pair is either coupled or reported as uncoupled with its reasons.
* Failures carry their locations.
* ora's DRC agrees with KiCad's on a board KiCad passes.
