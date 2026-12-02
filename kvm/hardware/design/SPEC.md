# PrettyCool KVM rev A: specification

The architecture of record for the KVM boards, with `nets.py` (the link pinout, the MCU pin maps, the I2C map and the
select trees). The sheet modules in `sheets/` implement it; `build.py` generates the KiCad projects, and
`check_contract.py` and `tools/link_contract.py` check the netlists against `nets.py`.

> **Status (2026-12-01): schematics (phase 2).** The five boards are captured as schematics that pass the wiring
> check and ERC. Nothing is laid out, built or measured. Part choices are from datasheets; LCSC codes left blank in
> the BOM fields are not checked yet (§12).

## 1. Product and boards

One console (one or two monitors, a USB 3 hub with four ports) switches between up to 16 hosts. Each host connects
with an HDMI cable per head and a USB-B 3.0 cable. The console is the **base**; hosts plug into **modules** of 2 or
4 ports, chained to the base and to each other by passive **bridges**.

| Board | Project | What it carries |
|---|---|---|
| Base | `base` | USB-C PD sink (20 V), the `VLINK` switch, bucks, ESP32-S3 controller, selector buttons and remote jack, two TMDS181 retimers to the monitor connectors, the VL817 USB 3 hub with four type A ports, one link slot |
| 2-port module | `module2` | Two host ports (HDMI per head + USB-B), the (2+1):1 select trees, a TMDS181 per head, the TUSB522P redriver, STM32G0B1 controller, EDID EEPROMs, a button and LED per port, two link slots |
| 4-port module | `module4` | The same sheets with four host ports: (4+1):1 trees |
| Bridge | `bridge` | Two gold-finger tabs, straight through |
| Hop-emulator bridge | `bridge-hop` | The bridge's netlist; its layout adds long pairs to stand in for several hops (phase 3) |

Head 2 is an assembly variant: its parts carry `Variants = 2H` (`tools/fab.py`). A one-monitor build leaves them
off. The link carries both heads either way.

The chain holds up to 16 hosts: for example four 4-port modules, or eight 2-port modules. The longest chain has 8
hops: hosts on the last module cross every module between it and the base.

## 2. Signal flow

```
 host HDMI ──┐                                  ┌── module N+1 (DN_ link)
 host HDMI ──┼─ TS3DV642 select tree ─ TMDS181 ─┼── upstream link ── ... ── base TMDS181 ── monitor
             └──────────────────────────────────┘
 host USB-B ─┬─ HD3SS3212 / TS3USB221A trees ─ TUSB522P ── upstream link ── ... ── VL817 hub ── devices
             └── DN_ link (module N+1)
```

Every module selects one of its own hosts or the downstream link (`nets.mux_tree`, `nets.select_lines`) and drives
the result upstream. Video is retimed at every hop. USB 3 is redriven at every hop; USB 2 passes through passive
switches.

## 3. Power

### 3.1 Tree

| Rail | Made by | Feeds |
|---|---|---|
| `VBUS_PD` | USB-C on the base, CH224K asks for 20 V (CFG1 open) | base `+3V3` buck, the `VLINK` switch |
| `VLINK` | AO3401A P-FET on the base, enabled by the ESP32 once PG reports 20 V | the base `+5V` buck, every module through the bridges |
| `+3V3` (base) | TPS54302 from `VBUS_PD` (runs at 5 V too: the ESP32 can report a failed negotiation) | ESP32, base retimers' VCC, DDC taps |
| `+5V` (base) | TPS54302 from `VLINK`, 4.95 V | VL817 (its own 1.1 V buck and 3.3 V LDO), four TPS2051C port switches, monitor +5V (through a Schottky) |
| `+1V2` (base, modules) | TLV62569 from `+3V3` | TMDS181 VDD |
| `+3V3` (module) | TPS54302 from `VLINK` | everything on the module |

### 3.2 Budget (datasheet maxima; to be measured in rev A)

