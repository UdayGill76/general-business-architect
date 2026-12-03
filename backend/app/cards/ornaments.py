import math


def _f(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _svg(width: float, height: float, body: str, aspect: str = "xMidYMid meet") -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_f(width)} {_f(height)}" '
        f'preserveAspectRatio="{aspect}">{body}</svg>'
    )


def _flower(cx: float, cy: float, r: float, petal: str, centre: str, petals: int = 10) -> str:
    parts = []
    for i in range(petals):
        a = 2 * math.pi * i / petals
        parts.append(f'<circle cx="{_f(cx + r * 0.62 * math.cos(a))}" cy="{_f(cy + r * 0.62 * math.sin(a))}" r="{_f(r * 0.42)}" fill="{petal}"/>')
    parts.append(f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r * 0.45)}" fill="{centre}"/>')
    return "".join(parts)


def marigold_toran(width: float = 200, petal_a: str = "#f28c18", petal_b: str = "#ffc233", leaf: str = "#3f7d3a") -> str:
    body = [f'<path d="M0 6 Q {_f(width / 2)} 14 {_f(width)} 6" stroke="{leaf}" stroke-width="1.6" fill="none"/>']
    strands = 13
    for i in range(strands):
        x = width * (i + 0.5) / strands
        sag = 6 + 8 * math.sin(math.pi * (i + 0.5) / strands)
        length = 2 + (1 if i % 2 else 2)
        body.append(f'<line x1="{_f(x)}" y1="{_f(sag)}" x2="{_f(x)}" y2="{_f(sag + length * 7)}" stroke="{leaf}" stroke-width="0.5"/>')
        for j in range(length):
            colour = petal_a if (i + j) % 2 == 0 else petal_b
            body.append(_flower(x, sag + 4 + j * 7, 3.4, colour, "#c4570e"))
        tip = sag + 4 + length * 7
        body.append(f'<path d="M{_f(x)} {_f(tip - 2)} q 2.4 3 0 6 q -2.4 -3 0 -6z" fill="{leaf}"/>')
    for i in range(strands + 1):
        x = width * i / strands
        body.append(f'<ellipse cx="{_f(x)}" cy="{_f(8 + 7 * math.sin(math.pi * i / strands))}" rx="4.2" ry="1.7" '
                    f'fill="{leaf}" transform="rotate({-25 if i % 2 else 25} {_f(x)} {_f(8 + 7 * math.sin(math.pi * i / strands))})"/>')
    return _svg(width, 44, "".join(body))


