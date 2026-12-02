# prettycoolboards

**Docs site:** <https://tyevco.github.io/prettycoolboards/>

Open hardware boards designed as code. The schematics and PCBs are generated
from Python into KiCad 10, routed with Freerouting plus a grid router, and
gated by ERC, DRC and schematic parity before any fab output is written.
Enclosures and mechanics are in build123d.

## Boards

| Board | Status | |
|---|---|---|
| [PrettyCool Caliper](caliper/README.md) | rev A in design | 150 mm digital caliper: magnetic and capacitive sensing, ESP32-S3 with BLE + Wi-Fi, colour IPS, reading memory, go/no-go, USB-C |
| [PrettyCool Keyboard](keyboard/README.md) | concept: researched, nothing designed | Analog keyboard designed as code: shear keys that point, a haptic thumb wheel, two-host KVM, a generated keywell, and a layout compiler with latency and battery gates. Rev A is a sensing testbed |
| [PrettyCool KVM](kvm/README.md) | layout in progress: rev A schematics captured, bridges laid out, nothing built | Modular HDMI 2.0 (4K60) + USB 3 KVM: a console base and chained 2- or 4-port host modules, up to 16 hosts, re-timed at every hop |

## Repository layout

```
tools/        shared Python → KiCad generator toolchain (see tools/README.md)
caliper/      one folder per board: hardware/, firmware/, app/, docs/
keyboard/     concept and research only (docs/), no hardware yet
kvm/          hardware/ (design sources, generated KiCad schematics and boards) and docs/; rev A layout in progress
.vitepress/   docs site (VitePress), published to GitHub Pages by .github/workflows/docs.yml
```

The hardware toolchain runs on Linux: KiCad 10 (`kicad-cli` + `pcbnew`), Java 21 +
Freerouting 2.1, ngspice and build123d. On Windows, run it in WSL.

```sh
npm ci && npm run docs:dev   # preview the docs site locally
```
