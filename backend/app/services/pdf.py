"""
A small PDF writer: enough for the shop's invoice, with nothing to install.

PDF 1.4, A4 pages, the two standard fonts every PDF reader already has
(Helvetica and Helvetica-Bold, so no font file is embedded), colours, lines,
rectangles, rounded rectangles and curves. Text is measured with the fonts' real
widths (Adobe's AFM metrics), so a right-aligned column of amounts lines up to
the point.

Coordinates are in points (1/72 inch) from the page's top-left corner, y growing
downwards, the way a page is laid out and read. The writer turns them into PDF's
own (from the bottom-left, y growing upwards). Text is placed by its baseline.

Text goes out in WinAnsiEncoding (Windows-1252), which the standard fonts
understand: English, Western European letters, and the typographer's marks
(· – — × ‘ ’ “ ”). Anything else (Tamil, Hindi, emoji) can't be drawn with these
fonts and becomes "?", never an error.

Content streams are left uncompressed: an invoice is a few kilobytes, and a
plain stream can be read (and tested) as it is.
"""

import unicodedata
from datetime import datetime

A4 = (595.28, 841.89)

# Widths of printable ASCII (32 to 126) in thousandths of the font size, from
# Adobe's Helvetica.afm and Helvetica-Bold.afm. 39 and 96 are WinAnsi's
# quotesingle and grave, not the curly quotes StandardEncoding puts there.
_REGULAR_ASCII = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556,
    278, 278, 584, 584, 584, 556, 1015,
    667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
    722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
    278, 278, 278, 469, 556, 333,
    556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833,
    556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500,
    334, 260, 334, 584,
)  # fmt: skip
_BOLD_ASCII = (
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556,
    333, 333, 584, 584, 584, 611, 975,
    722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833,
    722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
    333, 278, 333, 584, 556, 333,
    556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889,
    611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500,
    389, 280, 389, 584,
)  # fmt: skip
# The WinAnsi marks beyond ASCII that the shop's text uses: (regular, bold).
_EXTRA_WIDTHS = {
    " ": (278, 278),  # no-break space
    "·": (278, 278),
    "–": (556, 556),
    "—": (1000, 1000),
    "×": (584, 584),
    "‘": (222, 278),
    "’": (222, 278),
    "“": (333, 500),
    "”": (333, 500),
    "•": (350, 350),
    "…": (1000, 1000),
    "€": (556, 556),
    "©": (737, 737),
    "®": (737, 737),
    "°": (400, 400),
}
# Characters with a WinAnsi stand-in that reads the same.
_SUBSTITUTES = {
    "−": "–",  # minus sign
    "‐": "-",
    "‑": "-",
    " ": " ",
    " ": " ",
    "​": "",
}


def _width_table(ascii_widths: tuple[int, ...], column: int) -> tuple[int, ...]:
    """
    A width for every byte. Above ASCII: the marks listed, an accented letter as
    wide as its plain letter (é as e, which the AFM agrees with), and anything
    else an average glyph.
    """
    widths = []
    for byte in range(256):
        if 32 <= byte <= 126:
            widths.append(ascii_widths[byte - 32])
            continue
        char = bytes([byte]).decode("cp1252", errors="ignore")
        base = unicodedata.normalize("NFD", char)[:1] if char else ""
        if char in _EXTRA_WIDTHS:
            widths.append(_EXTRA_WIDTHS[char][column])
        elif base and " " <= base <= "~":
            widths.append(ascii_widths[ord(base) - 32])
        else:
            widths.append(556)
    return tuple(widths)


_WIDTHS = {False: _width_table(_REGULAR_ASCII, 0), True: _width_table(_BOLD_ASCII, 1)}


def encode(text: str) -> bytes:
    """
    Text as WinAnsi bytes. Line breaks and other control characters become
    spaces; a character the fonts can't draw becomes "?".
    """
    text = "".join(_SUBSTITUTES.get(char, char) for char in text)
    text = "".join(" " if unicodedata.category(char) == "Cc" else char for char in text)
    return text.encode("cp1252", errors="replace")


def text_width(text: str, size: float, bold: bool = False) -> float:
    """How wide `text` is, in points, at `size`."""
    widths = _WIDTHS[bold]
    return sum(widths[byte] for byte in encode(text)) * size / 1000


