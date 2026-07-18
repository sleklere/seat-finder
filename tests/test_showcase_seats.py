from pathlib import Path

from app.providers.showcase_seats import (
    _row_to_int,
    is_logged_in,
    middle_rows,
    parse_hidden_fields,
    parse_seat_page,
    render_seat_map_svg,
    seat_summary,
)

FIXTURES = Path(__file__).parent / "fixtures"
BUTACAS = (FIXTURES / "showcase_butacas.html").read_text()
BUTACAS_ALPHA = (FIXTURES / "showcase_butacas_alpha.html").read_text()
BUTACAS_NUMROWS = (FIXTURES / "showcase_butacas_numrows.html").read_text()
LOGIN = (FIXTURES / "showcase_login.html").read_text()


def test_parse_seat_page():
    seats = parse_seat_page(BUTACAS)
    assert len(seats) == 36  # legend <img> tags are not counted
    assert seats[0] == (1, 1, "AvSeat")
    assert (1, 3, "SoldSeat") in seats
    assert (2, 2, "NotAvSeat") in seats
    assert (5, 2, "SelSeat") in seats
    assert (4, 4, "HandSeat") in seats


def test_parse_seat_page_lettered_variant():
    # Some rooms (e.g. La Odisea, cinema 18) use title="<row letter>-<seat>"
    # instead of "F<row>-A<seat>". Rows map A→1, B→2, ...; legend <img> ignored.
    seats = parse_seat_page(BUTACAS_ALPHA)
    assert len(seats) == 9
    assert (1, 1, "AvSeat") in seats  # A-1
    assert (1, 3, "NotAvSeat") in seats  # A-3
    assert (3, 2, "SelSeat") in seats  # C-2
    assert (4, 1, "HandSeat") in seats  # D-1
    assert (4, 2, "AvSeat") in seats  # D-2 → row letter D = 4


def test_seat_summary_lettered_variant():
    summary = seat_summary(parse_seat_page(BUTACAS_ALPHA))
    # 9 seats - 1 HandSeat = 8 regular; free (AvSeat) = A-1,B-1,B-2,C-1,D-2 = 5
    assert summary == {"free": 5, "total": 8, "mid_free": 4, "mid_total": 5}


def test_parse_seat_page_numeric_rows_variant():
    # Some rooms (e.g. La Odisea, cinema 12) use title="<row>-<seat>", both numeric.
    seats = parse_seat_page(BUTACAS_NUMROWS)
    assert len(seats) == 8
    assert (1, 1, "AvSeat") in seats
    assert (2, 101, "AvSeat") in seats  # right block across an aisle
    assert (3, 2, "SelSeat") in seats
    assert (4, 1, "HandSeat") in seats
    summary = seat_summary(seats)
    # 8 - 1 HandSeat = 7 regular; free = 1-1,2-1,2-101,3-1,4-2 = 5
    assert summary == {"free": 5, "total": 7, "mid_free": 4, "mid_total": 5}


def test_render_seat_map_svg():
    seats = parse_seat_page(BUTACAS_ALPHA)
    svg = render_seat_map_svg(seats)
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    # one <rect class="seat ..."> per parsed seat, colored by state class
    assert svg.count('class="seat ') == len(seats)
    assert 'seat-av' in svg and 'seat-sold' in svg and 'seat-hand' in svg
    assert 'class="mid-band"' in svg  # middle-rows highlight band present
    assert render_seat_map_svg([]) == ""


def test_row_to_int():
    assert _row_to_int("A") == 1
    assert _row_to_int("Z") == 26
    assert _row_to_int("AA") == 27
    assert _row_to_int("7") == 7  # numeric passthrough (F<row>-A<seat> scheme)


def test_seat_summary_excludes_handseat_and_counts_middle_rows():
    summary = seat_summary(parse_seat_page(BUTACAS))
    # 36 seats - 2 HandSeat = 34; free = AvSeat only (Sold/NotAv/Sel taken)
    assert summary == {"free": 29, "total": 34, "mid_free": 8, "mid_total": 11}


def test_seat_summary_empty():
    assert seat_summary([]) is None
    assert seat_summary([(1, 1, "HandSeat")]) is None


def test_middle_rows():
    assert middle_rows(list(range(1, 17))) == {6, 7, 8, 9, 10, 11}  # 16 rows → F6-F11
    assert middle_rows(list(range(1, 10))) == {4, 5, 6}  # 9 rows → middle third
    assert middle_rows([1, 2, 3]) == {1, 2, 3}  # few rows: all
    assert len(middle_rows(list(range(1, 6)))) == 3  # minimum 3


def test_session_detection():
    # 'cerrar.aspx' appears in a JS snippet on BOTH pages; the real signal is
    # the account label linking to resumen.aspx (logged in) vs ingresar.aspx.
    assert "cerrar.aspx" in LOGIN and "cerrar.aspx" in BUTACAS
    assert not is_logged_in(LOGIN)
    assert is_logged_in(BUTACAS)


def test_parse_hidden_fields():
    fields = parse_hidden_fields(LOGIN)
    assert fields["__VIEWSTATEGENERATOR"] == "D2114CCF"
    assert "__VIEWSTATE" in fields and "__EVENTVALIDATION" in fields
    assert fields["__EVENTTARGET"] == ""
