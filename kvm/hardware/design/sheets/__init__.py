"""Schematic sheet modules, grouped per board (KiCad project), in page order.

Each module defines:
    SYMBOLS = [dict(name=..., pins=[(number, name, etype, side), ...], ...)]   # optional custom symbols
    def footprints(fpgen, lib_dir): ...                                         # optional custom footprints
    def build(d): ...       # adds one or more sheets; reads d.board, d.ports (host ports) and d.heads

module2 and module4 build the same modules; d.ports is 2 or 4.
"""

MODULE_SHEETS = ["m_power", "m_mcu", "m_hdmi", "m_edid", "m_usb", "m_ui", "m_link"]

PROJECTS: dict[str, list[str]] = {
    "base": ["b_power", "b_mcu", "b_hdmi", "b_usb", "b_link"],
    "module2": MODULE_SHEETS,
    "module4": MODULE_SHEETS,
    "bridge": ["bridge"],
    "bridge-hop": ["bridge"],
}

BOARD_PARAMS = {
    "base": dict(ports=0, heads=2),
    "module2": dict(ports=2, heads=2),
    "module4": dict(ports=4, heads=2),
    "bridge": dict(ports=0, heads=2),
    "bridge-hop": dict(ports=0, heads=2),
}
