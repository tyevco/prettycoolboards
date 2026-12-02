# PrettyCool KVM (working name)

A planned modular KVM designed as code. One console (one or two monitors, a keyboard, a mouse and any USB 3
devices) switches between up to 16 computers. You grow it by plugging in more host modules.

> **Status (2026-12-02): layout in progress.** The rev A schematics of the five boards are generated and pass the
> wiring check and ERC ([hardware/design/SPEC.md](hardware/design/SPEC.md)). The two bridge boards are laid out and
> pass DRC. The base and the modules are not laid out yet. Nothing is built or measured, and there is no firmware
> yet. Every figure and loss number on these pages comes from datasheets or is an estimate, to
> be checked when the boards are laid out and measured.

## The idea in one table

| | |
|---|---|
| What it is | A console **base** and a chain of **host modules** (2 or 4 hosts each) joined by short passive bridge boards. Video is real HDMI 2.0 (4K60) and USB is real USB 3 (5 Gbps), switched in hardware, so any computer and any USB device work with no drivers |
| What makes it different | Commercial HDMI 2.0 KVMs come as fixed 2-, 4- or 8-port boxes. Cascading KVMs exist, but they are built for VGA-era video or come as whole rack units ([research](docs/research.md#prior-art)). This one is extended one small module at a time, is re-timed at every hop so 4K60 survives the chain, and is open hardware generated from Python with gated releases |
| How you switch | A button and an LED for each host on every module, a selector on the base, and a jack for a wired remote or a footswitch |
| What it costs you | USB is switched as a whole hub, so the keyboard, mouse and USB devices re-enumerate on every switch (about 1–2 s). That is the price of switching *any* USB 3 device. The owner accepted it on 2026-12-01 |

## Decisions so far (owner, 2026-12-01)

| Question | Decision |
|---|---|
| Video | **HDMI 2.0, 4K60** (6 Gbps per TMDS lane), really switched, not left to the monitor's input selector |
| USB | **USB 3 (5 Gbps)**: a hub on the base whose upstream port is switched to the selected host. Any device works; everything re-enumerates on a switch |
| Topology | **One console base plus chained host modules** |
| Monitors | **Configurable 1 or 2.** The chain carries two heads; head 2 is an assembly variant of every module |
| Hosts per module | **2 or 4.** Both modules are in rev A and are generated from the same sheets |
| Most hosts | **16** |
| Host cables | **HDMI + USB-B 3.0** per host (per head: one HDMI per monitor) |
| Power | **USB-C PD** into the base, passed down the chain |
| Case | **Printed** (build123d), like the caliper |
| Switching | **A button and LED per port, a selector on the base, a wired remote / footswitch jack.** No keyboard hotkeys and no network control in rev A |
| Scope of this round | **Concept, then rev A hardware**: generated schematics, routed boards and fab outputs, through every gate |

## How it fits together

```mermaid
---
config:
  # the docs theme sets p { line-height: 28px }, which would clip the labels mermaid measured at 1.5
  themeCSS: "p { line-height: inherit; }"
---
flowchart LR
  MON["monitor 1<br/>monitor 2"]
  DEV["keyboard, mouse,<br/>USB 3 devices"]
  PD["USB-C PD<br/>charger"]
  B["BASE<br/>PD sink, USB 3 hub,<br/>HDMI out, ESP32-S3"]
  M1["MODULE (4 hosts)<br/>switch + retimer"]
  M2["MODULE (2 hosts)<br/>switch + retimer"]
  MN["... more modules<br/>up to 16 hosts"]
  H1["hosts 1–4"]
  H2["hosts 5–6"]

  PD --> B
  B --> MON
  DEV --> B
  B ===|"bridge"| M1
  M1 ===|"bridge"| M2
  M2 ===|"bridge"| MN
  H1 --> M1
  H2 --> M2
```

*Concept sketch. Each bridge carries both video heads, the USB 3 link, a control bus and power. Every module picks
one of its own hosts or passes the next module's signal through, and re-times the video before it sends it on.*

## Roadmap

| Rev | What | Proves |
|---|---|---|
| **A** | Base, 2-port module, 4-port module, the passive bridge and a longer "hop emulator" bridge. Generated, gated, ordered from JLC. Toolchain work first: 6-layer boards, differential pairs, length and skew rules | That 4K60 and USB 3 survive the chain, how many hops USB 3 really survives, the EDID/HPD switching scheme, and the power budget |
| **B** | Whatever rev A measures to be needed: USB 3 retiming if redrivers run out at some hop count, and maybe keyboard hotkeys or network control | A daily driver for 16 hosts |

## Documentation

| Document | Contents |
|---|---|
| [hardware/design/SPEC.md](hardware/design/SPEC.md) | The rev A specification of record: boards, power tree and budget, the link pinout, the video and USB paths, EDID/HPD, control and enumeration. The schematics are generated from `hardware/design/` (`build.py`, `nets.py`, `sheets/`) into `hardware/kicad/` |
| [docs/concept.md](docs/concept.md) | The architecture: the chain, the video and USB paths, EDID and HPD, control, power, the bridge, the boards. The alternatives considered, the signal-integrity budget, the risks and the rev A plan |
| [docs/research.md](docs/research.md) | Prior art, the candidate parts and what their public datasheets say, why the integrated HDMI switch chips were not picked, sources |
