import csv
import io

from app.models.schemas import DietaryCounts, GuestSide, GuestTier, Household, InviteMode

CSV_COLUMNS = [
    "name", "salutation", "salutation_hi", "side", "tier", "members", "functions", "invite_mode",
    "veg", "jain", "halal", "non_veg", "non_alcoholic", "vip", "elder", "point_person", "out_of_town", "arrival",
]

TIER_DESCRIPTIONS = {
    GuestTier.T1: "Family deity / temple, grandparents and eldest relatives",
    GuestTier.T2: "Close relatives, elders and VIPs (in-person visit with card and mithai)",
    GuestTier.T3: "Extended family and family friends",
    GuestTier.T4: "Colleagues and distant friends (e-invite)",
}

TEMPLATE_ROWS = [
    ["Kuldevi Mandir", "Shri Kuldevi Mandir", "", "shared", "T1", "1", "", "in_person", "1", "0", "0", "0", "0", "no", "no", "", "no", ""],
    ["Sharma family", "Shri Ramesh Sharma & Family", "श्री रमेश शर्मा एवं परिवार", "bride", "T2", "4", "sangeet;main", "in_person", "3", "1", "0", "0", "2", "yes", "yes", "Anil (bride's uncle)", "yes", "Train, 13 Feb, New Delhi station"],
    ["Office colleagues", "Team at work", "", "groom", "T4", "6", "reception", "digital", "2", "0", "1", "3", "4", "no", "no", "", "no", ""],
]


class GuestCsvError(ValueError):
    pass


def template_csv() -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    writer.writerows(TEMPLATE_ROWS)
    return buffer.getvalue()


def _flag(value: str) -> bool:
    return value.strip().lower() in {"yes", "y", "true", "1"}


def _count(value: str, column: str, line: int) -> int:
    text = value.strip()
    if not text:
        return 0
    if not text.isdigit():
        raise GuestCsvError(f"Row {line}: '{column}' must be a whole number, got {value!r}.")
    return int(text)


def _enum(enum_cls, value: str, column: str, line: int, default):
    text = value.strip().lower()
    if not text:
        return default
    for member in enum_cls:
        if member.value.lower() == text:
            return member
    allowed = ", ".join(m.value for m in enum_cls)
    raise GuestCsvError(f"Row {line}: '{column}' must be one of {allowed}, got {value!r}.")


def parse_guest_csv(text: str) -> list[Household]:
    reader = csv.DictReader(io.StringIO(text.strip()))
    if not reader.fieldnames or "name" not in [f.strip() for f in reader.fieldnames]:
        raise GuestCsvError("The CSV needs a header row with at least a 'name' column. Download the template to start.")
    households = []
    for line, raw in enumerate(reader, start=2):
        row = {(k or "").strip(): (v or "") for k, v in raw.items()}
        name = row.get("name", "").strip()
        if not name:
            continue
        members = _count(row.get("members", ""), "members", line) or 1
        households.append(
            Household(
                id=f"h{len(households) + 1}",
                name=name,
                salutation=row.get("salutation", "").strip() or None,
                salutation_hi=row.get("salutation_hi", "").strip() or None,
                side=_enum(GuestSide, row.get("side", ""), "side", line, GuestSide.HOST),
                tier=_enum(GuestTier, row.get("tier", ""), "tier", line, GuestTier.T3),
                members=members,
                functions=[f.strip() for f in row.get("functions", "").split(";") if f.strip()],
                invite_mode=_enum(InviteMode, row.get("invite_mode", ""), "invite_mode", line, InviteMode.IN_PERSON),
                dietary=DietaryCounts(**{k: _count(row.get(k, ""), k, line) for k in ("veg", "jain", "halal", "non_veg", "non_alcoholic")}),
                vip=_flag(row.get("vip", "")),
                elder=_flag(row.get("elder", "")),
                point_person=row.get("point_person", "").strip() or None,
                out_of_town=_flag(row.get("out_of_town", "")),
                arrival=row.get("arrival", "").strip() or None,
            )
        )
    if not households:
        raise GuestCsvError("No guest rows found.")
    return households


def attendees(households: list[Household], function_id: str) -> int:
    return sum(h.members for h in households if h.invited_to(function_id))


