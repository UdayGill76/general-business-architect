"""Quantity estimates for event planning, in plain arithmetic. Each calculator takes named
assumptions (with defaults that are common Indian caterer and planner rules of thumb),
returns rows of results, and reports the assumptions it used so the answer card can show
them and let the reader change them. No LLM produces any of these numbers.

The defaults are rules of thumb, not measurements; the card says so."""

import math
from dataclasses import dataclass, field
from typing import Callable

from app.qa.models import AnswerAssumption, AnswerRow


@dataclass
class Spec:
    key: str
    label: str
    default: float
    unit: str = ""
    min: float = 0
    max: float = 100000
    step: float = 1


@dataclass
class Calculator:
    id: str
    title: str
    specs: list[Spec]
    compute: Callable[[dict], tuple[list[AnswerRow], str]]
    keywords: tuple[str, ...] = field(default_factory=tuple)


def up(value: float) -> int:
    return int(math.ceil(value - 1e-9))


def fmt(value: float, unit: str = "") -> str:
    text = f"{value:,.0f}" if float(value).is_integer() or value >= 10 else f"{value:,.1f}"
    return f"{text} {unit}".strip()


GUESTS = Spec("guests", "Guests", 100, "guests", 1, 20000)


def _alcohol(a: dict) -> tuple[list[AnswerRow], str]:
    drinkers = a["guests"] * a["drinking_share"] / 100
    drinks = drinkers * (a["first_hour_drinks"] + max(0, a["hours"] - 1) * a["later_hour_drinks"])
    spirit_drinks = drinks * a["spirits_share"] / 100
    beer_drinks = drinks * a["beer_share"] / 100
    wine_drinks = max(0.0, drinks - spirit_drinks - beer_drinks)
    pegs_per_bottle = 750 / a["peg_ml"]
    spirits = up(spirit_drinks / pegs_per_bottle)
    beer = up(beer_drinks)
    wine = up(wine_drinks / 5)
    non_drinkers = a["guests"] - drinkers
    soft_litres = up(non_drinkers * 0.75 + spirit_drinks * 0.15)
    rows = [
        AnswerRow(label="Spirits (whisky, rum, vodka)", value=f"{spirits} bottles", note=f"750 ml, {a['peg_ml']:.0f} ml pegs"),
        AnswerRow(label="Beer", value=f"{beer} bottles", note="650 ml, one per drink"),
        AnswerRow(label="Wine", value=f"{wine} bottles", note="750 ml, five glasses each"),
        AnswerRow(label="Soft drinks and mixers", value=f"{soft_litres} litres", note="for non-drinkers and mixing"),
        AnswerRow(label="Ice", value=f"{up(a['guests'] * 0.5)} kg", note="about half a kilo per guest"),
        AnswerRow(label="Drinking water", value=f"{up(a['guests'] * 0.75)} litres"),
    ]
    text = (f"For {fmt(a['guests'])} guests over {fmt(a['hours'])} hours, with about {fmt(drinkers)} people "
            f"drinking, plan on roughly {spirits} bottles of spirits, {beer} beers and {wine} bottles of wine.")
    return rows, text


def _food(a: dict) -> tuple[list[AnswerRow], str]:
    g = a["guests"] * (1 + a["buffer"] / 100)
    rows = [
        AnswerRow(label="Starters", value=f"{up(g * a['starters_per_guest'])} pieces",
                  note=f"{fmt(a['starters_per_guest'])} per guest"),
        AnswerRow(label="Rice or biryani (cooked)", value=f"{fmt(g * 0.15, 'kg')}", note="150 g per guest"),
        AnswerRow(label="Dal", value=f"{fmt(g * 0.1, 'kg')}", note="100 g per guest"),
        AnswerRow(label="Paneer or main curry", value=f"{fmt(g * 0.12, 'kg')}", note="120 g per guest"),
        AnswerRow(label="Two vegetable dishes", value=f"{fmt(g * 0.2, 'kg')}", note="100 g each per guest"),
        AnswerRow(label="Rotis and naan", value=f"{up(g * a['breads_per_guest'])} pieces",
                  note=f"{fmt(a['breads_per_guest'])} per guest"),
        AnswerRow(label="Raita and salad", value=f"{fmt(g * 0.13, 'kg')}", note="130 g per guest"),
        AnswerRow(label="Dessert", value=f"{up(g * 2)} pieces", note="two per guest"),
    ]
    text = (f"For {fmt(a['guests'])} guests with a {fmt(a['buffer'])}% buffer, a typical Indian buffet needs about "
            f"{fmt(g * 0.15, 'kg')} of rice, {up(g * a['breads_per_guest'])} rotis and {up(g * 2)} dessert pieces.")
    return rows, text


