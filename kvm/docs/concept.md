# Concept: the architecture of a chainable HDMI 2.0 + USB 3 KVM

The owner made the decisions in the [overview](../README.md#decisions-so-far-owner-2026-12-01) on 2026-12-01. This
page is the architecture that follows from them. **Nothing here is designed, built or measured.** Part numbers are
candidates from public datasheets ([research.md](research.md#candidate-parts)), and every loss and power figure is a
desk estimate. Recheck stock at LCSC/JLC before designing around a part, and run `tools/lcsc_check.py` once the part
is in a generated netlist.

## 1. The chain

The system is a serial chain. The **base** sits at one end and holds everything the console needs: the monitor
outputs, the USB 3 hub for the keyboard, mouse and devices, power, and the controller. **Modules** plug in one after
another. Each module has 2 or 4 host ports and does one job: it takes **either** one of its own hosts **or** the
signal coming from the next module, and it passes that toward the base.

```mermaid
---
config:
  # the docs theme sets p { line-height: 28px }, which would clip the labels mermaid measured at 1.5
  themeCSS: "p { line-height: inherit; }"
  flowchart:
    wrappingWidth: 300
---
flowchart RL
  subgraph MB["module k+1"]
    direction TB
    Hb["its hosts"]
    Sb["(N+1):1 switch"]
    Rb["retimer"]
    Hb --> Sb --> Rb
  end
  subgraph MA["module k"]
    direction TB
    Ha["its hosts"]
    Sa["(N+1):1 switch"]
    Ra["retimer"]
    Ha --> Sa --> Ra
  end
  BASE["base<br/>monitors"]
  Rb -->|"bridge"| Sa
  Ra -->|"bridge"| BASE
```

*Concept sketch of one video head, with video flowing toward the base. A module's switch has its N host inputs plus
one "pass-through" input from the next module. Only the selected host's signal reaches the base. Every other module
in front of it is set to pass-through.*

Why a serial chain and not the alternatives:

| Option | Why not (for rev A) |
|---|---|
| A shared bus that every module taps | A 6 Gbps line with up to 8 stubs on it reflects at every tap. A multidrop bus does not work at HDMI 2.0 rates |
| A backplane with a fixed slot count | Clean signal paths, but you size and pay for the backplane up front, and the owner chose chained modules |
| A full KVM in every unit, cascaded through host ports | The way rack KVMs cascade ([research](research.md#prior-art)). Every unit needs its own console-side hub and outputs, and a cascaded USB hub runs into USB's limit of 5 hubs deep |
| **Serial chain, re-timed at every module** | **Chosen.** Each module is small and identical in its interfaces. A retimer at every hop resets the jitter and loss budget, so the hop count is limited by latency and power, not by eye margin |

### Hop count

With 16 hosts, the farthest host's signal crosses every module in front of it:

| Build | Modules | Most hops (retimers in the path) |
|---|---|---|
| 4 × 4-port | 4 | 4 |
| 8 × 2-port | 8 | 8 |
| mixed, e.g. 2 × 4-port + 4 × 2-port | 6 | 6 |

Each module re-times the video, so 8 hops are 8 short links in series, not one long one. The USB 3 path is
redriven, not re-timed (§3), so its jitter does add up hop by hop. Rev A measures how far it reaches.

## 2. The video path (per head)

```mermaid
---
config:
  # the docs theme sets p { line-height: 28px }, which would clip the labels mermaid measured at 1.5
  themeCSS: "p { line-height: inherit; }"
  flowchart:
    wrappingWidth: 300
---
flowchart LR
  subgraph M2P["2-port module"]
    direction LR
    A1["host 1"] --> X1["2:1"]
    A2["host 2"] --> X1
    X1 --> X2["2:1"]
    D1["next module"] --> X2
    X2 --> R1["retimer"]
  end
  subgraph M4P["4-port module"]
    direction LR
    B1["host 1"] --> Y1["2:1"]
    B2["host 2"] --> Y1
    B3["host 3"] --> Y2["2:1"]
    B4["host 4"] --> Y2
    Y1 --> Y3["2:1"]
    Y2 --> Y3
    Y3 --> Y4["2:1"]
    D2["next module"] --> Y4
    Y4 --> R2["retimer"]
  end
```

*Concept sketch of one head. The 2:1 blocks are passive HDMI 2.0 muxes (candidate TI TS3DV642), and the retimer
is the candidate TI TMDS181. The pass-through input always goes through the last mux only, so the chain adds one
mux and one retimer per hop. Hosts on a 4-port module cross three muxes before their retimer.*

* **Passive muxes, then one retimer per module.** The candidate mux, TI TS3DV642, is a 12-channel 2:1 mux whose
  datasheet lists HDMI 2.0 4K60 as an application, with a typical −3 dB bandwidth of 6.9–7.5 GHz. The candidate
  retimer, TI TMDS181, is a 6 Gbps HDMI 2.0 TMDS retimer. Both have full public datasheets, so the schematics can
  be published and checked. Integrated HDMI 2.0 switch chips (Lontium, ITE) would save parts, but they publish only
  product briefs (§10, [research](research.md#why-not-an-integrated-hdmi-switch)).
* **Why not a retimer on every input.** One retimer per host input would give every host the cleanest path, but it
  costs 2–4 more retimers per head per module. The 4-port module's three-mux path is the worst case in the budget
  (§8), so rev A tests it first.
* **Head 2** is the same circuit again. A 1-head build leaves out head 2's muxes, retimer and HDMI receptacles (an
  assembly variant), but the bridge always carries both heads so any mix of modules works.
* **Monitor side.** The base re-times once more (a TMDS181 per head) before its HDMI outputs, so the monitor cable
  is driven by a fresh transmitter and not by the last bridge.

## 3. The USB path

```mermaid
---
config:
  # the docs theme sets p { line-height: 28px }, which would clip the labels mermaid measured at 1.5
  themeCSS: "p { line-height: inherit; }"
  flowchart:
    wrappingWidth: 300
---
flowchart LR
  DEV["keyboard, mouse,<br/>USB 3 devices"] --> HUB["base: USB 3 hub<br/>(VL817 class)"]
  HUB -->|"hub upstream port<br/>SS TX/RX + USB 2"| L1["bridge"]
  L1 --> RD["module: USB 3<br/>redriver"]
  RD --> MX["(N+1):1<br/>SS mux + USB 2 mux"]
  MX --> HB["host USB-B<br/>(selected)"]
  MX -->|"pass-through"| L2["bridge to<br/>next module"]
```

*Concept sketch. The hub sits on the base, and its **upstream** port is what travels down the chain to the selected
host's USB-B socket. The devices stay on the hub's downstream ports and never move.*

* **Switched upstream, one hub.** Only one hub is ever between the host and a device, so USB's tier limit never
  comes into play however long the chain gets.
* **SuperSpeed:** a 2:1 USB 3 mux tree (candidate TI HD3SS3212, a passive 2-channel 2:1 mux rated to 10 Gbps)
  plus one USB 3 redriver per module (candidate TI TUSB522P, a 5 Gbps dual-channel redriver, about 98 mA active).
* **USB 2 (D+/D−)** switches on its own analog mux tree (candidate TS3USB221 class). USB 2 has to work over the full
  chain even if SuperSpeed does not, because that is how USB fails gracefully: a USB 3 device that cannot train a
  SuperSpeed link falls back to high speed (480 Mbit/s) over D+/D−.
* **The owner accepted re-enumeration.** On a switch the hub's upstream port moves to another host, so that host
  sees a hub appear and enumerates it (about 1–2 s; to be measured). Instant keyboard switching would need HID
  emulation, which the owner did not pick.
* **Risk:** redrivers do not reset jitter. Eight redriven hops are unproven, so rev A measures the reach with the
  hop-emulator bridge (§9). If it falls short, rev B adds USB 3 retimers or caps the chain length for SuperSpeed.

## 4. EDID, HPD, DDC and HDCP

Switching HDMI well is mostly about the low-speed lines. The scheme:

1. **Every host port always sees a monitor.** Each host port has its own 256-byte EDID EEPROM. The base reads the
   monitor's EDID at power-up and on a monitor hot-plug, and sends it down the chain; each module MCU writes it into
   its ports' EEPROMs. A host that is not selected still sees the same monitor with the same EDID, so it does not
   rearrange its desktop when you switch away.
2. **The selected host talks to the real monitor.** For the selected port, a bus switch disconnects that port's
   EEPROM and passes DDC through the chain to the monitor. HDCP (I2C address 0x74) and SCDC (0x54) must reach the
   sink: HDMI 2.0 above 3.4 Gbps needs the source to set scrambling and the clock ratio in the sink's SCDC
   registers. Because the EDID it reads there is the same one it read from the EEPROM, the host sees no change.
3. **HPD is held high on every port** (the host thinks the monitor is always connected), and **pulsed low on the
   newly selected port** (100 ms or more; to be tuned) so the host redoes its link setup: it reads the EDID, writes
   SCDC and re-authenticates HDCP. An EDID-emulator vendor notes that a 4K60 link needs the SCDC handshake again
   after a replug, and a user report points to an HPD pulse as the fix for a host that read a stale EDID
   ([research](research.md#prior-art)). Rev A tests it.
4. **CEC** is passed through on head 1 only (one wire, multi-drop by design). The base's MCU can also use it to wake
   the monitor.

DDC runs at 100 kHz over up to 8 hops of passive switches. The rev A design has to buffer it, since every hop adds
capacitance. That is either the retimer's DDC feature (the TMDS181 datasheet describes DDC configurations; which one
applies is a phase 2 decision) or a buffer per hop (PCA9517 class).

## 5. Control

```mermaid
---
config:
  # the docs theme sets p { line-height: 28px }, which would clip the labels mermaid measured at 1.5
  themeCSS: "p { line-height: inherit; }"
---
flowchart LR
  REM["wired remote /<br/>footswitch jack"] --> ESP
  SEL["selector buttons<br/>status LEDs"] --> ESP
  ESP["base<br/>ESP32-S3<br/>I2C master"] -->|"I2C + ENUM + INT"| MCU1["module 1 MCU<br/>STM32G0 class"]
  MCU1 -->|"I2C (shared) + ENUM out"| MCU2["module 2 MCU"]
  MCU1 --- P1["buttons, LEDs,<br/>muxes, EEPROMs, HPD"]
  MCU2 --- P2["buttons, LEDs,<br/>muxes, EEPROMs, HPD"]
```

*Concept sketch of the control plane.*

* **Base controller: ESP32-S3**, the caliper's MCU family, so the pin-contract tooling (`nets.py`, `gen_pins.py`,
  `check_contract.py`) carries over. Its radio stays unused in rev A (the owner did not pick network control), but it
  leaves the door open.
* **Module controller: a small STM32G0 class MCU.** It sets the mux selects, retimer and redriver modes, drives the
  per-port LEDs and HPD, reads the per-port buttons, writes the EDID EEPROMs, and raises a shared interrupt line when
  a button is pressed.
* **Bus:** one shared I2C bus down the chain (modules sit centimetres apart, so plain I2C with a sensible pull-up is
  enough; rev A checks the edge rates with 8 modules' capacitance).
* **Auto-addressing:** an `ENUM` daisy line. The base asserts `ENUM` to module 1, which takes the first free address
  and then asserts its `ENUM_OUT` to the next, and so on. Modules need no DIP switches and can be reordered.
* **Switching** is a message from the base: "select host k" becomes "pass-through" on every module before k's, and
  "host j" on k's module. A button press on a module goes to the base first, so the base always owns the state.
* **The remote jack** (3.5 mm TRS) takes a footswitch or a small button pad: next host, previous host, or a resistor
  ladder for direct selection.

## 6. Power

| Rail | From | Feeds |
|---|---|---|
| `VBUS_PD` | USB-C PD sink on the base (candidate CH224K, asking for 20 V) | the base's bucks, and `VLINK` down the chain |
| `VLINK` (9–20 V) | the base, through the bridges | each module's own bucks |
| `+5V` | base buck | the hub's downstream ports (with current-limited switches), monitor HDMI pin 18 |
| `+3V3`, core rails | local bucks on each board | MCUs, muxes, retimers, redrivers |

The budget from datasheet maxima (phase 2, 2026-12-01; the schematics' figures, to be replaced by measurement in rev A,
see [SPEC §3](../hardware/design/SPEC.md)):

| Load | Figure |
|---|---|
| Module, 2 heads: 2 × TMDS181 at 0.92 W each, redriver, switches, MCU, LEDs | about 2.3 W (2.7 W from `VLINK`) |
| 8 modules | about 22 W |
| Base (2 retimers, hub, ESP32-S3, monitor +5V) | about 4 W |
| USB downstream ports, 4 × 0.5 A at 5 V | 10 W |
| **Total, worst case** | **about 38 W**: a **60 W (20 V, 3 A)** PD supply |

The first desk estimate (33 W, a 45 W supply) assumed 0.3 W retimers and 0.9 A ports. The TMDS181's maxima are three
times that, and rev A offers 0.5 A per downstream port instead. At 20 V the chain's 22 W is 1.1 A, which the link's
three `VLINK` contacts (about 1.1 A each) carry.

## 7. The link and the bridge

Modules sit side by side. Each board (base and modules) has a **vertical card-edge slot** at each side it links on.
A small **passive bridge PCB** with two gold-finger tabs plugs down into the slots of two neighbouring boards, the way
an SLI bridge joins two graphics cards. The bridge is copper only: no parts, so it is cheap and cannot fail
electrically.

* **Candidate slot:** a PCIe x8 card-edge connector (98 contacts, 1 mm pitch; PCIe Gen 3 connectors are designed for
  8 GT/s). LCSC lists 98-position x8 parts, but whether a vertical SMT one is stocked is a phase 1 check
  ([research](research.md#link-connector)).
* **Signals on one link** (the pinout is fixed once, in `nets.py`, and checked on every board):

| Group | Signals | Count |
|---|---|---|
| Head 1 TMDS | D0, D1, D2, CLK pairs | 8 |
| Head 2 TMDS | D0, D1, D2, CLK pairs | 8 |
| USB 3 | SS TX pair, SS RX pair | 4 |
| USB 2 | D+, D− | 2 |
| Head sideband | DDC SCL/SDA, HPD, +5V detect per head; CEC on head 1 | 9 |
| Control | I2C SCL/SDA, ENUM, INT_N | 4 |
| Power | `VLINK` (several contacts) | 6–8 |
| Ground | between pairs and as returns | the rest |

  22 high-speed contacts plus about 23 low-speed and power contacts leave a 98-contact connector room for a
  ground contact between every pair.
* **The hop emulator.** A second bridge design with long, loss-matched traces stands in for several hops' worth of
  bridge and board loss, so rev A can test the chain's reach with only a few modules on the bench.

## 8. Signal-integrity budget (desk estimate)

HDMI 2.0 at 6 Gbps has its Nyquist frequency at 3 GHz. Per hop, the worst path (a host on a 4-port module, three
muxes deep) adds up roughly like this. These are **estimates for planning**, to be replaced by datasheet curves in
phase 2 and by measurement in rev A:

| Element at 3 GHz | Loss estimate | Basis |
|---|---|---|
| Host HDMI cable (2 m) | 4–6 dB | typical HDMI 2.0 cable, before the board |
| Receptacle + ESD | about 0.5 dB | low-capacitance HDMI ESD parts |
| Three TS3DV642 in series | about 3–4.5 dB | 1–1.5 dB each, read off a −3 dB bandwidth of 6.9 GHz; to be checked against the datasheet's insertion-loss plot |
| 100–150 mm of 100 Ω differential trace on FR-4 | about 1–2 dB | roughly 0.25 dB per 25 mm at 3 GHz on standard FR-4 |
| **Total into the retimer** | **about 9–13 dB** | must fit the TMDS181's input equaliser range (phase 2 reads the datasheet's EQ figures) |
| Pass-through path (bridge + one mux + traces) | about 3–4 dB | far inside the budget, so the chain is not the hard part |

The conclusion for the design: **the host side of a 4-port module is the tightest path**, not the chain. Phase 2 keeps
those mux trees short and on one layer. If the budget still does not close, the fallback is a retimer on each half of
the tree (two 2:1 groups, each re-timed, before the last 2:1).

## 9. Risks

| Risk | Why it matters | What rev A does |
|---|---|---|
| 4K60 over the 4-port module's mux tree | The tightest loss budget (§8) | Bench test at 594 MHz TMDS clock with a long host cable. The fallback is described in §8 |
| SCDC and HDCP after a switch | A host that does not redo SCDC shows a blank 4K60 screen | The HPD pulse on select (§4). Test on Windows, macOS and Linux hosts and on several monitors |
| USB 3 over 8 redriven hops | Jitter adds up hop by hop | The hop-emulator bridge. If it falls short: USB 2 still works, and rev B adds USB 3 retimers |
| DDC over 8 hops | Capacitance and rise times | A buffer per hop, measured with 8 modules' worth of load |
| Card-edge slot SI at 6 Gbps | Not characterised for this use | Measure through the bridge, and check the slot's datasheet for any SI data |
| High-speed layout in this toolchain | No differential-pair routing, no length rules, and 2 or 4 layers only today | Phase 1 adds them, with tests, before any KVM board is laid out |
| Assembly cost | About 8–12 high-speed QFNs per 4-port, 2-head module | A BOM and cost pass in phase 4. The 1-head variant halves the video parts |
| HDMI licensing | Selling HDMI products needs an HDMI adopter licence | Not an issue for an open design built for one's own use. The docs say so |

## 10. Decisions taken in this concept (beyond the owner's)

| Decision | Why |
|---|---|
| Parts with full public datasheets only | An open, generated design must publish schematics that anyone can check. Lontium and ITE HDMI 2.0 switches publish only product briefs, which mark their full documents confidential ([research](research.md#why-not-an-integrated-hdmi-switch)) |
| One retimer per module per head, passive muxes in front | Resets the budget at every hop with the fewest retimers |
| The hub on the base, its upstream port switched | One hub tier, however long the chain |
| A passive bridge on vertical card-edge slots | Cheap, robust, no parts on the link, and reorderable modules |
| A 6-layer board for the modules and the base | Two ground-referenced routing layers for the pairs and a solid ground under every pair. Phase 1 makes the toolchain handle it |

## 11. Rev A plan

| Phase | What | Gate |
|---|---|---|
| 0 | This concept and the research | docs build, link check |
| 1 | Toolchain: 6-layer boards, stack-up as data, differential-pair net classes, a `.kicad_dru` rules generator, scripted pair routing with length matching, exposed-pad and card-edge footprints, assembly variants, a cross-board link-contract check | `pytest tools/tests`, caliper netlists unchanged |
| 2 | `SPEC.md`, `nets.py` and wired schematics for the base, 2-port module, 4-port module and the two bridges | wiring check, ERC, pin and link contracts |
| 3 | Layout and routing | DRC with schematic parity and the pair rules |
| 4 | Release: Gerbers, BOM, CPL | jlcplace check (no red rows), LCSC check |
| 5 | Printed cases, clash checks, docs and renders | clash check, docs build |

Firmware beyond the generated pin headers and the control-protocol spec is the next round.
