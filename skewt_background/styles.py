from dataclasses import dataclass, field, asdict


@dataclass
class LineStyle:
    stroke: str = "#000000"
    stroke_width: float = 1.0
    stroke_dasharray: str | None = None
    opacity: float = 1.0

    def to_dict(self):
        d = {
            "stroke": self.stroke,
            "stroke_width": self.stroke_width,
        }
        if self.stroke_dasharray is not None:
            d["stroke_dasharray"] = self.stroke_dasharray
        if self.opacity != 1.0:
            d["opacity"] = self.opacity
        return d


@dataclass
class LabelStyle:
    font_size: float = 10.0
    font_family: str = "sans-serif"
    fill: str = "#000000"
    text_anchor: str = "middle"

    def to_dict(self):
        return asdict(self)


DEFAULT_STYLES = {
    "major_isobar": LineStyle(stroke="#999999", stroke_width=1.0, opacity=0.65),
    "minor_isobar": LineStyle(stroke="#cccccc", stroke_width=0.5, opacity=0.6),
    "major_isotherm": LineStyle(stroke="#999999", stroke_width=1.0, opacity=0.65),
    "minor_isotherm": LineStyle(stroke="#cccccc", stroke_width=0.5, opacity=0.6),
    "dry_adiabat": LineStyle(stroke="#d4a574", stroke_width=1.0),
    "moist_adiabat": LineStyle(stroke="#78a478", stroke_width=1.0, stroke_dasharray="6,3"),
    "mixing_ratio": LineStyle(stroke="#7878a4", stroke_width=1.0, stroke_dasharray="4,4"),
    "border": LineStyle(stroke="#000000", stroke_width=2.0),
}

DEFAULT_LABEL_STYLES = {
    "pressure": LabelStyle(font_size=10, text_anchor="end"),
    "temperature": LabelStyle(font_size=10),
    "dry_adiabat": LabelStyle(font_size=9, fill="#a0704a"),
    "moist_adiabat": LabelStyle(font_size=9, fill="#4a704a"),
    "mixing_ratio": LabelStyle(font_size=9, fill="#4a4a70"),
}
