# Research: prior art and candidate parts

Desk research from 2026-12-01, behind the architecture in [concept.md](concept.md). **Nothing here was built or
measured.** Datasheet facts are quoted from the public documents listed under [Sources](#sources). Stock figures come
from search snapshots, which disagreed with each other, so check the live LCSC page before relying on one.

## Prior art

| What | What it does | What it does not do (for this project) |
|---|---|---|
| ATEN CS1716A (rack KVM) | Daisy-chains up to 32 units, up to 512 computers from one console | VGA video, up to 2048 × 1536. A whole rack unit per tier |
| ATEN CS17916 (16-port HDMI KVM) | Cascades two levels, up to 256 computers, but only to other CS17916 units | Whole 16-port units, not small modules; its 4K60 support is not stated on the page found |
| Fixed-port HDMI 2.0 KVMs (Level1Techs, Black Box, Tripp Lite and many others) | 2–4 hosts, single or dual head, 4K60, often a USB 3 hub | No expansion: you buy the port count up front |
| EDID emulators (NTI, Atlona, Lindy and others) | Hold a monitor's EDID and keep HPD up for a source | A separate dongle per port. One vendor notes that a 4K60 4:4:4 link may not survive a replug because the sink needs the SCDC handshake again, and another lists SCDC handling as a feature |
| ATEN Video DynaSync | Stores the monitor's EDID in the switch, so a switch causes no blank screen and no wait for the host to re-sync | Proprietary |
| DeskHop and HID Remapper (open source) | Switch a keyboard and mouse between two hosts instantly, through emulated HID | No video and no general USB devices |
| A GL-iNet forum report | A host that read only part of the EDID after a link reset fell back to 1080p and lost HDMI audio, and the suggested fix was to serve the full EDID from the start or pulse HPD once it is in place | One user's diagnosis, a lead and not a confirmed cause |

**What we found nobody combines:** small modules that extend one console to 16 hosts, real HDMI 2.0 4K60 re-timed
at every hop, real USB 3 switching, and an open, generated design.

## Candidate parts

| Function | Candidate | What its public datasheet says | LCSC (snapshot) |
|---|---|---|---|
| HDMI 2:1 mux | **TI TS3DV642** | A 12-channel, bidirectional 2:1 / 1:2 mux for DVI, DisplayPort 1.4 and HDMI 2.0, up to 6 Gbps per channel, typical −3 dB bandwidth 6.9 GHz (port A) and 7.5 GHz (port B). 2.6–4.5 V supply. WQFN-42, 9 × 3.5 mm. Note: revision SCDS343D lists HDMI 2.0 4K60, revision SCDS343F says HDMI 1.4b 4K30, so phase 2 designs to the current PDF's tables | C157482 (TS3DV642A0RUAR), about 2400 in stock in one snapshot |
| HDMI retimer | **TI TMDS181** | A 6 Gbps HDMI 2.0 TMDS retimer, four channels, with DDC interfaces and ARC. TI recommends a specific DDC configuration because sources implement the DDC link inconsistently. IBIS-AMI model and EVM available. Datasheet SLASE75D | C206189 (TMDS181RGZR), C571207 (TMDS181IRGZR), low stock in snapshots |
| HDMI redriver (fallback) | TI TDP158 | A 6 Gbps AC-coupled TMDS level-shifting **redriver** (not a retimer) with SCDC support on DDC, about 200 mW active. Pin-compatible with the SN75DP159 retimer. WQFN-40, 5 × 5 mm | to check |
| HDMI retimer (DP++ input) | TI SN65DP159 | A 6 Gbps DP++ to HDMI 2.0 retimer. Built for AC-coupled DP++ inputs, so the TMDS181 fits an HDMI-in path better | to check |
| USB 3 2:1 mux | **TI HD3SS3212** | A passive, bidirectional 2-channel 2:1 mux, rated to 10 Gbps | C129320 (HD3SS3212RKSR), C544517 (industrial grade) |
| USB 3 redriver | **TI TUSB522P** | A dual-channel, single-lane USB 3.1 Gen 1 (5 Gbps) redriver, 3.3 V, about 98 mA active. Datasheet SLLSEV9E | to check |
| USB 2 mux | TI TS3USB221 class | A high-speed USB 2.0 2:1 analog switch | to check |
| USB 3 hub | **VIA Labs VL817** (or Genesys GL3523, TI TUSB8041A) | A 4-port USB 3.1 Gen 1 hub. The VL817 datasheet (rev 1.40) includes the QFN-76 pinout. The TUSB8041A datasheet is fully public on ti.com | C209756 (VL817-Q7, QFN-76) |
| USB-C PD sink | WCH CH224K | A PD sink that asks for a fixed voltage set by a pin or a resistor | common at JLC, to check |
| Module MCU | ST STM32G0 class | Small, cheap, with I2C and enough GPIO for 4 ports' buttons, LEDs, HPD and mux selects | to check |
| Base MCU | Espressif ESP32-S3 | The caliper's MCU, which reuses the pin-contract tooling | used in the caliper |
| Link slot | PCIe x8 card-edge, 98 contacts, 1 mm | see [Link connector](#link-connector) | see below |

### Why not an integrated HDMI switch

Lontium and ITE make HDMI 2.0 switches that would replace a mux tree and its retimer with one chip:

| Part | What its product brief says |
|---|---|
| Lontium LT8631UX | A 3-in, 1-out HDMI 2.0/1.4 switch, up to 6 Gbps, adaptive equalisation, pre-emphasised output, integrated HPD, DDC and +5V switches, SCDC monitor, I2C control, no crystal. QFN-64, 9 × 9 mm |
| Lontium LT8642UX | An HDMI 2.0 4-in, 2-out matrix switch, receivers up to 6 Gbps |
| Lontium LT86102UXE | An HDMI 2.0 1:2 splitter whose CDR "cleans the input data jitter, make it suitable for long cable and cascade application", with an embedded MCU and SPI flash |
| Lontium LT8641SXE | A 4-in, 1-out switch, but HDMI 1.4 and 4K30 only |
| ITE IT6635 | A 4-in, 1-out HDMI 2.0 retiming switch (as described by a distributor) |

An LT8631UX is a near-perfect fit for a 2-port module (two hosts plus the pass-through input), and LCSC stocks it.
It was not picked because **the briefs are marked "ADVANCE INFORMATION, CONFIDENTIAL AND PROPRIETARY"** and
publish no pinout, register map or application circuit. An open, generated design has to publish a schematic
that anyone can check against a datasheet. If Lontium publishes full datasheets, the LT8631UX is the first part to
reconsider for rev B.

### Link connector

* LCSC lists PCIe edge connectors from several makers. The search found a 98-position PCIe x8, 1 mm pitch
  surface-mount part (XKB X1611WVS-98-9TV01, C21263085) whose listing does not state its orientation, a through-hole
  x8 (C5141736), and 36-position vertical SMT parts (Samtec PCIE-G4-01-01-F-DV-WT-K-TR, C4843308; Amphenol
  G630H361621EU, C4977990, rated 1.1 A per contact).
* Phase 1 confirms a vertical x8 part that JLC can place, or splits the link over two x4 or x1 slots. At 1.1 A per
  contact, 6 `VLINK` contacts carry the chain's estimated 0.6 A at 20 V with a wide margin.
* The bridge's gold fingers need JLC's gold-finger option with a bevelled edge, which JLC offers.

## Method and caveats

* One person's desk research with web search on 2026-12-01. No part was bought, and no datasheet curve was
  digitised yet: the loss figures in [concept §8](concept.md#_8-signal-integrity-budget-desk-estimate) are
  estimates read off headline numbers.
* Search snapshots of LCSC stock disagreed with each other. `tools/lcsc_check.py` runs on the generated netlists in
  phase 2.
* Commercial KVM internals were not torn down, so how they handle SCDC after a switch is inferred from vendor
  notes and one forum report.

## Sources

**Parts**

* TI TS3DV642 product page: <https://www.ti.com/product/TS3DV642>, datasheet: <https://www.ti.com/lit/pdf/scds343>
* TI TMDS181 product page: <https://www.ti.com/product/TMDS181>, datasheet: <https://www.ti.com/lit/gpn/TMDS181>
* TI TDP158 product page: <https://www.ti.com/product/TDP158>
* TI SN65DP159: <https://www.ti.com/product/SN65DP159>
* TI HD3SS3212: <https://www.ti.com/product/HD3SS3212>
* TI TUSB522P: <https://www.ti.com/product/TUSB522P>
* TI TUSB8041A: <https://www.ti.com/product/tusb8041a>
* VIA Labs VL817 at LCSC: <https://www.lcsc.com/product-detail/C209756.html>
* Lontium LT8631UX at LCSC: <https://www.lcsc.com/product-detail/C5261042.html>
* Lontium LT8631UX product brief: <https://atta.szlcsc.com/upload/public/pdf/source/20221115/85F9601D067384564BFAD865D0A28F31.pdf>
* Lontium LT86102UXE product brief: <https://file1.elecfans.com/web2/M00/B0/A6/wKgZomVXISqAC98fAAL4aE9ZPG4708.pdf>
* Lontium LT8641SXE product brief: <https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/138/LT8641SXE_5F00_Product_5F00_Brief.pdf>
* LCSC PCI/PCIe connectors: <https://lcsc.com/products/PCI-PCIe-Connector_13416.html>
* XKB X1611WVS-98-9TV01: <https://www.lcsc.com/product-detail/C21263085.html>
* Samtec PCIE-G4-01-01-F-DV-WT-K-TR: <https://www.lcsc.com/product-detail/C4843308.html>
* Amphenol G630H361621EU: <https://www.lcsc.com/product-detail/C4977990.html>

**Prior art**

* ATEN CS1716A: <https://www.aten.com/global/en/products/kvm/rack-kvm-switches/cs1716a/>
* ATEN CS17916: <https://www.aten.com/eu/en/products/kvm/rack-kvm-switches/cs17916>
* ATEN Video DynaSync: <https://www.aten.com/global/en/resources/feature-articles/aten-tech-everything-you-need-to-know-about-video-dynasync/>
* Level1Techs HDMI 2.0 dual-monitor KVM: <https://www.store.level1techs.com/products/p/hdmi-20-kvm-switch-dual-monitor-two-computer>
* NTI HD4K EDID emulator: <https://www.kvmgalore.com/shopping/nti-edid-emulator-hdmi-hd4k-edid-emltr-p-52480.html>
* GL-iNet forum, EDID after a host reboot: <https://forum.gl-inet.com/t/edid-extension-block-not-served-on-first-ddc-read-after-host-reboot-windows-caps-at-1080p-and-loses-hdmi-audio-dvi-fallback/70992>
* DeskHop: <https://github.com/hrvach/deskhop>
* HID Remapper: <https://github.com/jfedor2/hid-remapper>
