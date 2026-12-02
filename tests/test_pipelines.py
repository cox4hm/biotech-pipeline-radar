"""Naming the medicine a trial is about, for the company pipeline chart."""
from app.web import program_name


def test_program_name_skips_placebo_and_comparisons():
    assert program_name(["Placebo", "Tirzepatide"]) == "Tirzepatide"
    assert program_name(["Standard of care", "Sham procedure", "XB-12"]) == "XB-12"
    assert program_name(["Saline", "Placebo"]) is None
    assert program_name([]) is None
    assert program_name(None) is None


def test_program_name_drops_doses_and_codes():
    assert program_name(["Pembrolizumab (MK-3475) 200 mg"]) == "Pembrolizumab"
    assert program_name(["Tirzepatide 5 mg SC weekly"]) == "Tirzepatide"
    assert program_name(["mRNA-1283 [booster]"]) == "mRNA-1283"
