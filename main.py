"""Generate a PDF report of Wallbox charging sessions, priced at the CREG home charging rate.

Environment variables:
    WALLBOX_USER        Wallbox account email (required)
    WALLBOX_PASSWORD    Wallbox account password (required)
    REPORT_MONTH        (First) month to report on, 1-12 (required)
    REPORT_YEAR         Year of REPORT_MONTH (default: current year)
    REPORT_MONTH_COUNT  Number of consecutive months in one report (default: 1)
    REPORT_REGION       CREG region: Vlaanderen, Brussel or Wallonië (default: Vlaanderen)
"""

import datetime
import os
from dataclasses import dataclass
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

import requests
from fpdf import FPDF, FontFace
from fpdf.enums import TableCellFillMode
from wallbox import Wallbox

TIMEZONE = ZoneInfo("Europe/Brussels")
CREG_URL = "https://www.creg.be/nl/consumenten/prijzen-en-tarieven/tarief-voor-terugbetaling-thuisladen-bedrijfswagens"

# PDF styling
FONT = "Helvetica"
FONT_SIZE = 9  # maximum; shrunk automatically when the table is too wide
HEADER_COLOR = (112, 173, 71)  # green
STRIPE_COLOR = (226, 239, 218)  # light green, every other row
CELL_PADDING = (0.8, 1.5)  # mm, (top/bottom, left/right)

COLUMNS = [
    # (header, alignment)
    ("", "L"),
    ("Organization", "L"),
    ("Charger", "L"),
    ("Session id", "L"),
    ("Start", "L"),
    ("End", "L"),
    ("Charging time (h:m:s)", "R"),
    ("Energy (kWh)", "R"),
    ("Cost per kWh", "R"),
    ("Currency", "L"),
    ("Session cost", "R"),
]


class TableParser(HTMLParser):
    """Collect the text of every <table> on a page as a list of rows of cell strings."""

    def __init__(self):
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.tables[-1].append([])
        elif tag in ("td", "th") and self.tables:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self.tables[-1][-1].append("".join(self._cell).strip())
            self._cell = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def get_creg_rates(region: str) -> dict[str, float]:
    """Return the CREG home charging rates in EUR/kWh for a region, by quarter ("Q4/2026")."""
    response = requests.get(CREG_URL, headers={"User-Agent": "wall-pdf"}, timeout=30)
    response.raise_for_status()

    # The first table has a header row (Kwartaal, Vlaanderen, Brussel, Wallonië),
    # then one row per quarter ("Q4/2026", "32,25", ...) with prices in eurocent/kWh
    parser = TableParser()
    parser.feed(response.text)
    header, *rows = parser.tables[0]
    if region not in header[1:]:
        raise ValueError(f"Unknown region {region!r}, expected one of {header[1:]}")
    column = header.index(region)

    return {row[0]: round(float(row[column].replace(",", ".")) / 100, 4) for row in rows}


def quarter_of(date: datetime.date) -> str:
    """Return the quarter of a date in the CREG notation, e.g. "Q4/2026"."""
    return f"Q{(date.month - 1) // 3 + 1}/{date.year}"


def add_months(date: datetime.datetime, months: int) -> datetime.datetime:
    """Return the first day of the month that is `months` months after `date`."""
    year, month = divmod(date.month - 1 + months, 12)
    return date.replace(year=date.year + year, month=month + 1, day=1)


def get_wallbox_sessions(
    username: str, password: str, start_date: datetime.datetime, end_date: datetime.datetime
) -> list[dict]:
    """Fetch the charging sessions of the first charger on the account between two dates, oldest first."""
    wallbox = Wallbox(username, password)
    wallbox.authenticate()
    charger_id = wallbox.getChargersList()[0]

    response = wallbox.getSessionList(charger_id, start_date, end_date)
    sessions = [{"id": session["id"], **session["attributes"]} for session in response["data"]]

    # The API returns the newest session first
    return list(reversed(sessions))


def format_duration(seconds: int) -> str:
    """Format seconds as h:m:s, allowing more than 24 hours."""
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02}:{minutes:02}:{secs:02}"


def format_timestamp(timestamp: int) -> str:
    """Convert a Unix timestamp to a local date-time string."""
    return datetime.datetime.fromtimestamp(timestamp, TIMEZONE).strftime("%Y-%m-%d %H:%M:%S")


def build_report_rows(sessions: list[dict], rates: dict[str, float]) -> list[list[str]]:
    """Turn raw Wallbox sessions into report rows (matching COLUMNS), with a total row at the bottom.

    Each session is priced at the CREG rate of the quarter in which it started.
    """
    rows = []
    total_cost = 0.0

    for number, session in enumerate(sessions):
        started = datetime.datetime.fromtimestamp(session["start"], TIMEZONE)
        cost_per_kwh = rates[quarter_of(started)]
        energy = round(session["energy"], 2)
        session_cost = round(energy * cost_per_kwh, 2)
        total_cost += session_cost
        rows.append([
            str(number),
            session["group_name"],
            session["charger_name"],
            session["id"],
            format_timestamp(session["start"]),
            format_timestamp(session["end"]),
            format_duration(session["time"]),
            f"{energy:.2f}",
            f"{cost_per_kwh:.4f}",
            session["currency"]["code"],
            f"{session_cost:.2f}",
        ])

    total_row = ["Total"] + [""] * (len(COLUMNS) - 2) + [f"{total_cost:.2f}"]
    rows.append(total_row)
    return rows