| Load | Figure |
|---|---|
| TMDS181 at 6 Gbps | VCC 150 mA × 3.3 V + VDD 350 mA × 1.2 V = 0.92 W each |
| Module, 2 heads: 2 × TMDS181, TUSB522P (~0.3 W), switches, MCU, EEPROMs, LEDs | about 2.3 W, about 2.7 W from `VLINK` after the bucks |
| 8 modules (worst chain) | about 22 W: 1.1 A at 20 V through the base's slot (3 `VLINK` contacts) |
| Base: 2 × TMDS181, VL817 (~0.8 W), ESP32-S3, monitor +5V (2 × 55 mA) | about 4 W |
| USB downstream ports, 4 × 0.5 A at 5 V | 10 W |
| **Total, worst case** | **about 38 W**: a **60 W (20 V, 3 A)** USB PD supply |

The concept's 33 W / 45 W desk estimate assumed 0.3 W retimers; the TMDS181's maxima raise it. The downstream ports
offer 0.5 A each (USB 2 level), not USB 3's 0.9 A: enough for keyboards, mice and most dongles, and it keeps the
`+5V` buck at 3 A.

## 4. The link

A vertical PCIe x8 card-edge slot (98 contacts, 1.0 mm pitch, A1-A49 / B1-B49, key between positions 11 and 12) on
each side of each board, and a bridge with a gold-finger tab at each end. The pinout is ours (`nets.LINK_PINS`).
Every high-speed pair sits between grounds, and each side ends in a block of grounds.

| Pos | A side | B side |
|---|---|---|
| 1-3 | `VLINK` | `VLINK` |
| 4 | `GND` | `GND` |
| 5 | `SCL` | `H1_SCL` |
| 6 | `SDA` | `H1_SDA` |
| 7 | `INT_N` | `GND` |
| 8 | `ENUM` | `H2_SCL` |
| 9 | `GND` | `H2_SDA` |
| 10 | `H1_HPD` | `H2_HPD` |
| 11, 12 | `GND` | `GND` |
| 13, 14 | `H1_D0_P`, `H1_D0_N` | `H2_D0_P`, `H2_D0_N` |
| 17, 18 | `H1_D1_P`, `H1_D1_N` | `H2_D1_P`, `H2_D1_N` |
| 21, 22 | `H1_D2_P`, `H1_D2_N` | `H2_D2_P`, `H2_D2_N` |
| 25, 26 | `H1_CK_P`, `H1_CK_N` | `H2_CK_P`, `H2_CK_N` |
| 29, 30 | `SS_TX_P`, `SS_TX_N` | `SS_RX_P`, `SS_RX_N` |
| 33, 34 | `USB_D_P`, `USB_D_N` | `GND` |
| all others (15, 16, 19, 20, 23, 24, 27, 28, 31, 32, 35-49) | `GND` | `GND` |

* **Names are per hop.** On a module the upstream slot (J70, toward the base) carries these names; the downstream
  slot (J71) carries `DN_` + name, except `LINK_SHARED` (`GND`, `VLINK`, `SCL`, `SDA`, `INT_N`, `H1_HPD`,
  `H2_HPD`), which run the length of the chain. The base's slot (J90) carries the plain names.
* **Direction.** Video flows toward the base. `SS_TX` flows away from the base (the hub's upstream transmitter
  toward the selected host); `SS_RX` toward it. `Hh_SCL/SDA` is one DDC hop segment: each module's retimer repeats
  DDC from its source side to its sink side, and the sink side's 4.7k pull-ups are on the module. `ENUM` is per hop.
* **The bridge** connects tab pad An to An and Bn to Bn. Both slots face the same way on their boards, so the
  straight bridge is right for every pair of neighbours.
