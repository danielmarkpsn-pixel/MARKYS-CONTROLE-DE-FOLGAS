import pytest
from backend.main import parse_import_schedule

@pytest.mark.parametrize("text,hours,shift", [
    ("INTEGRAL 40H (08:00:00H A 12:00:00H - 13:00:00H A 17:00:00H)",40,"INTEGRAL"),
    ("MATUTINO  20H (8:00H - 12:00H)",20,"MANHÃ"),
    ("INTEGRAL 40H (07:00:00H A 11:00:00H - 12:00:00H A 16:00:00H)",40,"INTEGRAL"),
    ("INTEGRAL 40H (07:30H A 11:30H - 12:30H A 16:30H)",40,"INTEGRAL"),
    ("MATUTINO  30H (7:00H - 13:00H)",30,"MANHÃ"),
    ("MATUTINO  20H (7:00H - 11:00H)",20,"MANHÃ"),
    ("MATUTINO  30H (6:00H - 12:00H)",30,"MANHÃ"),
    ("VESPERTINO 30H (13:00H - 19:00H)",30,"TARDE"),
])
def test_schedule(text,hours,shift):
    assert parse_import_schedule(text,"") == (hours,shift)
    assert parse_import_schedule(None,text) == (hours,shift)

@pytest.mark.parametrize("text,hours", [
    ("44H SEG-SEX (36H 8-12/13-17 E 8-12)+4H AT.EDUC.+4H AT.AUTODIRIGIDA", 44),
    ("HORA DE TRABALHO (08:00-12:00 E 13:00-17:00)", 40),
])
def test_administrative_schedule(text,hours):
    assert parse_import_schedule(text, "") == (hours, "INTEGRAL")
    assert parse_import_schedule(None, text) == (hours, "INTEGRAL")

@pytest.mark.parametrize("text,hours", [
    ("INTEGRAL   45H (07:00H A 12:00H - 13:00H A 17:00H)",45),
    ("(08:00:00H A 12:00:00H -   14:00:00H A 18:00H)",40),
    ("45H (07:00H A 12:00H - 13:00H A 17:00H)",45),
])
def test_split_schedule(text,hours):
    assert parse_import_schedule(text,"") == (hours,"INTEGRAL")
    assert parse_import_schedule(None,text) == (hours,"INTEGRAL")