def corner_flourish(colour: str, size: float = 60) -> str:
    path = (
        f"M2 {_f(size - 2)} L2 18 Q2 2 18 2 L{_f(size - 2)} 2 "
        f"M8 {_f(size - 8)} L8 22 Q8 8 22 8 L{_f(size - 8)} 8 "
        "M14 30 C14 20 20 14 30 14 C24 18 22 22 22 30 C22 36 28 40 34 36 "
        "M30 14 C40 14 46 22 40 28"
    )
    dots = "".join(f'<circle cx="{_f(c)}" cy="{_f(c)}" r="{_f(r)}" fill="{colour}"/>' for c, r in ((18, 2.2), (26, 1.4), (32, 0.9)))
    return _svg(size, size, f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="1.1" stroke-linecap="round"/>{dots}')


def henna_vine(colour: str, width: float = 120, height: float = 120) -> str:
    parts = []
    path = "M4 116 C 30 110, 20 80, 44 74 S 70 40, 96 36 S 112 10, 116 4"
    parts.append(f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="1.3" stroke-linecap="round"/>')
    for i, (x, y, angle) in enumerate([(22, 98, -40), (36, 80, 30), (56, 66, -50), (70, 50, 20), (88, 38, -60), (104, 22, 15)]):
        parts.append(f'<path d="M{x} {y} q 7 -7 14 0 q -7 7 -14 0z" fill="none" stroke="{colour}" stroke-width="0.9" '
                     f'transform="rotate({angle} {x} {y})"/>')
        parts.append(f'<circle cx="{x}" cy="{y}" r="1.1" fill="{colour}"/>')
    for k in range(3):
        cx, cy, r = 30 + k * 30, 104 - k * 30, 6 - k
        parts.append(f'<path d="M{cx} {cy} m -{r} 0 a {r} {r} 0 1 1 {r * 2} 0 a {r * 0.6} {r * 0.6} 0 1 1 -{r * 1.2} 0" '
                     f'fill="none" stroke="{colour}" stroke-width="0.8"/>')
    for x in range(10, 116, 9):
        parts.append(f'<circle cx="{x}" cy="{118 - x * 0.1}" r="0.7" fill="{colour}"/>')
    return _svg(width, height, "".join(parts))


def lotus(petal: str, inner: str, line: str) -> str:
    parts = []
    base_x, base_y = 100, 92
    for spread, length, fill in ((70, 62, petal), (45, 70, inner), (20, 76, petal), (0, 80, inner)):
        for sign in ((-1, 1) if spread else (1,)):
            angle = sign * spread
            parts.append(
                f'<path d="M{base_x} {base_y} C {base_x - 16} {base_y - length * 0.45}, {base_x - 8} {base_y - length * 0.85}, '
                f'{base_x} {base_y - length} C {base_x + 8} {base_y - length * 0.85}, {base_x + 16} {base_y - length * 0.45}, '
                f'{base_x} {base_y}z" fill="{fill}" stroke="{line}" stroke-width="0.8" '
                f'transform="rotate({angle} {base_x} {base_y})"/>'
            )
    parts.append(f'<path d="M30 96 Q100 108 170 96" fill="none" stroke="{line}" stroke-width="1"/>')
    parts.append(f'<path d="M50 102 Q100 112 150 102" fill="none" stroke="{line}" stroke-width="0.7" opacity=".6"/>')
    return _svg(200, 112, "".join(parts))


def string_lights(width: float = 200, wire: str = "#2a2340", bulb: str = "#ffcf6b", glow: str = "#ffb547") -> str:
    parts = [
        '<defs><radialGradient id="g"><stop offset="0" stop-color="#fff6d8"/>'
        f'<stop offset=".45" stop-color="{bulb}"/><stop offset="1" stop-color="{glow}" stop-opacity="0"/></radialGradient></defs>'
    ]
    for row, (y0, sag) in enumerate(((4, 16), (2, 26))):
        parts.append(f'<path d="M0 {y0} Q {_f(width / 2)} {y0 + sag * 2} {_f(width)} {y0}" fill="none" stroke="{wire}" stroke-width=".8"/>')
        count = 11 if row == 0 else 9
        for i in range(count):
            t = (i + 0.5) / count
            x = width * t
            y = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * (y0 + sag * 2) + t ** 2 * y0
            parts.append(f'<circle cx="{_f(x)}" cy="{_f(y + 3)}" r="6" fill="url(#g)"/>')
            parts.append(f'<circle cx="{_f(x)}" cy="{_f(y + 3)}" r="1.7" fill="#fff3cf"/>')
    return _svg(width, 64, "".join(parts))


def peacock_fan(gold: str, teal: str, blue: str) -> str:
    parts = []
    cx, cy = 100, 110
    for i in range(13):
        angle = math.radians(-160 + i * (140 / 12))
        x, y = cx + 88 * math.cos(angle), cy + 88 * math.sin(angle)
        parts.append(f'<line x1="{cx}" y1="{cy}" x2="{_f(x)}" y2="{_f(y)}" stroke="{gold}" stroke-width=".6"/>')
        rot = math.degrees(angle) + 90
        for rx, ry, colour in ((9, 13, gold), (6.5, 9.5, teal), (4, 6, blue), (1.8, 2.8, "#111")):
            parts.append(f'<ellipse cx="{_f(x)}" cy="{_f(y)}" rx="{rx}" ry="{ry}" fill="{colour}" '
                         f'transform="rotate({_f(rot)} {_f(x)} {_f(y)})"/>')
    return _svg(200, 112, "".join(parts))


def rangoli(colours: list[str], size: float = 200) -> str:
    c = size / 2
    parts = []
    for ring, (n, r, petal_len, colour) in enumerate(((16, 86, 14, colours[0]), (12, 66, 18, colours[1]), (8, 44, 22, colours[2]))):
        for i in range(n):
            a = 360 * i / n + (ring * 7.5)
            parts.append(
                f'<path d="M{_f(c)} {_f(c - r + petal_len)} L{_f(c - petal_len * 0.45)} {_f(c - r + petal_len * 0.5)} '
                f'L{_f(c)} {_f(c - r)} L{_f(c + petal_len * 0.45)} {_f(c - r + petal_len * 0.5)}z" '
                f'fill="{colour}" transform="rotate({_f(a)} {_f(c)} {_f(c)})"/>'
            )
        parts.append(f'<circle cx="{_f(c)}" cy="{_f(c)}" r="{_f(r - petal_len - 3)}" fill="none" stroke="{colour}" stroke-width="1"/>')
    for i in range(24):
        a = 2 * math.pi * i / 24
        parts.append(f'<circle cx="{_f(c + 94 * math.cos(a))}" cy="{_f(c + 94 * math.sin(a))}" r="1.8" fill="{colours[1]}"/>')
    parts.append(_flower(c, c, 12, colours[3], colours[0], 8))
    return _svg(size, size, "".join(parts))


def phulkari_band(colours: list[str], width: float = 200, height: float = 22) -> str:
    parts = [f'<rect width="{_f(width)}" height="{_f(height)}" fill="{colours[0]}"/>']
    step = height
    for i in range(int(width / step) + 1):
        x = i * step + step / 2
        y = height / 2
        for k, colour in enumerate(colours[1:4]):
            s = (height / 2 - 2) * (1 - k * 0.3)
            parts.append(f'<path d="M{_f(x)} {_f(y - s)} L{_f(x + s)} {_f(y)} L{_f(x)} {_f(y + s)} L{_f(x - s)} {_f(y)}z" fill="{colour}"/>')
    return _svg(width, height, "".join(parts), "none")


def gold_rule(colour: str, width: float = 120) -> str:
    return _svg(width, 10, f'<line x1="0" y1="5" x2="{_f(width / 2 - 8)}" y2="5" stroke="{colour}" stroke-width=".7"/>'
                f'<path d="M{_f(width / 2)} 1 L{_f(width / 2 + 4)} 5 L{_f(width / 2)} 9 L{_f(width / 2 - 4)} 5z" fill="{colour}"/>'
                f'<line x1="{_f(width / 2 + 8)}" y1="5" x2="{_f(width)}" y2="5" stroke="{colour}" stroke-width=".7"/>')


# ---- Ornaments for events other than weddings ---------------------------------------
# Drawn in code like the ones above, so every card is original and needs no image files.
# Positions come from a fixed seed: the same template always draws the same card.


def _rng(seed: int):
    state = [seed]

    def next_value() -> float:
        state[0] = (state[0] * 1103515245 + 12345) % 2147483648
        return state[0] / 2147483648

    return next_value


def summit_band(dark: str, light: str, accent: str, width: float = 200) -> str:
    """A conference header: a solid band, a thin accent rule and a row of tick marks."""
    body = [f'<rect x="0" y="0" width="{_f(width)}" height="22" fill="{dark}"/>',
            f'<rect x="0" y="22" width="{_f(width)}" height="1.6" fill="{accent}"/>']
    for i in range(0, int(width), 4):
        h = 3.2 if i % 20 == 0 else 1.6
        body.append(f'<rect x="{i}" y="{_f(25.5)}" width="0.35" height="{_f(h)}" fill="{light}"/>')
    return _svg(width, 30, "".join(body), "xMidYMin slice")


def keynote_grid(line: str, accent: str, width: float = 120, height: float = 170) -> str:
    """A quiet engineering grid with one accent block, for typography-led cards."""
    body = []
    for x in range(0, int(width) + 1, 10):
        body.append(f'<line x1="{x}" y1="0" x2="{x}" y2="{_f(height)}" stroke="{line}" stroke-width="0.18"/>')
    for y in range(0, int(height) + 1, 10):
        body.append(f'<line x1="0" y1="{y}" x2="{_f(width)}" y2="{y}" stroke="{line}" stroke-width="0.18"/>')
    body.append(f'<rect x="10" y="10" width="20" height="3" fill="{accent}"/>')
    body.append(f'<rect x="{_f(width - 30)}" y="{_f(height - 13)}" width="20" height="3" fill="{accent}"/>')
    return _svg(width, height, "".join(body), "xMidYMid slice")


def laurel(colour: str) -> str:
    """Two laurel branches rising from a tied base and opening at the top, for academic
    events. Leaves sit in pairs along each stem, pointing up the branch."""
    cx, cy, r = 50.0, 32.0, 24.0
    body = []
    for side in (1, -1):
        degrees = [90 + side * (18 + 120 * i / 9) for i in range(10)]
        points = [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in degrees]
        path = "M" + " L".join(f"{_f(x)} {_f(y)}" for x, y in points)
        body.append(f'<path d="{path}" stroke="{colour}" stroke-width="0.9" fill="none" stroke-linecap="round"/>')
        for i, (a, (x, y)) in enumerate(zip(degrees, points)):
            if i == 0:
                continue
            size = 1 - i / 14
            for offset in (-1, 1):
                nx = x + offset * 2.6 * math.cos(math.radians(a))
                ny = y + offset * 2.6 * math.sin(math.radians(a))
                tilt = a + side * (90 - offset * 35)
                body.append(f'<ellipse cx="{_f(nx)}" cy="{_f(ny)}" rx="{_f(1.5 * size)}" ry="{_f(3.6 * size)}" '
                            f'fill="{colour}" transform="rotate({_f(tilt - 90)} {_f(nx)} {_f(ny)})"/>')
    body.append(f'<path d="M44 57 Q 50 53 56 57" stroke="{colour}" stroke-width="1.1" fill="none"/>')
    return _svg(100, 62, "".join(body))


def confetti(colours: list[str], seed: int = 7, width: float = 120, height: float = 170, count: int = 70) -> str:
    """Confetti scattered round the edges, leaving the middle clear for the text."""
    rand = _rng(seed)
    body = []
    placed = 0
    while placed < count:
        x, y = rand() * width, rand() * height
        if 18 < x < width - 18 and 26 < y < height - 26:
            continue
        colour = colours[placed % len(colours)]
        kind = placed % 3
        if kind == 0:
            body.append(f'<circle cx="{_f(x)}" cy="{_f(y)}" r="{_f(0.9 + rand() * 1.1)}" fill="{colour}"/>')
        elif kind == 1:
            body.append(f'<rect x="{_f(x)}" y="{_f(y)}" width="{_f(1.4 + rand())}" height="{_f(3.5 + rand() * 2)}" '
                        f'fill="{colour}" transform="rotate({_f(rand() * 180)} {_f(x)} {_f(y)})"/>')
        else:
            body.append(f'<path d="M{_f(x)} {_f(y)} q 2 -2 4 0 t 4 0" stroke="{colour}" stroke-width="0.9" '
                        f'fill="none" stroke-linecap="round" transform="rotate({_f(rand() * 180)} {_f(x)} {_f(y)})"/>')
        placed += 1
    return _svg(width, height, "".join(body), "xMidYMid slice")


def balloons(colours: list[str], string: str) -> str:
    """A bunch of five balloons on curling strings."""
    spots = [(30, 26, 13), (52, 18, 14), (74, 28, 13), (40, 46, 11), (64, 46, 11)]
    body = []
    for (x, y, r), colour in zip(spots, colours * 2):
        body.append(f'<path d="M{_f(x)} {_f(y + r * 1.15)} q -4 10 0 20 t 0 20" stroke="{string}" stroke-width="0.5" fill="none"/>')
        body.append(f'<ellipse cx="{_f(x)}" cy="{_f(y)}" rx="{_f(r * 0.86)}" ry="{_f(r)}" fill="{colour}"/>')
        body.append(f'<path d="M{_f(x - 1.6)} {_f(y + r + 1.6)} l 1.6 -2 l 1.6 2 z" fill="{colour}"/>')
        body.append(f'<ellipse cx="{_f(x - r * 0.35)}" cy="{_f(y - r * 0.4)}" rx="{_f(r * 0.16)}" ry="{_f(r * 0.3)}" '
                    'fill="#ffffff" opacity="0.45"/>')
    return _svg(100, 90, "".join(body))


def stage_beams(colours: list[str], width: float = 120, height: float = 170) -> str:
    """Spotlight beams fanning down from the top of a dark card."""
    body = ['<defs>']
    for i, colour in enumerate(colours):
        body.append(f'<linearGradient id="beam{i}" x1="0" y1="0" x2="0" y2="1">'
                    f'<stop offset="0" stop-color="{colour}" stop-opacity="0.75"/>'
                    f'<stop offset="1" stop-color="{colour}" stop-opacity="0"/></linearGradient>')
    body.append('</defs>')
    sources = [width * 0.18, width * 0.5, width * 0.82]
    for i, sx in enumerate(sources):
        colour_id = i % len(colours)
        for spread in (-1, 1):
            tip = sx + spread * width * 0.12
            body.append(f'<path d="M{_f(sx - 1.5)} 0 L{_f(sx + 1.5)} 0 L{_f(tip + spread * 18)} {_f(height * 0.8)} '
                        f'L{_f(tip)} {_f(height * 0.8)} Z" fill="url(#beam{colour_id})"/>')
        body.append(f'<rect x="{_f(sx - 4)}" y="0" width="8" height="3" rx="1" fill="{colours[colour_id]}"/>')
    return _svg(width, height, "".join(body), "xMidYMin slice")


def halftone(colour: str, width: float = 120, height: float = 60, step: float = 4.0) -> str:
    """A halftone dot field that fades out, for poster-style fest cards."""
    body = []
    rows, cols = int(height / step), int(width / step)
    for r in range(rows):
        for c in range(cols):
            size = max(0.0, 1.7 * (1 - r / rows) * (0.6 + 0.4 * math.sin(c * 0.5 + r * 0.3)))
            if size > 0.15:
                body.append(f'<circle cx="{_f(c * step + step / 2)}" cy="{_f(r * step + step / 2)}" r="{_f(size)}" fill="{colour}"/>')
    return _svg(width, height, "".join(body), "xMidYMin slice")


def diya(flame: str, bowl: str, glow: str) -> str:
    """An oil lamp with a soft glow, for a puja or path."""
    body = [
        f'<defs><radialGradient id="glow"><stop offset="0" stop-color="{glow}" stop-opacity="0.8"/>'
        f'<stop offset="1" stop-color="{glow}" stop-opacity="0"/></radialGradient></defs>',
        '<circle cx="50" cy="26" r="24" fill="url(#glow)"/>',
        f'<path d="M50 8 C 57 20 56 30 50 34 C 44 30 43 20 50 8 Z" fill="{flame}"/>',
        '<path d="M50 18 C 53 25 52 30 50 32 C 48 30 47 25 50 18 Z" fill="#fff3c4"/>',
        f'<path d="M22 38 Q 50 36 78 38 Q 74 54 50 56 Q 26 54 22 38 Z" fill="{bowl}"/>',
        f'<path d="M30 42 Q 50 46 70 42" stroke="{glow}" stroke-width="1.2" fill="none"/>',
        f'<ellipse cx="50" cy="60" rx="14" ry="2.4" fill="{bowl}" opacity="0.6"/>',
    ]
    return _svg(100, 64, "".join(body))
