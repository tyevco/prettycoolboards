"""Generated box symbols for the parts the KiCad libraries lack, with the fields every instance shares.

Pinouts were checked against the primary datasheets (copies read 2026-12-01):
  * TMDS181 (TI SLASE75D, RGZ-48, Pin Functions pp. 4-6): see TMDS181_PINS. EP is GND.
  * TS3DV642 (TI SCDS355, RUA-42 WQFN 3.5x9): 1 VCC, 2 EN, 3 SCL, 4 SDA, 5/6 D0+/-, 7/8 D1+/-, 9 NC, 10/11 D2+/-,
    12/13 D3+/-, 14 HPD, 15 CEC, 16 SEL1, 17 SEL2, 18 CEC_A, 19 HPD_A, 20 CEC_B, 21 HPD_B, 22..29 D3-B..D0+B,
    30 NC, 31..38 D3-A..D0+A, 39 SDA_B, 40 SCL_B, 41 SDA_A, 42 SCL_A, EP GND. EN = H enables; with SEL1 = H,
    SEL2 = L routes port A, SEL2 = H port B, all channels together.
  * HD3SS3212 (TI SLASE74F, RKS-20, Pin Functions p. 4): 1 RSVD1, 2 OEn, 3/4 A0p/n, 5 GND, 6 VCC, 7/8 A1p/n, 9 SEL
    (L: A-B, H: A-C), 10 RSVD2, 11 GND, 12/13 C1n/p, 14/15 C0n/p, 16/17 B1n/p, 18/19 B0n/p, 20 GND, PAD GND.
  * TUSB522P (TI SLLSEV9E, RGE-24, Table 5-1): 1 VCC, 2 EQ1, 3 DE2, 4 OS2, 5 EN_RXD, 6/7 NC, 8/9 RX1N/P, 10 GND,
    11/12 TX2N/P, 13 VCC, 14 RSV (may float), 15 OS1, 16 DE1, 17 EQ2, 18 NC, 19/20 RX2P/N, 21 GND, 22/23 TX1P/N,
    24 NC, PAD GND. EQ/DE are 3-level with internal pull-up and pull-down (float = mid), OS has a pull-down.
  * TS3USB221A (TI SCDS277C, RSE UQFN-10, Table 7-1): 1/2 1D+/-, 3/4 2D+/-, 5 GND, 6 OE (active low), 7 D-, 8 D+,
    9 S (L: D = 1D, H: D = 2D), 10 VCC.
  * VL817-Q7 (VIA Labs VL817 datasheet rev 1.0x, QFN-76 9x9, Table 1 and Pin Descriptions pp. 8-12): see VL817_PINS.
    The descriptions table lists VCC33 as "6, 15, 49, 64, 73": 49 is VCC11_L0, the pin list puts VCC33_L0 at 52,
    which is used here.
"""

TMDS181_DS = "https://www.ti.com/lit/ds/symlink/tmds181.pdf"
TS3DV642_DS = "https://www.ti.com/lit/ds/symlink/ts3dv642.pdf"
HD3SS3212_DS = "https://www.ti.com/lit/ds/symlink/hd3ss3212.pdf"
TUSB522P_DS = "https://www.ti.com/lit/ds/symlink/tusb522p.pdf"
TS3USB221A_DS = "https://www.ti.com/lit/ds/symlink/ts3usb221a.pdf"
VL817_DS = "https://www.lcsc.com/datasheet/C209756.pdf"

TMDS181_FP = "Package_DFN_QFN:Texas_RGZ0048A_VQFN-48-1EP_7x7mm_P0.5mm_EP5.15x5.15mm_ThermalVias"
TS3DV642_FP = "Package_DFN_QFN:WQFN-42-1EP_3.5x9mm_P0.5mm_EP2.05x7.55mm_ThermalVias"
HD3SS3212_FP = "Package_DFN_QFN:WQFN-20-1EP_2.5x4.5mm_P0.5mm_EP1x2.9mm"
TUSB522P_FP = "Package_DFN_QFN:Texas_RGE0024H_VQFN-24-1EP_4x4mm_P0.5mm_EP2.7x2.7mm_ThermalVias"
TS3USB221A_FP = "Package_DFN_QFN:Texas_UQFN-10_1.5x2mm_P0.5mm"
VL817_FP = "Package_DFN_QFN:QFN-76-1EP_9x9mm_P0.4mm_EP5.81x6.31mm_ThermalVias"   # land pattern: phase 4 jlcplace check