def wrap(text: str, width: float, size: float, bold: bool = False) -> list[str]:
    """
    `text` broken into lines no wider than `width`, at spaces where it can be,
    and inside a word only when the word alone is too wide. Always at least one
    line, so an empty value still takes its row.
    """
    lines: list[str] = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if text_width(candidate, size, bold) <= width:
            line = candidate
            continue
        if line:
            lines.append(line)
        line = word
        while text_width(line, size, bold) > width and len(line) > 1:
            cut = len(line) - 1
            while cut > 1 and text_width(line[:cut], size, bold) > width:
                cut -= 1
            lines.append(line[:cut])
            line = line[cut:]
    lines.append(line)
    return lines


def _escape(data: bytes) -> bytes:
    return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _num(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def _rgb(color: str) -> str:
    """'#2e7a4c' as PDF's three numbers from 0 to 1."""
    color = color.lstrip("#")
    return " ".join(_num(int(color[i : i + 2], 16) / 255) for i in (0, 2, 4))


# How far a cubic Bézier's handles sit along a quarter circle's tangents.
_KAPPA = 0.5522847498


class Page:
    """One page's drawing. Every call draws inside its own saved state (q … Q)."""

    def __init__(self, width: float, height: float):
        self.width = width
        self.height = height
        self._ops: list[bytes] = []

    def _y(self, y: float) -> float:
        return self.height - y

    def _point(self, x: float, y: float) -> str:
        return f"{_num(x)} {_num(self._y(y))}"

    def _paint(self, path: str, fill: str | None, stroke: str | None, width: float, extra: str = "") -> None:
        if fill is None and stroke is None:
            return
        state = []
        if fill is not None:
            state.append(f"{_rgb(fill)} rg")
        if stroke is not None:
            state.append(f"{_rgb(stroke)} RG {_num(width)} w")
        if extra:
            state.append(extra)
        paint = "B" if fill is not None and stroke is not None else "f" if fill is not None else "S"
        self._ops.append(f"q {' '.join(state)} {path} {paint} Q".encode("ascii"))

    def text(
        self,
        x: float,
        y: float,
        text: str,
        *,
        size: float = 10,
        bold: bool = False,
        color: str = "#000000",
        align: str = "left",
    ) -> float:
        """
        Write one line with its baseline at `y`. `align` says what `x` is: the
        line's left edge, its right edge ("right") or its middle ("center").
        Returns the line's width.
        """
        width = text_width(text, size, bold)
        if align == "right":
            x -= width
        elif align == "center":
            x -= width / 2
        font = "F2" if bold else "F1"
        self._ops.append(
            f"q {_rgb(color)} rg BT /{font} {_num(size)} Tf {self._point(x, y)} Td (".encode("ascii")
            + _escape(encode(text))
            + b") Tj ET Q"
        )
        return width

    def line(self, x1: float, y1: float, x2: float, y2: float, *, color: str = "#000000", width: float = 0.5) -> None:
        self._paint(f"{self._point(x1, y1)} m {self._point(x2, y2)} l", None, color, width)

    def rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        fill: str | None = None,
        stroke: str | None = None,
        width: float = 0.5,
    ) -> None:
        """A rectangle with its top-left corner at (x, y)."""
        self._paint(f"{_num(x)} {_num(self._y(y + h))} {_num(w)} {_num(h)} re", fill, stroke, width)

    def rounded_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        radius: float,
        *,
        fill: str | None = None,
        stroke: str | None = None,
        width: float = 0.5,
    ) -> None:
        """A rectangle with quarter-circle corners of `radius`."""
        r = min(radius, w / 2, h / 2)
        k = r * _KAPPA
        right, bottom = x + w, y + h
        self.path(
            [
                ("M", x + r, y),
                ("L", right - r, y),
                ("C", right - r + k, y, right, y + r - k, right, y + r),
                ("L", right, bottom - r),
                ("C", right, bottom - r + k, right - r + k, bottom, right - r, bottom),
                ("L", x + r, bottom),
                ("C", x + r - k, bottom, x, bottom - r + k, x, bottom - r),
                ("L", x, y + r),
                ("C", x, y + r - k, x + r - k, y, x + r, y),
                ("Z",),
            ],
            fill=fill,
            stroke=stroke,
            width=width,
        )

    def path(
        self,
        commands: list[tuple],
        *,
        fill: str | None = None,
        stroke: str | None = None,
        width: float = 1,
        origin: tuple[float, float] = (0, 0),
        scale: float = 1,
        cap: str = "butt",
        join: str = "miter",
    ) -> None:
        """
        A path of ("M", x, y), ("L", x, y), ("C", x1, y1, x2, y2, x, y) and
        ("Z",), as in SVG, y downwards. Each point is placed at origin + point ×
        scale, so an icon drawn on its own grid can be put anywhere at any size.
        `cap` and `join` are "butt"/"round"/"square" and "miter"/"round"/"bevel".
        """
        ox, oy = origin
        parts = []
        for name, *numbers in commands:
            points = [
                self._point(ox + numbers[i] * scale, oy + numbers[i + 1] * scale)
                for i in range(0, len(numbers), 2)
            ]
            if name == "M":
                parts.append(f"{points[0]} m")
            elif name == "L":
                parts.append(f"{points[0]} l")
            elif name == "C":
                parts.append(f"{' '.join(points)} c")
            elif name == "Z":
                parts.append("h")
            else:
                raise ValueError(f"unknown path command {name!r}")
        caps = {"butt": 0, "round": 1, "square": 2}
        joins = {"miter": 0, "round": 1, "bevel": 2}
        extra = f"{caps[cap]} J {joins[join]} j"
        self._paint(" ".join(parts), fill, stroke, width * scale, extra)

    def content(self) -> bytes:
        return b"\n".join(self._ops)