def _seating(a: dict) -> tuple[list[AnswerRow], str]:
    chairs = up(a["guests"] * a["seated_share"] / 100)
    tables = up(chairs / a["per_table"])
    rows = [
        AnswerRow(label="Chairs", value=f"{chairs}", note=f"{fmt(a['seated_share'])}% of guests seated at once"),
        AnswerRow(label="Round tables", value=f"{tables}", note=f"{fmt(a['per_table'])} per table"),
        AnswerRow(label="Buffet counters", value=f"{max(1, up(a['guests'] / 150))}", note="one per 150 guests"),
        AnswerRow(label="Space for seating", value=f"{fmt(chairs * 1.1)} sq m", note="about 1.1 sq m per seated guest"),
    ]
    text = f"Seat about {chairs} guests at a time: {chairs} chairs around {tables} round tables of {fmt(a['per_table'])}."
    return rows, text


def _parking(a: dict) -> tuple[list[AnswerRow], str]:
    cars = up(a["guests"] * a["by_car_share"] / 100 / a["people_per_car"])
    two_wheelers = up(a["guests"] * a["two_wheeler_share"] / 100 / 1.5)
    rows = [
        AnswerRow(label="Car spaces", value=f"{cars}", note=f"{fmt(a['people_per_car'])} people per car"),
        AnswerRow(label="Two-wheeler spaces", value=f"{two_wheelers}"),
        AnswerRow(label="Parking area", value=f"{fmt(cars * 25 + two_wheelers * 2.5)} sq m",
                  note="25 sq m per car including lanes"),
        AnswerRow(label="Valet or parking staff", value=f"{max(1, up(cars / 40))}", note="one per 40 cars"),
    ]
    text = f"Expect around {cars} cars and {two_wheelers} two-wheelers if guests arrive as assumed below."
    return rows, text


def _generator(a: dict) -> tuple[list[AnswerRow], str]:
    lighting = a["guests"] * 0.04
    load = lighting + a["sound_kw"] + a["kitchen_kw"] + a["ac_kw"]
    kva = load / 0.8 * 1.25
    size = next((s for s in (15, 20, 25, 30, 40, 62.5, 82.5, 125, 160, 200, 250, 320, 400, 500) if s >= kva), up(kva))
    rows = [
        AnswerRow(label="Lighting and decor", value=f"{fmt(lighting)} kW", note="about 40 W per guest"),
        AnswerRow(label="Sound and DJ", value=f"{fmt(a['sound_kw'])} kW"),
        AnswerRow(label="Kitchen and warmers", value=f"{fmt(a['kitchen_kw'])} kW"),
        AnswerRow(label="Air-conditioning or coolers", value=f"{fmt(a['ac_kw'])} kW"),
        AnswerRow(label="Total load", value=f"{fmt(load)} kW"),
        AnswerRow(label="Generator to hire", value=f"{fmt(size)} kVA", note="load ÷ 0.8 power factor, plus 25% headroom"),
    ]
    text = f"A {fmt(size)} kVA generator covers about {fmt(load)} kW of load with headroom."
    return rows, text


def _staff(a: dict) -> tuple[list[AnswerRow], str]:
    servers = up(a["guests"] / a["guests_per_server"])
    bartenders = up(a["guests"] * a["drinking_share"] / 100 / 60) if a["drinking_share"] > 0 else 0
    rows = [
        AnswerRow(label="Serving staff", value=f"{servers}", note=f"one per {fmt(a['guests_per_server'])} guests"),
        AnswerRow(label="Bartenders", value=f"{bartenders}", note="one per 60 drinking guests"),
        AnswerRow(label="Kitchen helpers", value=f"{up(a['guests'] / 50)}", note="one per 50 guests"),
        AnswerRow(label="Cleaning and runners", value=f"{up(a['guests'] / 100)}", note="one per 100 guests"),
        AnswerRow(label="Security or bouncers", value=f"{max(2, up(a['guests'] / 150))}", note="one per 150 guests, at least two"),
    ]
    text = f"Plan for about {servers} serving staff" + (f" and {bartenders} bartenders." if bartenders else ".")
    return rows, text


def _gifts(a: dict) -> tuple[list[AnswerRow], str]:
    households = up(a["guests"] / a["people_per_household"])
    spare = 1 + a["spare"] / 100
    rows = [
        AnswerRow(label="Households", value=f"{households}", note=f"{fmt(a['people_per_household'])} people each"),
        AnswerRow(label="Return gifts", value=f"{up(households * spare)}", note=f"one per household, {fmt(a['spare'])}% spare"),
        AnswerRow(label="Mithai boxes", value=f"{up(households * spare)}", note="one per household"),
        AnswerRow(label="Mithai by weight", value=f"{fmt(households * spare * a['mithai_kg'], 'kg')}",
                  note=f"{fmt(a['mithai_kg'])} kg per box"),
    ]
    text = f"For {fmt(a['guests'])} guests (about {households} households), order {up(households * spare)} return gifts and mithai boxes."
    return rows, text