def measure_columns(pdf: FPDF, rows: list[list[str]], font_size: float) -> list[float]:
    """Return column widths (mm) that fit every cell, and each header with one word per line."""
    pdf.set_font(FONT, style="B", size=font_size)
    header_widths = [
        max((pdf.get_string_width(word) for word in header.split()), default=0)
        for header, _ in COLUMNS
    ]
    pdf.set_font(FONT, size=font_size)
    cell_widths = [max(pdf.get_string_width(row[i]) for row in rows) for i in range(len(COLUMNS))]
    return [
        max(header, cell) + 2 * CELL_PADDING[1] + 1
        for header, cell in zip(header_widths, cell_widths)
    ]


def generate_pdf(rows: list[list[str]]) -> bytes:
    """Render the report rows as a striped table on A4 portrait pages, and return the PDF."""
    pdf = FPDF(orientation="portrait", format="A4")
    pdf.set_auto_page_break(auto=True, margin=10)
    pdf.set_margins(10, 10)
    pdf.add_page()

    # Use the largest font size (up to FONT_SIZE) at which the table fits the page width
    font_size = FONT_SIZE
    col_widths = measure_columns(pdf, rows, font_size)
    while sum(col_widths) > pdf.epw:
        font_size -= 0.25
        col_widths = measure_columns(pdf, rows, font_size)
    pdf.set_font(FONT, size=font_size)

    with pdf.table(
        width=sum(col_widths),
        col_widths=col_widths,
        text_align=[align for _, align in COLUMNS],
        headings_style=FontFace(emphasis="BOLD", fill_color=HEADER_COLOR),
        cell_fill_color=STRIPE_COLOR,
        cell_fill_mode=TableCellFillMode.ROWS,
        padding=CELL_PADDING,
        line_height=font_size * 0.4,
        align="LEFT",
    ) as table:
        table.row([header for header, _ in COLUMNS])
        for row in rows[:-1]:
            table.row(row)
        table.row(rows[-1], style=FontFace(emphasis="BOLD"))

    return bytes(pdf.output())


@dataclass
class Report:
    filename: str
    pdf: bytes
    session_count: int
    prices: dict[str, float]  # CREG rate in EUR/kWh per quarter used in the report

    def summary(self) -> str:
        prices = ", ".join(f"{quarter} {price}" for quarter, price in self.prices.items())
        return f"{self.session_count} sessions ({prices} EUR/kWh)"


def create_report(
    wallbox_user: str,
    wallbox_password: str,
    year: int,
    month: int,
    month_count: int = 1,
    region: str = "Vlaanderen",
) -> Report:
    """Create the report for `month_count` consecutive months starting at year/month."""
    if not 1 <= month <= 12:
        raise ValueError(f"Month must be between 1 and 12, got {month}")
    if month_count < 1:
        raise ValueError(f"Month count must be at least 1, got {month_count}")

    # The end date is exclusive: midnight at the start of the month after the last report month
    start_date = datetime.datetime(year, month, 1, tzinfo=TIMEZONE)
    end_date = add_months(start_date, month_count)
    last_month = add_months(start_date, month_count - 1)

    # Check that CREG has published a rate for every quarter in the report before fetching sessions
    rates = get_creg_rates(region)
    quarters = list(dict.fromkeys(quarter_of(add_months(start_date, i)) for i in range(month_count)))
    missing = [quarter for quarter in quarters if quarter not in rates]
    if missing:
        raise ValueError(f"No CREG rate published for {missing}, available: {list(rates)}")

    sessions = get_wallbox_sessions(wallbox_user, wallbox_password, start_date, end_date)
    rows = build_report_rows(sessions, rates)

    period = f"{start_date:%Y-%m}"
    if month_count > 1:
        period += f" tot {last_month:%Y-%m}"

    return Report(
        filename=f"Laad rapport {period}.pdf",
        pdf=generate_pdf(rows),
        session_count=len(sessions),
        prices={quarter: rates[quarter] for quarter in quarters},
    )


def main() -> None:
    report = create_report(
        wallbox_user=os.environ["WALLBOX_USER"],
        wallbox_password=os.environ["WALLBOX_PASSWORD"],
        year=int(os.environ.get("REPORT_YEAR") or datetime.date.today().year),
        month=int(os.environ["REPORT_MONTH"]),
        month_count=int(os.environ.get("REPORT_MONTH_COUNT") or 1),
        region=os.environ.get("REPORT_REGION") or "Vlaanderen",
    )

    pdf_path = os.path.join(os.getcwd(), report.filename)
    with open(pdf_path, "wb") as file:
        file.write(report.pdf)
    print(f"Saved {report.summary()} to {pdf_path}")


if __name__ == "__main__":
    main()