* **Current.** 1.1 A per contact minimum (the slot's drawing, 30 °C rise). Three `VLINK` contacts carry the worst
  chain's 1.1 A.
* **Slot:** Foxconn 2EG04927-D2DB-DF (LCSC C5141736), vertical through-hole, footprint
  `kvm:PCIe_x8_Vertical_THT_Foxconn_2EG04927` generated from Foxconn drawing 203-0000-1369 rev B (top view): four
  staggered rows of 0.70 mm holes (A even / A odd / B odd / B even at y -3.25 / -1.25 / +1.25 / +3.25 mm), positions
  on 1.0 mm with a 3.0 mm jump over the key between 11 and 12, two 2.35 mm locating pegs. The bridge's fingers are
  KiCad's `Connector_PCBEdge:BUS_PCIexpress_x8` (same position rule; A on B.Cu, B on F.Cu), on a 1.57 mm board with
  hard gold and a bevel. The phase 4 jlcplace check compares the slot's land pattern with the LCSC part's record.

## 5. Data paths

### 5.1 Video (per head)

* **Host input:** HDMI type A (Molex 208658-1001), ESD on every TMDS line and on DDC / HPD / +5V (3 × TPD4E05U06).
  On the high-speed lines the TPD4E05U06 is a flow-through part: its NC pins 6 / 7 / 9 / 10 ("used for optional
  straight-through routing", datasheet) carry the same nets as 5 / 4 / 2 / 1, so a pair runs across the package
  without a stub. On the slow lines (DDC, HPD, +5V) they stay open. The same applies to every TPD4E05U06 on a
  SuperSpeed pair. DC coupled: the TS3DV642 passes 0-5.5 V and the TMDS181 terminates its inputs to its 3.3 V VCC, a standard sink.
* **Select tree:** TS3DV642 2:1 switches (SEL1 tied high, so SEL2 selects all channels: L = port A, H = port B; EN
  tied high). D0-D2 = TMDS data, D3 = clock, and the switch's DDC channel follows. HPD and CEC channels are not used.
* **Retimer:** TMDS181, I2C mode on the module's local bus, head 1 at 0x5E, head 2 at 0x5D. VSadj 7.06k. HPD_SNK =
  the link's `Hh_HPD` (the monitor's HPD, driven down the chain by the base); low powers the retimer down. OE =
  `RT_OE` (100k pull-down: off until the MCU enables it).
* **Base:** a TMDS181 per head from the link to the monitor's HDMI connector. Sink-side DDC with 2k pull-ups to +5V;
  monitor +5V through a B5819W.

### 5.2 USB

* **Host input:** USB 3.0 type B receptacle. TPD4E05U06 on the SuperSpeed pairs, USBLC6-2SC6 on D+/D- and VBUS.
  VBUS only senses the host (`VBUS_DETp` = VBUS / 2).
* **SuperSpeed tree:** HD3SS3212 2:1 switches, channel 0 = TX direction, channel 1 = RX, SEL L = port B.
* **USB 2 tree:** TS3USB221A 2:1 switches, S L = 1D. Not redriven.
* **Redriver:** TUSB522P between the upstream link and the SuperSpeed tree. CH1 toward the hosts, CH2 toward the
  base; 100 nF AC caps on both outputs. EQ / DE / OS float at their defaults until bring-up tunes them (§11).
* **Hub (base):** VL817-Q7. Upstream = the link (100 nF caps on SSTX0); four USB 3 type A downstream ports with
  TPS2051C switches driven by the hub's USBPE / USBOC pins. `VBUSDET` = `HUB_VBUS` from the ESP32.

## 6. EDID, HPD and DDC

* **EDID per port and head:** a 24LC02B on a local 3.3 V bus, joined to the host's DDC by a PCA9306 whose EN /
  VREF2 node (`EDID_ENp`, 200k to the host's HDMI +5V) the MCU pulls low while the port is selected. Idle hosts read
  the module's copy of the monitor's EDID; the selected host reaches the monitor through the tree and the retimers
  (EDID, SCDC 0x54, HDCP 0x74). The MCU writes each EEPROM through a TCA9548A (0x70), channel (h-1)*4 + (p-1).
* **The monitor's EDID** is read by the base ESP32 through a DDC tap (PCA9306 per head, `DDC_TAPh`) and sent to
  every module over the control bus.
* **HPD:** the module MCU drives each host's HPD (one GPIO per port, 1k to each head's connector). HPD stays high
  on every port, so hosts keep their display layout; on a switch the MCU pulses the newly selected port's HPD low
  for about 200 ms, so the host repeats its SCDC scrambling setup (needed above 3.4 Gbps).
* **HDCP** is negotiated end to end between the selected host and the monitor; a switch restarts it.

## 7. Control

* **Base:** ESP32-S3-MINI-1-N4R2, pin map `nets.BASE_MCU_PINS`. Controller of the link's control bus (2.2k pull-ups,
  100 kHz), of the base local bus (retimers 0x5E / 0x5D, DDC taps) and of the chain's power (`VLINK_EN`).