SAMPLE_ROWS = [
    ["Kuldevi Mandir", "Shri Kuldevi Mata Mandir", "श्री कुलदेवी माता मंदिर", "shared", "T1", "1", "", "in_person", "1", "0", "0", "0", "0", "no", "no", "", "no", ""],
    ["Nani ji", "Smt. Kamla Devi", "श्रीमती कमला देवी", "bride", "T1", "2", "", "in_person", "2", "0", "0", "0", "2", "no", "yes", "Anil Sharma", "yes", "Train, 12 Feb, New Delhi station"],
    ["Dada ji", "Shri Ram Prakash Mehta", "श्री राम प्रकाश मेहता", "groom", "T1", "2", "", "in_person", "2", "0", "0", "0", "2", "no", "yes", "Rohit Mehta", "no", ""],
    ["Sharma family", "Shri Ramesh Sharma & Family", "श्री रमेश शर्मा एवं परिवार", "bride", "T2", "4", "", "in_person", "3", "1", "0", "0", "2", "no", "yes", "Anil Sharma", "yes", "Flight, 13 Feb, IGI T3"],
    ["Mehta mama ji", "Shri Suresh Mehta & Family", "श्री सुरेश मेहता एवं परिवार", "groom", "T2", "5", "", "in_person", "3", "0", "0", "2", "1", "no", "no", "", "yes", "Car, 13 Feb"],
    ["Gill family", "S. Harpreet Singh Gill & Family", "स. हरप्रीत सिंह गिल एवं परिवार", "bride", "T2", "4", "", "in_person", "2", "0", "0", "2", "1", "no", "no", "", "yes", "Train, 13 Feb, Old Delhi"],
    ["Jain bua ji", "Smt. Sunita Jain & Family", "श्रीमती सुनीता जैन एवं परिवार", "groom", "T2", "3", "", "in_person", "0", "3", "0", "0", "3", "no", "yes", "Priya Mehta", "no", ""],
    ["Kapoor family", "Shri Vinod Kapoor & Family", "श्री विनोद कपूर एवं परिवार", "bride", "T2", "4", "", "in_person", "2", "0", "0", "2", "0", "no", "no", "", "no", ""],
    ["Area MLA", "Shri Devinder Yadav", "श्री देविंदर यादव", "groom", "T2", "2", "main", "in_person", "2", "0", "0", "0", "2", "yes", "no", "Rohit Mehta", "no", ""],
    ["Chief guest", "Dr. Ayesha Khan & Family", "डॉ. आयशा ख़ान एवं परिवार", "bride", "T2", "3", "main", "in_person", "0", "0", "3", "0", "3", "yes", "no", "Anil Sharma", "no", ""],
    ["Verma neighbours", "Shri Ajay Verma & Family", "श्री अजय वर्मा एवं परिवार", "bride", "T3", "4", "", "in_person", "4", "0", "0", "0", "0", "no", "no", "", "no", ""],
    ["Bansal family", "Shri Pankaj Bansal & Family", "श्री पंकज बंसल एवं परिवार", "groom", "T3", "4", "", "in_person", "4", "0", "0", "0", "1", "no", "no", "", "yes", "Train, 14 Feb, Nizamuddin"],
    ["Arora family", "Shri Manoj Arora & Family", "श्री मनोज अरोड़ा एवं परिवार", "bride", "T3", "3", "", "in_person", "1", "0", "0", "2", "0", "no", "no", "", "no", ""],
    ["Sethi family", "Shri Gurpreet Sethi & Family", "श्री गुरप्रीत सेठी एवं परिवार", "groom", "T3", "5", "", "in_person", "2", "0", "0", "3", "0", "no", "no", "", "yes", "Car, 14 Feb"],
    ["Iyer family", "Shri Venkat Iyer & Family", "श्री वेंकट अय्यर एवं परिवार", "groom", "T3", "3", "", "in_person", "3", "0", "0", "0", "3", "no", "no", "", "yes", "Flight, 13 Feb, IGI T1"],
    ["Malhotra family", "Shri Rajiv Malhotra & Family", "श्री राजीव मल्होत्रा एवं परिवार", "bride", "T3", "4", "", "in_person", "2", "0", "0", "2", "1", "no", "no", "", "no", ""],
    ["School friends (bride)", "Simran's school friends", "", "bride", "T3", "6", "", "digital", "4", "0", "0", "2", "2", "no", "no", "", "no", ""],
    ["College friends (groom)", "Arjun's college friends", "", "groom", "T3", "8", "", "digital", "3", "0", "1", "4", "3", "no", "no", "", "yes", "Various, 13 Feb"],
    ["Office team (bride)", "Team at Studio Kaur", "", "bride", "T4", "10", "main", "digital", "6", "1", "1", "2", "6", "no", "no", "", "no", ""],
    ["Office team (groom)", "Team at Mehta Engineering", "", "groom", "T4", "12", "main", "digital", "6", "0", "2", "4", "5", "no", "no", "", "no", ""],
    ["Gym friends", "Friends from the gym", "", "groom", "T4", "4", "main", "digital", "1", "0", "0", "3", "0", "no", "no", "", "no", ""],
    ["Neighbourhood WhatsApp group", "Our neighbours", "", "bride", "T4", "8", "main", "digital", "8", "0", "0", "0", "4", "no", "no", "", "no", ""],
    ["Distant cousins (Jaipur)", "The Agarwal family, Jaipur", "अग्रवाल परिवार, जयपुर", "groom", "T4", "5", "main", "digital", "5", "0", "0", "0", "5", "no", "no", "", "yes", "Train, 14 Feb, New Delhi station"],
    ["Distant cousins (Ludhiana)", "The Dhillon family, Ludhiana", "ढिल्लों परिवार, लुधियाना", "bride", "T4", "4", "main", "digital", "1", "0", "0", "3", "0", "no", "no", "", "yes", "Car, 14 Feb"],
]


def sample_csv() -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    writer.writerows(SAMPLE_ROWS)
    return buffer.getvalue()
