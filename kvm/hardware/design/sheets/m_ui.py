"""Module: one button and one LED per host port, on the front edge under the port's HDMI/USB-B pair (SPEC §8).
Buttons: 10k pull-up + 100n (RC debounce), active low. LEDs: GPIO high -> 1k -> green LED (about 1 mA)."""

from sheets.parts import button, cap, led, res


def build(d):
    d.sheet("ui", "ui.kicad_sch", "Front panel: a button and an LED per host port")
    for p in range(1, d.ports + 1):
        d.group(f"Host {p}: SW6{p} select, D6{p} selected", "", anchor=f"SW6{p}")
        res(d, f"R6{p}0", "10k", "+3V3", f"BTN{p}")
        cap(d, f"C6{p}", "100n", f"BTN{p}", "GND")
        button(d, f"SW6{p}", f"HOST{p}", f"BTN{p}")
        res(d, f"R6{p}1", "1k", f"LED{p}", f"LED{p}_A")
        led(d, f"D6{p}", f"LED{p}_A", "GND")