* **Modules:** STM32G0B1CBT6, pin map `nets.MODULE_MCU_PINS` (`nets.module_mcu_pins(ports)`). Target on the control
  bus (I2C2), controller of the local bus (I2C1: retimers, EDID mux).
* **Enumeration:** every module powers up at the control bus's default address 0x08 with its `DN_ENUM` low. The
  base raises `ENUM`; the one module that sees `ENUM` high and has no address yet answers at 0x08, takes the next
  address (0x10 + n), and raises its own `DN_ENUM`. The base repeats until 0x08 stops answering. The order of
  addresses is the order along the chain, which the firmware uses to number hosts (module n's port p).
* **INT_N** (open drain, 10k on the base): a module pulls it on a button press or a host plugging in; the base
  polls the modules.
* **Switching:** the base computes, for the target host, each module's select-line levels (`nets.select_lines`):
  the host's own module routes the port, every module between it and the base routes its `DN` input. Then: HPD
  pulse, `HUB_VBUS` low for about 100 ms and high again (USB re-enumerates on the new host), EDID gates updated.

## 8. User interface

* A button and a green LED per host port on every module's front edge (under the port's connectors).
* Base: PREV / NEXT buttons, two status LEDs, and a 3.5 mm TRS jack: tip and ring are two switches to the sleeve
  (a one-button footswitch uses the tip).

## 9. Signal integrity

The concept's budget (`kvm/docs/concept.md` §8) holds: per hop, a 6 Gbps lane crosses two slot contacts, a bridge,
board traces and one passive switch per tree level before the next retimer, inside the TMDS181's 15 dB-class
equaliser range.

**Stack-up:** every board is 6-layer JLC06161H-3313 (jlcpcb.com/impedance, read 2026-12-02): F.Cu / 0.0994 3313 /
In1 / 0.55 core / In2 / 0.1088 2116 / In3 / 0.55 core / In4 / 0.0994 3313 / B.Cu, 1 oz outer and 0.5 oz inner
copper, about 1.55 mm. In1 and In4 are GND. The pairs run on the outer layers over them, or on In3 between In2 and In4.

**Pair geometry** (hwtools `sicalc solve`, 2D field solver, on this stack with JLC's 0.0178 mm etch and 15 µm mask,
2026-12-02; width / gap in mm, Zdiff):

| Where | HDMI (100 Ω) | USB 3 and USB 2 (90 Ω) |
|---|---|---|
| Outer layer, coupled | 0.13 / 0.18: 99.9 Ω | 0.15 / 0.15: 91.0 Ω |
| In3 stripline, 0.45 mm P-N pitch | 0.125 / 0.325: about 100 Ω (0.12 / 0.35 gives 102.1, 0.13 / 0.32 gives 97.8) | 0.15 / 0.30: 91.0 Ω |
| Outer layer, single-ended | 0.16: 50.8 Ω (the bridge's loosely coupled climbs) | 0.20: about 45 Ω |

**Rules:** `layout.py` writes each board's `.kicad_dru` with `tools/drugen.py` (gap window, within-pair skew 0.05 mm,
uncoupled length, a length window per HDMI head). KiCad checks a pair's gap as one window for the whole pair, not
per layer, so `layout.py` also measures the exact coupling from the routed board and writes a pair report next to
it (`<project>-pairs.md`). The layout run fails if any In3 gap is more than 5 µm off or any pair's skew is over
0.05 mm.

