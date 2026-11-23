from decimal import Decimal as D

import pytest

from app.ai.vn_amount import phan_tich_so_tien as p


@pytest.mark.parametrize("text,ket_qua", [
    ("50k", 50_000), ("50K", 50_000), ("50 k", 50_000), ("2k5", 2_500), ("0,5k", 500),
    ("50.000", 50_000), ("50,000", 50_000), ("1.500.000", 1_500_000), ("50000", 50_000), ("50.000đ", 50_000),
    ("50.000 đ", 50_000), ("50.000₫", 50_000), ("50k đ", 50_000), ("50kvnd", 50_000), ("50.000 VND", 50_000),
    ("1tr", 1_000_000), ("1tr2", 1_200_000), ("1tr250", 1_250_000), ("1,5tr", 1_500_000), ("1.5 triệu", 1_500_000),
    ("15 triệu", 15_000_000), ("15TR", 15_000_000), ("2 củ", 2_000_000), ("2 cu", 2_000_000), ("3 lít", 300_000),
    ("500 nghìn", 500_000), ("500 ngàn", 500_000), ("20 ngàn", 20_000), ("nửa triệu", 500_000), ("nửa tỷ", 500_000_000),
    ("2 triệu rưỡi", 2_500_000), ("1 tỷ", 1_000_000_000), ("1tỷ2", 1_200_000_000), ("1 tỉ rưỡi", 1_500_000_000),
    ("  35k  ", 35_000),
])
def test_doc_dung(text, ket_qua):
    assert p(text) == D(ket_qua)


@pytest.mark.parametrize("text", [
    "", "abc", "ăn trưa", "k", "50x", "1,5tr2", "hai trăm rưỡi", "5m", "50.00", "1..000", "12/3",
])
def test_khong_chac_thi_tra_none_khong_doan(text):
    assert p(text) is None


def test_phat_hien_sai_bac_do_lon():
    """Đây là mục đích chính: LLM nói 50 triệu nhưng văn bản gốc là '50k'."""
    assert p("50k") != D(50_000_000) and p("1tr2") != D(120_000)