def _rooms(a: dict) -> tuple[list[AnswerRow], str]:
    rooms = up(a["out_of_town"] / a["per_room"])
    nights = rooms * a["nights"]
    rows = [
        AnswerRow(label="Rooms", value=f"{rooms}", note=f"{fmt(a['per_room'])} guests per room"),
        AnswerRow(label="Room nights", value=f"{nights}", note=f"{fmt(a['nights'])} nights"),
        AnswerRow(label="Pickup cars per arrival wave", value=f"{up(a['out_of_town'] / a['waves'] / 3)}",
                  note=f"{fmt(a['waves'])} arrival waves, 3 guests per car"),
    ]
    text = f"For {fmt(a['out_of_town'])} out-of-town guests, block about {rooms} rooms for {fmt(a['nights'])} nights."
    return rows, text


CALCULATORS = {
    c.id: c
    for c in [
        Calculator("alcohol", "Drinks", [
            GUESTS, Spec("hours", "Hours of drinking", 4, "hours", 1, 12),
            Spec("drinking_share", "Guests who drink", 60, "%", 0, 100, 5),
            Spec("first_hour_drinks", "Drinks in the first hour", 2, "", 0, 5),
            Spec("later_hour_drinks", "Drinks each later hour", 1, "", 0, 3, 0.5),
            Spec("spirits_share", "Drinks that are spirits", 55, "%", 0, 100, 5),
            Spec("beer_share", "Drinks that are beer", 30, "%", 0, 100, 5),
            Spec("peg_ml", "Peg size", 60, "ml", 30, 90, 30),
        ], _alcohol, ("alcohol", "liquor", "drinks", "whisky", "whiskey", "beer", "wine", "bar", "rum", "vodka", "cocktail")),
        Calculator("food", "Food quantities", [
            GUESTS, Spec("buffer", "Extra for walk-ins", 10, "%", 0, 50),
            Spec("starters_per_guest", "Starter pieces per guest", 6, "", 0, 15),
            Spec("breads_per_guest", "Rotis per guest", 3, "", 0, 8),
        ], _food, ("food", "kg", "biryani", "rice", "roti", "naan", "dessert", "sweets", "starters", "menu quantity")),
        Calculator("seating", "Seating", [
            GUESTS, Spec("seated_share", "Guests seated at once", 70, "%", 10, 100, 5),
            Spec("per_table", "Guests per table", 8, "", 4, 12),
        ], _seating, ("chairs", "tables", "seating", "seats", "sofas")),
        Calculator("parking", "Parking", [
            GUESTS, Spec("by_car_share", "Guests arriving by car", 80, "%", 0, 100, 5),
            Spec("people_per_car", "People per car", 3, "", 1, 6, 0.5),
            Spec("two_wheeler_share", "Guests on two-wheelers", 5, "%", 0, 100, 5),
        ], _parking, ("parking", "park", "cars", "valet")),
        Calculator("generator", "Generator size", [
            GUESTS, Spec("sound_kw", "Sound and DJ", 5, "kW", 0, 50),
            Spec("kitchen_kw", "Kitchen and warmers", 5, "kW", 0, 50),
            Spec("ac_kw", "Air-conditioning or coolers", 0, "kW", 0, 200, 5),
        ], _generator, ("generator", "kva", "power backup", "electricity", "power")),
        Calculator("staff", "Staff", [
            GUESTS, Spec("guests_per_server", "Guests per server", 20, "", 5, 40),
            Spec("drinking_share", "Guests who drink", 60, "%", 0, 100, 5),
        ], _staff, ("waiters", "staff", "servers", "bartenders", "helpers", "bouncers", "security guards")),
        Calculator("gifts", "Return gifts and mithai", [
            GUESTS, Spec("people_per_household", "People per household", 3.5, "", 1, 8, 0.5),
            Spec("spare", "Spare", 5, "%", 0, 30),
            Spec("mithai_kg", "Mithai per box", 0.5, "kg", 0.25, 2, 0.25),
        ], _gifts, ("return gift", "return gifts", "mithai", "sweet boxes", "favours", "favors", "shagun boxes")),
        Calculator("rooms", "Rooms for out-of-town guests", [
            Spec("out_of_town", "Out-of-town guests", 30, "guests", 0, 5000),
            Spec("per_room", "Guests per room", 2.5, "", 1, 4, 0.5),
            Spec("nights", "Nights", 2, "", 1, 7),
            Spec("waves", "Arrival waves", 3, "", 1, 10),
        ], _rooms, ("rooms", "hotel rooms", "accommodation", "stay", "pickups", "pickup", "cabs", "airport")),
    ]
}


def run(calculator_id: str, overrides: dict | None = None) -> tuple[list[AnswerRow], str, list[AnswerAssumption]]:
    calc = CALCULATORS[calculator_id]
    values = {}
    for spec in calc.specs:
        raw = (overrides or {}).get(spec.key, spec.default)
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = spec.default
        values[spec.key] = min(spec.max, max(spec.min, value))
    rows, text = calc.compute(values)
    assumptions = [
        AnswerAssumption(key=s.key, label=s.label, value=values[s.key], unit=s.unit, min=s.min, max=s.max, step=s.step)
        for s in calc.specs
    ]
    return rows, text, assumptions