**The bridge** (laid out, 2026-12-02). The two tabs carry the same pin order one tab pitch apart, so on any one layer
every connection would cross every other. Each net therefore climbs from its finger on the finger's own layer (A
side: B.Cu, B side: F.Cu) to a via, crosses to the other tab on In3 at a height no other net uses, and drops back down
the same way. A via only ever sits at its own net's height, so no via lands on another net's crossing run. The B-side
climbs jog half a pitch sideways, which keeps them clear of the A-side vias in the same columns.

* The crossing runs are coupled pairs on In3 (the table above). The climbs are two separate 50 Ω lines, 1.0 mm (A) or
  2.0 mm (B) apart. P crosses on the upper height, so each of N's climbs carries a 0.45 mm deskew bump: skew is 0.000 mm
  on every pair.
* Each head's four lanes are routed together. Their lengths differ only by their climbs: 10.5 mm (about 63 ps per
  bridge, about 0.5 ns over 8 hops).
* A row of GND stitching vias runs between neighbouring pairs, including the 200 mm stretch of the hop emulator.
  In1, In2 and In4 are solid GND, and In3 and the outer layers are poured GND around the routing.
* `VLINK` (positions 1-3) runs as an arch along the top of both outer layers, stitched together.
* The board is 38.4 mm tall from the card edge. The tab pitch is 64.0 mm (§10).
* The hop emulator (`bridge-hop`) is the same layout with a 264.0 mm tab pitch: the two boards lie on the bench 200 mm
  further apart, and every pair is 200 mm longer (about 2 dB at 3 GHz).

## 10. Mechanical envelope

Set in phase 3 (board outlines, connector edges, slot positions) and phase 5 (cases). The fixed points: host
connectors and buttons on each module's front edge; the link slots near the two side edges, at the same height and
pitch on every board, so a bridge of one length joins any two neighbours.

* **The slots run parallel to the rear edge, position 1 toward the left.** On every board, the upstream slot
  (J70) has its position 1 4.5 mm from the left edge. The downstream slot (J71, and the base's J90) has its position 1
  54.5 mm from the right edge, so its body ends 1.5 mm from that edge. All slots sit at the same distance from the
  rear edge, which is set with the first board's layout.
* **Neighbouring boards' edges are 5.0 mm apart in their cases** (two 2.0 mm walls and 0.5 mm clearance each side).
* So the **bridge tab pitch is 64.0 mm** (54.5 + 5.0 + 4.5), the same for every pair of neighbours. The bridge
  stands 38.4 mm above its card edge.

## 11. Bring-up tunables

TUSB522P EQ / DE / OS straps (fitted as no-connect: 6 dB EQ, mid de-emphasis, 0.9 V swing), TMDS181 EQ and swing over
I2C, the HPD pulse length and the USB disconnect time. The hop emulator bridge measures how many hops USB 3 and USB 2
survive.

## 12. Open items (later phases)

* Host USB-B 3.0 receptacle: XUNPU USB-306BWD-ARW (LCSC C2895032), footprint
  `kvm:USB3_B_Receptacle_Xunpu_USB-306BWD-ARW_Horizontal` from the maker's recommended PCBA layout (top view). Its
  pin-to-pad mapping is checked against the LCSC record by jlcplace in phase 4.
* LCSC codes left blank in the BOM fields are filled and checked by `lcsc_check` in phase 4. The jlcplace check runs
  on every CPL then.
* The VL817's exposed-pad size is checked against VIA Labs' package drawing in phase 3.
* Phase 3 status: the two bridges are laid out, routed and pass DRC with schematic parity. The base and the two modules
  are not laid out yet.