def _date(moment: datetime) -> str:
    """A PDF date: D:YYYYMMDDHHmmSS with the zone, e.g. +05'30'."""
    stamp = moment.strftime("D:%Y%m%d%H%M%S")
    offset = moment.utcoffset()
    if offset is None:
        return stamp
    minutes = int(offset.total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    minutes = abs(minutes)
    return f"{stamp}{sign}{minutes // 60:02d}'{minutes % 60:02d}'"


class Document:
    """
    Pages, then `render()` for the file's bytes.

        doc = Document(title="Invoice")
        page = doc.add_page()
        page.text(48, 60, "Hello", size=12, bold=True)
        data = doc.render()
    """

    def __init__(self, *, title: str = "", author: str = "", created: datetime | None = None):
        self.title = title
        self.author = author
        self.created = created
        self.pages: list[Page] = []

    def add_page(self, size: tuple[float, float] = A4) -> Page:
        page = Page(*size)
        self.pages.append(page)
        return page

    def render(self) -> bytes:
        """
        The whole file. Objects: 1 catalog, 2 page tree, 3 and 4 the two fonts,
        5 the document's info, then each page and its content stream. The cross
        reference table gives each object's byte offset, which readers use to
        find them.
        """
        page_ids = [6 + 2 * index for index in range(len(self.pages))]
        objects: list[bytes] = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids ["
            + " ".join(f"{pid} 0 R" for pid in page_ids).encode("ascii")
            + f"] /Count {len(self.pages)} >>".encode("ascii"),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
            self._info(),
        ]
        for page, pid in zip(self.pages, page_ids):
            content = page.content()
            objects.append(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {_num(page.width)} {_num(page.height)}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {pid + 1} 0 R >>".encode("ascii")
            )
            objects.append(
                f"<< /Length {len(content)} >>\nstream\n".encode("ascii") + content + b"\nendstream"
            )

        # The second line's high bytes tell transfer tools the file is binary.
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
        xref = len(out)
        out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
        out += b"0000000000 65535 f \n"
        for offset in offsets:
            out += f"{offset:010d} 00000 n \n".encode("ascii")
        out += (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 5 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n"
        ).encode("ascii")
        return bytes(out)

    def _info(self) -> bytes:
        fields = [b"/Producer (StomatalWorld)"]
        if self.title:
            fields.append(b"/Title (" + _escape(encode(self.title)) + b")")
        if self.author:
            fields.append(b"/Author (" + _escape(encode(self.author)) + b")")
        if self.created:
            fields.append(f"/CreationDate ({_date(self.created)})".encode("ascii"))
        return b"<< " + b" ".join(fields) + b" >>"