TMDS181_FIELDS = {"MPN": "TMDS181RGZR", "Manufacturer": "Texas Instruments", "LCSC": "C206189"}
TS3DV642_FIELDS = {"MPN": "TS3DV642A0RUAR", "Manufacturer": "Texas Instruments", "LCSC": "C157482"}
HD3SS3212_FIELDS = {"MPN": "HD3SS3212RKSR", "Manufacturer": "Texas Instruments", "LCSC": "C129320"}
TUSB522P_FIELDS = {"MPN": "TUSB522PRGER", "Manufacturer": "Texas Instruments", "LCSC": ""}
TS3USB221A_FIELDS = {"MPN": "TS3USB221ARSER", "Manufacturer": "Texas Instruments", "LCSC": ""}
VL817_FIELDS = {"MPN": "VL817-Q7", "Manufacturer": "VIA Labs", "LCSC": "C209756"}

TMDS181 = dict(
    name="TMDS181", ref="U", footprint=TMDS181_FP, datasheet=TMDS181_DS,
    description="HDMI 2.0 6 Gbps TMDS retimer with DDC repeater, I2C or pin-strap control, VQFN-48 (RGZ)",
    keywords="HDMI TMDS retimer redriver DDC",
    pins=[
        (2, "IN_D2p", "input", "L"), (3, "IN_D2n", "input", "L"),
        (5, "IN_D1p", "input", "L"), (6, "IN_D1n", "input", "L"),
        (8, "IN_D0p", "input", "L"), (9, "IN_D0n", "input", "L"),
        (11, "IN_CLKp", "input", "L"), (12, "IN_CLKn", "input", "L"),
        (46, "SCL_SRC", "bidirectional", "L"), (47, "SDA_SRC", "bidirectional", "L"),
        (4, "HPD_SRC", "output", "L"),
        (15, "SCL_CTL", "input", "L"), (16, "SDA_CTL", "bidirectional", "L"),
        (10, "I2C_EN/PIN", "input", "L"), (42, "OE", "input", "L"),
        (21, "EQ_SEL/A0", "input", "L"), (27, "A1", "input", "L"),
        (35, "OUT_D2p", "output", "R"), (34, "OUT_D2n", "output", "R"),
        (32, "OUT_D1p", "output", "R"), (31, "OUT_D1n", "output", "R"),
        (29, "OUT_D0p", "output", "R"), (28, "OUT_D0n", "output", "R"),
        (26, "OUT_CLKp", "output", "R"), (25, "OUT_CLKn", "output", "R"),
        (38, "SCL_SNK", "bidirectional", "R"), (39, "SDA_SNK", "bidirectional", "R"),
        (33, "HPD_SNK", "input", "R"),
        (22, "VSadj", "passive", "R"), (36, "TX_TERM_CTL", "input", "R"),
        (20, "PRE_SEL", "input", "R"), (17, "SIG_EN", "input", "R"), (1, "SWAP/POL", "input", "R"),
        (45, "SPDIF_IN", "input", "R"), (44, "ARC_OUT", "output", "R"),
        (18, "NC18", "no_connect", "R"), (40, "NC40", "no_connect", "R"),
        (13, "VCC", "power_in", "T"), (43, "VCC", "passive", "T"),
        (14, "VDD", "power_in", "T"), (23, "VDD", "passive", "T"), (24, "VDD", "passive", "T"),
        (37, "VDD", "passive", "T"), (48, "VDD", "passive", "T"),
        (7, "GND", "power_in", "B"), (19, "GND", "passive", "B"), (30, "GND", "passive", "B"),
        (41, "GND", "passive", "B"), (49, "GND", "passive", "B"),
    ],
)

TS3DV642 = dict(
    name="TS3DV642", ref="U", footprint=TS3DV642_FP, datasheet=TS3DV642_DS,
    description="HDMI 2.0 / DP 1.4 2:1 passive switch, 4 differential + DDC/HPD/CEC channels, WQFN-42 (RUA)",
    keywords="HDMI mux switch 2:1 passive",
    pins=[
        (38, "D0+A", "passive", "L"), (37, "D0-A", "passive", "L"),
        (36, "D1+A", "passive", "L"), (35, "D1-A", "passive", "L"),
        (34, "D2+A", "passive", "L"), (33, "D2-A", "passive", "L"),
        (32, "D3+A", "passive", "L"), (31, "D3-A", "passive", "L"),
        (42, "SCL_A", "passive", "L"), (41, "SDA_A", "passive", "L"),
        (19, "HPD_A", "passive", "L"), (18, "CEC_A", "passive", "L"),
        (29, "D0+B", "passive", "L"), (28, "D0-B", "passive", "L"),
        (27, "D1+B", "passive", "L"), (26, "D1-B", "passive", "L"),
        (25, "D2+B", "passive", "L"), (24, "D2-B", "passive", "L"),
        (23, "D3+B", "passive", "L"), (22, "D3-B", "passive", "L"),
        (40, "SCL_B", "passive", "L"), (39, "SDA_B", "passive", "L"),
        (21, "HPD_B", "passive", "L"), (20, "CEC_B", "passive", "L"),
        (5, "D0+", "passive", "R"), (6, "D0-", "passive", "R"),
        (7, "D1+", "passive", "R"), (8, "D1-", "passive", "R"),
        (10, "D2+", "passive", "R"), (11, "D2-", "passive", "R"),
        (12, "D3+", "passive", "R"), (13, "D3-", "passive", "R"),
        (3, "SCL", "passive", "R"), (4, "SDA", "passive", "R"),
        (14, "HPD", "passive", "R"), (15, "CEC", "passive", "R"),
        (2, "EN", "input", "R"), (16, "SEL1", "input", "R"), (17, "SEL2", "input", "R"),
        (9, "NC9", "no_connect", "R"), (30, "NC30", "no_connect", "R"),
        (1, "VCC", "power_in", "T"),
        (43, "GND", "power_in", "B"),
    ],
)

