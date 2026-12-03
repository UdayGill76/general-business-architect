from dataclasses import dataclass, field
from typing import Callable

from app.cards import ornaments as o
from app.models.schemas import CardTemplateInfo


@dataclass(frozen=True)
class Placement:
    svg: Callable[[], str]
    css: str


@dataclass(frozen=True)
class CardTemplate:
    id: str
    name: str
    style: str
    description: str
    bg: str
    ink: str
    accent: str
    muted: str
    display_font: str
    body_font: str
    hi_display_font: str
    hi_body_font: str
    name_size: str = "17mm"
    kicker_font: str = ""
    frame: str = ""
    placements: tuple[Placement, ...] = field(default_factory=tuple)
    extra_css: str = ""
    # The event kinds (app/planning/templates.py EventKind) this design suits. A
    # conference gets typographic, sober cards; a wedding gets the ornate ones.
    kinds: tuple[str, ...] = ("wedding",)

    def info(self) -> CardTemplateInfo:
        return CardTemplateInfo(id=self.id, name=self.name, style=self.style, description=self.description,
                                palette=[self.bg, self.ink, self.accent], kinds=list(self.kinds))


TEMPLATES: list[CardTemplate] = [
    CardTemplate(
        id="marigold",
        kinds=("wedding", "religious"),
        name="Marigold Toran",
        style="Traditional",
        description="Cream card under a hanging string of marigolds, maroon serif lettering.",
        bg="#fbf3e2", ink="#6b1d1d", accent="#d9660f", muted="#8a5a3c",
        display_font="Playfair Display", body_font="Cormorant Garamond",
        hi_display_font="Rozha One", hi_body_font="Tiro Devanagari Hindi",
        placements=(Placement(lambda: o.marigold_toran(), "top:-1mm;left:0;width:100%;"),),
        extra_css=".content{padding-top:36mm}",
    ),
    CardTemplate(
        id="royal",
        name="Royal Maroon & Gold",
        style="Traditional",
        description="Deep maroon with a double gold frame and hand-drawn corner flourishes.",
        bg="#5a0f1c", ink="#f6dc9a", accent="#e2b65a", muted="#e9c98a",
        display_font="Marcellus", body_font="Cormorant Garamond",
        hi_display_font="Rozha One", hi_body_font="Tiro Devanagari Hindi",
        frame="border:0.6mm solid var(--accent);outline:0.3mm solid var(--accent);outline-offset:-2.4mm;",
        placements=(
            Placement(lambda: o.corner_flourish("#e2b65a"), "top:7mm;left:7mm;width:24mm;"),
            Placement(lambda: o.corner_flourish("#e2b65a"), "top:7mm;right:7mm;width:24mm;transform:scaleX(-1);"),
            Placement(lambda: o.corner_flourish("#e2b65a"), "bottom:7mm;left:7mm;width:24mm;transform:scaleY(-1);"),
            Placement(lambda: o.corner_flourish("#e2b65a"), "bottom:7mm;right:7mm;width:24mm;transform:scale(-1,-1);"),
        ),
    ),
    CardTemplate(
        id="mehendi",
        name="Mehendi Vines",
        style="Traditional",
        description="Warm sand paper with henna-brown vines curling in from two corners.",
        bg="#f3e3c7", ink="#5b3417", accent="#8a4b1f", muted="#7a5233",
        display_font="Great Vibes", body_font="Cormorant Garamond",
        hi_display_font="Kalam", hi_body_font="Kalam",
        name_size="20mm", kicker_font="Cormorant Garamond",
        placements=(
            Placement(lambda: o.henna_vine("#8a4b1f"), "bottom:3mm;left:3mm;width:30mm;height:30mm;"),
            Placement(lambda: o.henna_vine("#8a4b1f"), "top:3mm;right:3mm;width:30mm;height:30mm;transform:rotate(180deg);"),
        ),
        extra_css=".content{padding:24mm 16mm}",
    ),
    CardTemplate(
        id="lotus",
        kinds=("wedding", "religious"),
        name="Lotus Pond",
        style="Modern traditional",
        description="Soft blush-to-mint wash with a single drawn lotus above the names.",
        bg="linear-gradient(170deg,#fde8ec 0%,#f6efe6 55%,#e3f2ea 100%)", ink="#2f3b3a", accent="#c8566f", muted="#5d6f6b",
        display_font="Playfair Display", body_font="Cormorant Garamond",
        hi_display_font="Tiro Devanagari Hindi", hi_body_font="Tiro Devanagari Hindi",
        placements=(Placement(lambda: o.lotus("#f7b8c6", "#fde3e9", "#c8566f"), "top:12mm;left:30%;width:40%;"),),
        extra_css=".content{padding-top:40mm}",
    ),
    CardTemplate(
        id="ivory",
        kinds=("wedding", "private_party", "birthday", "other"),
        name="Minimal Ivory",
        style="Modern",
        description="Typography first: ivory stock, letter-spaced capitals and one thin gold rule.",
        bg="#fbf8f1", ink="#1f1d1a", accent="#b08d3c", muted="#6f675b",
        display_font="Cormorant Garamond", body_font="Cormorant Garamond",
        hi_display_font="Tiro Devanagari Hindi", hi_body_font="Mukta",
        name_size="15mm",
        extra_css=".names .en{text-transform:uppercase;letter-spacing:.18em;font-weight:400}.kicker{letter-spacing:.4em}",
    ),
    CardTemplate(
        id="shamiana",
        kinds=("wedding", "private_party"),
        name="Midnight Shamiana",
        style="Modern traditional",
        description="Indigo night sky under strings of warm bulb lights, marigold-gold lettering.",
        bg="radial-gradient(120% 80% at 50% 0%,#2b2350 0%,#16132a 60%,#0f0c1d 100%)", ink="#fbe9c3", accent="#ffb547", muted="#cdbfe6",
        display_font="Marcellus", body_font="Mukta",
        hi_display_font="Yatra One", hi_body_font="Mukta",
        placements=(Placement(lambda: o.string_lights(wire="#5b4d86"), "top:0;left:0;width:100%;"),),
        extra_css=".content{padding-top:30mm}",
    ),
    CardTemplate(
        id="peacock",
        name="Peacock Teal",
        style="Traditional",
        description="Deep teal with an abstract gold-and-blue peacock fan rising from the foot of the card.",
        bg="#0d3b3e", ink="#f3e2b3", accent="#d9b45a", muted="#a9d3cf",
        display_font="Playfair Display", body_font="Cormorant Garamond",
        hi_display_font="Rozha One", hi_body_font="Tiro Devanagari Hindi",
        placements=(Placement(lambda: o.peacock_fan("#d9b45a", "#1f8a8a", "#1d4fa3"), "bottom:0;left:16%;width:68%;"),),
        extra_css=".content{padding-top:12mm;padding-bottom:50mm}",
    ),
    CardTemplate(
        id="rangoli",
        kinds=("wedding", "religious", "private_party"),
        name="Rangoli Geometric",
        style="Modern",
        description="Crisp white with a bold geometric rangoli in magenta, saffron and teal.",
        bg="#ffffff", ink="#262626", accent="#c2185b", muted="#555555",
        display_font="Mukta", body_font="Mukta",
        hi_display_font="Mukta", hi_body_font="Mukta",
        name_size="15mm",
        placements=(Placement(lambda: o.rangoli(["#c2185b", "#f57c00", "#00897b", "#ffca28"]), "top:9mm;left:32%;width:36%;"),),
        extra_css=".content{padding-top:50mm}.names .en{font-weight:700}",
    ),
    CardTemplate(
        id="phulkari",
        kinds=("wedding", "private_party"),
        name="Phulkari Bloom",
        style="Traditional",
        description="Mustard and red geometric bands inspired by Punjabi phulkari embroidery.",
        bg="#fff7e6", ink="#5c1a0b", accent="#c62828", muted="#7a4a2a",
        display_font="Playfair Display", body_font="Cormorant Garamond",
        hi_display_font="Rozha One", hi_body_font="Tiro Devanagari Hindi",
        placements=(
            Placement(lambda: o.phulkari_band(["#c62828", "#f9a825", "#fff3c4", "#2e7d32"]), "top:0;left:0;width:100%;height:12mm;"),
            Placement(lambda: o.phulkari_band(["#c62828", "#f9a825", "#fff3c4", "#2e7d32"]), "bottom:0;left:0;width:100%;height:12mm;"),
        ),
        extra_css=".content{padding-top:22mm;padding-bottom:20mm}",
    ),
    CardTemplate(
        id="summit",
        name="Summit Navy",
        style="Professional",
        description="White stock under a navy header band, clean sans-serif type and one blue rule.",
        bg="#ffffff", ink="#14213d", accent="#2563c9", muted="#4a5568",
        display_font="Inter", body_font="Inter", hi_display_font="Mukta", hi_body_font="Mukta",
        name_size="10.5mm", kicker_font="Inter",
        placements=(Placement(lambda: o.summit_band("#14213d", "#9fb3d1", "#2563c9"), "top:0;left:0;width:100%;height:30mm;"),),
        extra_css=(".content{padding-top:40mm;padding-bottom:16mm}.names .en{font-weight:700;letter-spacing:-.01em}"
                   ".kicker{letter-spacing:.22em}.guest{border-color:#d5dce6}"),
        kinds=("conference", "other"),
    ),
    CardTemplate(
        id="keynote",
        name="Keynote Grid",
        style="Professional",
        description="Typography on a faint engineering grid with two vermilion blocks. Reads like a programme.",
        bg="#fbfbf9", ink="#111111", accent="#e4572e", muted="#555555",
        display_font="Space Grotesk", body_font="Inter", hi_display_font="Mukta", hi_body_font="Mukta",
        name_size="11mm", kicker_font="Space Grotesk",
        placements=(Placement(lambda: o.keynote_grid("#d9d9d4", "#e4572e"), "inset:0;"),),
        extra_css=(".names .en{font-weight:700;letter-spacing:-.02em;text-align:left}"
                   ".stack{align-items:flex-start;text-align:left}.content{justify-content:flex-start;text-align:left}"
                   ".guest{border-color:#111}"),
        kinds=("conference", "college_fest", "other"),
    ),
    CardTemplate(
        id="campus",
        name="Campus Crest",
        style="Academic",
        description="Ivory card with a bottle-green laurel and serif lettering, for institutes and societies.",
        bg="#f8f6f0", ink="#1d3b2f", accent="#1d4d3a", muted="#5a6b62",
        display_font="Playfair Display", body_font="Inter", hi_display_font="Tiro Devanagari Hindi", hi_body_font="Mukta",
        name_size="11mm", kicker_font="Inter",
        frame="border:0.35mm solid #1d4d3a;outline:0.2mm solid #b8a46a;outline-offset:-2mm;",
        placements=(Placement(lambda: o.laurel("#1d4d3a"), "top:13mm;left:35%;width:30%;"),),
        extra_css=".content{padding-top:38mm}.names .en{font-weight:700}",
        kinds=("conference", "college_fest", "other"),
    ),
    CardTemplate(
        id="confetti",
        name="Confetti Pop",
        style="Playful",
        description="Cream card with bright confetti round the edges and rounded, friendly lettering.",
        bg="#fffaf1", ink="#2a2540", accent="#ef476f", muted="#5c5675",
        display_font="Fredoka", body_font="Fredoka", hi_display_font="Mukta", hi_body_font="Mukta",
        name_size="15mm", kicker_font="Fredoka",
        placements=(Placement(lambda: o.confetti(["#ef476f", "#ffd166", "#06d6a0", "#118ab2", "#8338ec"]), "inset:0;"),),
        extra_css=".names .en{font-weight:700}.guest{border-color:#ffd166}",
        kinds=("birthday", "private_party", "college_fest", "other"),
    ),
    CardTemplate(
        id="balloons",
        name="Balloon Bunch",
        style="Playful",
        description="Soft sky-blue card with a bunch of balloons floating over the name.",
        bg="linear-gradient(180deg,#e7f3ff 0%,#fff8ef 100%)", ink="#23324a", accent="#ff7a59", muted="#5a6a80",
        display_font="Fredoka", body_font="Fredoka", hi_display_font="Mukta", hi_body_font="Mukta",
        name_size="16mm", kicker_font="Fredoka",
        placements=(Placement(lambda: o.balloons(["#ff7a59", "#ffc145", "#5bc0eb", "#9bc53d", "#c06cf0"], "#8a96a8"),
                              "top:5mm;left:22%;width:56%;"),),
        extra_css=".content{padding-top:56mm}.names .en{font-weight:700}",
        kinds=("birthday", "private_party"),
    ),
    CardTemplate(
        id="stage",
        name="Stage Lights",
        style="Bold",
        description="Near-black card with coloured spotlight beams and tall, tight lettering. Made for a gig.",
        bg="#0d0d12", ink="#f5f5f7", accent="#ffd23f", muted="#b9b9c6",
        display_font="Space Grotesk", body_font="Inter", hi_display_font="Mukta", hi_body_font="Mukta",
        name_size="16mm", kicker_font="Space Grotesk",
        placements=(Placement(lambda: o.stage_beams(["#ff3d7f", "#ffd23f", "#3dd6ff"]), "inset:0;"),),
        extra_css=(".content{padding-top:34mm}.names .en{font-weight:700;text-transform:uppercase;letter-spacing:-.01em;"
                   "line-height:.95}.guest{border-color:#ffd23f}"),
        kinds=("concert", "college_fest", "private_party"),
    ),
    CardTemplate(
        id="fest",
        name="Fest Poster",
        style="Bold",
        description="Saffron poster with a halftone burst and heavy capitals, for fests and campus nights.",
        bg="#ffb703", ink="#1b1b1b", accent="#d62828", muted="#3d2c00",
        display_font="Space Grotesk", body_font="Space Grotesk", hi_display_font="Mukta", hi_body_font="Mukta",
        name_size="17mm", kicker_font="Space Grotesk",
        placements=(Placement(lambda: o.halftone("#fb5607"), "top:0;left:0;width:100%;height:60mm;"),
                    Placement(lambda: o.halftone("#fb5607"), "bottom:0;left:0;width:100%;height:30mm;transform:scaleY(-1);")),
        extra_css=(".content{padding-bottom:24mm}"".names .en{font-weight:700;text-transform:uppercase;line-height:.92;letter-spacing:-.02em}"
                   ".kicker{color:#1b1b1b}.guest{border-color:#1b1b1b}"),
        kinds=("college_fest", "concert"),
    ),
    CardTemplate(
        id="diya",
        name="Diya Glow",
        style="Traditional",
        description="Warm cream card with a lit diya and maroon lettering, for a puja, path or havan.",
        bg="radial-gradient(90% 60% at 50% 12%,#fff1d0 0%,#fbf4e6 60%,#f5e9d3 100%)", ink="#5a1a12", accent="#c2410c",
        muted="#7c4a32",
        display_font="Marcellus", body_font="Cormorant Garamond", hi_display_font="Rozha One", hi_body_font="Tiro Devanagari Hindi",
        frame="border:0.4mm solid #c2410c;outline:0.2mm solid #e0a34a;outline-offset:-2.2mm;",
        placements=(Placement(lambda: o.diya("#f59e0b", "#9a3412", "#fcd34d"), "top:12mm;left:34%;width:32%;"),),
        extra_css=".content{padding-top:40mm}",
        kinds=("religious",),
    ),
]

TEMPLATES_BY_ID = {t.id: t for t in TEMPLATES}


def templates_for(kind: str | None) -> list[CardTemplate]:
    """The designs offered for an event kind, best fits first. A kind with no designs of
    its own falls back to the general ones."""
    kind = kind or "other"
    own = [t for t in TEMPLATES if kind in t.kinds]
    return own or [t for t in TEMPLATES if "other" in t.kinds]