HD3SS3212 = dict(
    name="HD3SS3212", ref="U", footprint=HD3SS3212_FP, datasheet=HD3SS3212_DS,
    description="USB 3.1 Gen 2 / PCIe 2:1 passive switch, two differential channels, VQFN-20 (RKS)",
    keywords="USB3 superspeed mux switch 2:1 passive",
    pins=[
        (19, "B0p", "passive", "L"), (18, "B0n", "passive", "L"),
        (17, "B1p", "passive", "L"), (16, "B1n", "passive", "L"),
        (15, "C0p", "passive", "L"), (14, "C0n", "passive", "L"),
        (13, "C1p", "passive", "L"), (12, "C1n", "passive", "L"),
        (3, "A0p", "passive", "R"), (4, "A0n", "passive", "R"),
        (7, "A1p", "passive", "R"), (8, "A1n", "passive", "R"),
        (9, "SEL", "input", "R"), (2, "~{OE}", "input", "R"),
        (1, "RSVD1", "no_connect", "R"), (10, "RSVD2", "no_connect", "R"),
        (6, "VCC", "power_in", "T"),
        (5, "GND", "power_in", "B"), (11, "GND", "passive", "B"), (20, "GND", "passive", "B"),
        (21, "GND", "passive", "B"),
    ],
)

TUSB522P = dict(
    name="TUSB522P", ref="U", footprint=TUSB522P_FP, datasheet=TUSB522P_DS,
    description="USB 3.1 Gen 1 5 Gbps dual-channel redriver, pin-strap EQ / de-emphasis / swing, VQFN-24 (RGE)",
    keywords="USB3 superspeed redriver equalizer",
    pins=[
        (9, "RX1P", "input", "L"), (8, "RX1N", "input", "L"),
        (12, "TX2P", "output", "L"), (11, "TX2N", "output", "L"),
        (5, "EN_RXD", "input", "L"),
        (2, "EQ1", "input", "L"), (16, "DE1", "input", "L"), (15, "OS1", "input", "L"),
        (22, "TX1P", "output", "R"), (23, "TX1N", "output", "R"),
        (19, "RX2P", "input", "R"), (20, "RX2N", "input", "R"),
        (17, "EQ2", "input", "R"), (3, "DE2", "input", "R"), (4, "OS2", "input", "R"),
        (14, "RSV", "no_connect", "R"),
        (6, "NC6", "no_connect", "R"), (7, "NC7", "no_connect", "R"), (18, "NC18", "no_connect", "R"),
        (24, "NC24", "no_connect", "R"),
        (1, "VCC", "power_in", "T"), (13, "VCC", "passive", "T"),
        (10, "GND", "power_in", "B"), (21, "GND", "passive", "B"), (25, "GND", "passive", "B"),
    ],
)

TS3USB221A = dict(
    name="TS3USB221A", ref="U", footprint=TS3USB221A_FP, datasheet=TS3USB221A_DS,
    description="USB 2.0 high-speed 2:1 mux/demux switch, UQFN-10 (RSE)",
    keywords="USB2 mux switch 2:1",
    pins=[
        (1, "1D+", "passive", "L"), (2, "1D-", "passive", "L"),
        (3, "2D+", "passive", "L"), (4, "2D-", "passive", "L"),
        (8, "D+", "passive", "R"), (7, "D-", "passive", "R"),
        (9, "S", "input", "R"), (6, "~{OE}", "input", "R"),
        (10, "VCC", "power_in", "T"),
        (5, "GND", "power_in", "B"),
    ],
)

VL817 = dict(
    name="VL817-Q7", ref="U", footprint=VL817_FP, datasheet=VL817_DS,
    description="USB 3.1 Gen 1 4-port hub controller, internal 1.1 V buck and 3.3 V LDO, 25 MHz, QFN-76 9x9",
    keywords="USB3 hub controller VIA Labs",
    pins=[
        (48, "SSTX0+", "output", "L"), (47, "SSTX0-", "output", "L"),
        (51, "SSRX0+", "input", "L"), (50, "SSRX0-", "input", "L"),
        (53, "HSD0+", "bidirectional", "L"), (54, "HSD0-", "bidirectional", "L"),
        (45, "VBUSDET", "input", "L"), (44, "EXTPWRON", "input", "L"), (24, "~{RESET}", "input", "L"),
        (23, "TESTEN", "input", "L"),
        (55, "SSXI", "input", "L"), (56, "SSXO", "output", "L"), (57, "SSREXT", "passive", "L"),
        (38, "VCC5I", "power_in", "L"), (39, "LX", "power_out", "L"), (40, "VCC11FB", "input", "L"),
        (20, "VCC5LDO", "power_in", "L"), (21, "VCC33O", "power_out", "L"),
        (37, "GPIO1/SMDAT", "bidirectional", "L"), (36, "GPIO2/SMCLK", "bidirectional", "L"),
        (31, "GPIOA", "bidirectional", "L"), (30, "GPIOB", "bidirectional", "L"),
        (1, "SSTX1+", "output", "R"), (2, "SSTX1-", "output", "R"),
        (4, "SSRX1+", "input", "R"), (5, "SSRX1-", "input", "R"),
        (7, "HSD1+", "bidirectional", "R"), (8, "HSD1-", "bidirectional", "R"),
        (68, "SSTX2+", "output", "R"), (69, "SSTX2-", "output", "R"),
        (71, "SSRX2+", "input", "R"), (72, "SSRX2-", "input", "R"),
        (74, "HSD2+", "bidirectional", "R"), (75, "HSD2-", "bidirectional", "R"),
        (59, "SSTX3+", "output", "R"), (60, "SSTX3-", "output", "R"),
        (62, "SSRX3+", "input", "R"), (63, "SSRX3-", "input", "R"),
        (65, "HSD3+", "bidirectional", "R"), (66, "HSD3-", "bidirectional", "R"),
        (10, "SSTX4+", "output", "R"), (11, "SSTX4-", "output", "R"),
        (13, "SSRX4+", "input", "R"), (14, "SSRX4-", "input", "R"),
        (16, "HSD4+", "bidirectional", "R"), (17, "HSD4-", "bidirectional", "R"),
        (26, "USBPE1", "output", "R"), (25, "USBOC1", "input", "R"),
        (19, "USBPE2", "output", "R"), (18, "USBOC2", "input", "R"),
        (42, "USBPE3", "output", "R"), (41, "USBOC3", "input", "R"),
        (28, "USBPE4", "output", "R"), (27, "USBOC4", "input", "R"),
        (35, "USBLED1", "output", "R"), (34, "USBLED2", "output", "R"),
        (33, "USBLED3", "output", "R"), (32, "USBLED4", "output", "R"),
        (6, "VCC33", "power_in", "T"), (15, "VCC33", "passive", "T"), (52, "VCC33", "passive", "T"),
        (64, "VCC33", "passive", "T"), (73, "VCC33", "passive", "T"), (58, "VCC33", "passive", "T"),
        (29, "VCC33D", "power_in", "T"), (43, "VCC33D", "passive", "T"),
        (3, "VCC11", "power_in", "T"), (12, "VCC11", "passive", "T"), (49, "VCC11", "passive", "T"),
        (61, "VCC11", "passive", "T"), (70, "VCC11", "passive", "T"), (76, "VCC11", "passive", "T"),
        (9, "VCCD", "power_in", "T"), (22, "VCCD", "passive", "T"), (46, "VCCD", "passive", "T"),
        (67, "VCCD", "passive", "T"),
        (77, "GND", "power_in", "B"),
    ],
)


def link_symbol(name, description, footprint, side=None):
    """The link connector (slot or gold fingers), pins named after nets.LINK_PINS. By default A1..A49 sit on the
    left and B1..B49 on the right; side="L" or "R" puts all 98 on one side, A then B (the bridge's two tabs face
    each other). Repeated GND / VLINK pins stack (hidden) on one connection point per side."""
    import nets
    pins = []
    for pad, fn in nets.LINK_PINS.items():
        pins.append((pad, fn, "passive", side or ("L" if pad[0] == "A" else "R")))
    return dict(name=name, ref="J", footprint=footprint, description=description,
                keywords="PCIe x8 card edge link KVM", pins=pins)
