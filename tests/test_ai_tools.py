import json
from decimal import Decimal as D

import pytest

from app.ai import tools
from app.ai.tools import ToolContext, dinh_nghia_cong_cu, thuc_thi
from tests.conftest import LA_POSTGRES
from tests.test_api_dashboard import du_lieu_mau


def moi_khoa(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from moi_khoa(v)
    elif isinstance(o, list):
        for v in o:
            yield from moi_khoa(v)


async def chay(nguoi, session_factory, ten, args=None, raw=None):
    ctx = ToolContext(session_factory, nguoi.user["ma_nguoi_dung"])
    return json.loads(await thuc_thi(ten, raw if raw is not None else json.dumps(args or {}), ctx))


def test_dinh_nghia_hop_le_va_khong_co_tham_so_dinh_danh_nguoi_dung():
    ds = dinh_nghia_cong_cu()
    assert {d["function"]["name"] for d in ds} == set(tools.TOOLS)
    for d in ds:
        sch = d["function"]["parameters"]
        assert d["type"] == "function" and sch["type"] == "object" and "$ref" not in json.dumps(sch) and "$defs" not in sch
        assert not any(k.startswith("ma_") or "nguoi_dung" in k for k in sch["properties"])   # LLM không có cách truyền ID người dùng
        assert d["function"]["description"]


async def test_lay_tong_quan_gon_va_khong_lo_id(an, session_factory):
    await du_lieu_mau(an)
    kq = await chay(an, session_factory, "lay_tong_quan", {"thang": "2026-08"})
    assert kq["tong_thu"] == 20_000_000 and kq["tong_chi"] == 1_000_000 and kq["ti_le_tiet_kiem"] == 95.0
    assert kq["chi_theo_danh_muc"][0] == {"ten": "Mua sắm", "bieu_tuong": "🛍️", "tong": 500000, "ti_le": 50.0}
    assert kq["so_voi_ky_truoc"]["thay_doi_chi_phan_tram"] == 900.0
    assert "xu_huong_theo_ngay" not in kq                                              # mặc định bỏ để tiết kiệm token
    assert not [k for k in moi_khoa(kq) if k.startswith("ma_") or k == "ngay_tao"]     # không lộ UUID/cột kỹ thuật
    assert kq["ngan_sach"][0]["ten_danh_muc"] == "Ăn uống" and kq["ngan_sach"][0]["con_lai"] == 100000
    kq2 = await chay(an, session_factory, "lay_tong_quan", {"thang": "2026-08", "bao_gom_xu_huong": True})
    assert len(kq2["xu_huong_theo_ngay"]) == 31


async def test_cong_cu_chi_thay_du_lieu_cua_chinh_nguoi_dung(an, binh, session_factory):
    """an có dữ liệu; binh chạy CÙNG tham số phải thấy hoàn toàn trống (không có dòng nào của an)."""
    await du_lieu_mau(an)
    ky = {"tu_ngay": "2026-07-01", "den_ngay": "2026-09-30"}
    tq = await chay(binh, session_factory, "lay_tong_quan", {"thang": "2026-08"})
    assert (tq["tong_thu"], tq["tong_chi"], tq["tong_so_du"], tq["so_giao_dich"]) == (0, 0, 0, 0)
    assert tq["chi_theo_danh_muc"] == [] and tq["ngan_sach"] == [] and tq["tai_khoan"] == []
    assert (await chay(binh, session_factory, "lay_tai_khoan"))["tai_khoans"] == []
    assert (await chay(binh, session_factory, "lay_ngan_sach"))["so_ngan_sach"] == 0
    gd = await chay(binh, session_factory, "tim_giao_dich", ky)
    assert gd["tong_so_khop"] == 0 and gd["giao_dichs"] == [] and gd["tong_tien_cac_giao_dich_khop"] == []
    xh = await chay(binh, session_factory, "xu_huong_thu_chi", ky)
    assert xh["tong_thu"] == 0 and xh["tong_chi"] == 0
    # và dữ liệu của an vẫn đúng (đối chứng: dữ liệu có thật, tool không trống vì lỗi)
    assert (await chay(an, session_factory, "tim_giao_dich", ky))["tong_so_khop"] > 0


async def test_tim_giao_dich(an, session_factory):
    await du_lieu_mau(an)
    t = lambda **a: chay(an, session_factory, "tim_giao_dich", {"tu_ngay": "2026-08-01", "den_ngay": "2026-08-31", **a})  # noqa: E731
    r = await t(sap_xep="so_tien_giam_dan", loai="CHI")
    assert r["tong_so_khop"] == 5 + 0 or r["tong_so_khop"] >= 4
    assert [g["tong_tien"] for g in r["giao_dichs"]][:2] == [500000, 300000]                  # lớn nhất trước
    assert r["giao_dichs"][0]["chi_tiets"][0]["danh_muc"] == "Mua sắm" and r["giao_dichs"][0]["ngay"] == "2026-08-31 23:30"
    assert not [k for k in moi_khoa(r) if k.startswith("ma_")]

    r = await t(loai="CHI", gioi_han=2, sap_xep="so_tien_tang_dan")
    assert r["dang_hien_thi"] == 2 and r["da_cat_bot"] is True and r["tong_so_khop"] > 2
    chi_vnd = next(x for x in r["tong_tien_cac_giao_dich_khop"] if x["tien_te"] == "VND" and x["loai"] == "CHI")
    assert chi_vnd["tong"] == 1_000_000                                                       # tổng của TOÀN BỘ giao dịch khớp, không chỉ 2 dòng
    assert any(x["tien_te"] == "USD" and x["tong"] == 20 for x in r["tong_tien_cac_giao_dich_khop"])

    r = await t(ten_danh_muc="an uong")                                                       # tên không dấu vẫn khớp
    assert {c["danh_muc"] for g in r["giao_dichs"] for c in g["chi_tiets"]} == {"Ăn uống"}
    assert next(x for x in r["tong_tien_cac_giao_dich_khop"] if x["tien_te"] == "VND")["tong"] == 400_000
    assert (await t(tu_khoa="Cơm"))["tong_so_khop"] == 0                                      # dữ liệu mẫu không có "Cơm"
    r = await t(ten_vi="USD")
    assert r["tong_so_khop"] == 1 and r["giao_dichs"][0]["tien_te"] == "USD"

    r = await t(ten_danh_muc="Không có thật")                                                 # lỗi hướng dẫn để model tự sửa
    assert "loi" in r and "Ăn uống" in r["danh_muc_hop_le"]
    assert "loi" in await t(ten_vi="ví ma")


async def test_xu_huong_thu_chi(an, session_factory):
    await du_lieu_mau(an)
    r = await chay(an, session_factory, "xu_huong_thu_chi", {"tu_ngay": "2026-07-01", "den_ngay": "2026-09-30", "nhom": "thang"})
    assert [(k["ky"], k["thu"], k["chi"]) for k in r["cac_ky"]] == [
        ("2026-07", 10_000_000, 100_000), ("2026-08", 20_000_000, 1_000_000), ("2026-09", 0, 999_000)]
    assert r["tong_chi"] == 2_099_000 and r["tien_te"] == "VND"                               # 00:30 ngày 1/9 giờ VN thuộc THÁNG 9
    r = await chay(an, session_factory, "xu_huong_thu_chi", {"tu_ngay": "2026-08-03", "den_ngay": "2026-08-16", "nhom": "tuan"})
    assert [k["ky"] for k in r["cac_ky"]] == ["tuần bắt đầu 2026-08-03", "tuần bắt đầu 2026-08-10"]
    assert r["cac_ky"][0]["chi"] == 400_000 and r["cac_ky"][1]["chi"] == 100_000   # 5/8: 300k + 100k; 10/8: 100k
    r = await chay(an, session_factory, "xu_huong_thu_chi", {"tu_ngay": "2026-08-01", "den_ngay": "2026-08-10", "nhom": "ngay"})
    assert len(r["cac_ky"]) == 10 and r["luu_y"] is None


async def test_ngan_sach_tai_khoan_danh_muc(an, session_factory):
    await du_lieu_mau(an)
    ns = await chay(an, session_factory, "lay_ngan_sach", {"hieu_luc_tai": "2026-08-15"})
    assert ns["so_ngan_sach"] == 1 and ns["ngan_sachs"][0]["da_chi"] == 400_000 and ns["ngan_sachs"][0]["ti_le_su_dung"] == 80.0
    assert (await chay(an, session_factory, "lay_ngan_sach"))["so_ngan_sach"] == 2
    tk = (await chay(an, session_factory, "lay_tai_khoan"))["tai_khoans"]
    assert {(x["ten"], x["so_du"], x["tien_te"]) for x in tk} == {("VND", 32_901_000, "VND"), ("USD", 80, "USD")}
    dm = (await chay(an, session_factory, "lay_danh_muc", {"loai": "THU"}))["danh_mucs"]
    assert {d["ten"] for d in dm} == {"Lương", "Thưởng", "Đầu tư", "Thu nhập khác"} and all(d["loai"] == "THU" for d in dm)


@pytest.mark.parametrize("ten,raw,fragment", [
    ("khong_ton_tai", "{}", "không tồn tại"),
    ("lay_tong_quan", "{khong phai json", "JSON"),
    ("lay_tong_quan", '{"thang": "2026-13"}', "không hợp lệ"),
    ("lay_tong_quan", '{"thang": "2026-08", "tu_ngay": "2026-08-01", "den_ngay": "2026-08-02"}', "không hợp lệ"),
    ("tim_giao_dich", '{"tu_ngay": "2026-08-10", "den_ngay": "2026-08-01"}', "không hợp lệ"),
    ("tim_giao_dich", '{"tu_ngay": "2026-08-01"}', "không hợp lệ"),                           # thiếu tham số bắt buộc
    ("tim_giao_dich", '{"tu_ngay": "2026-08-01", "den_ngay": "2026-08-02", "gioi_han": 5000}', "không hợp lệ"),
    ("xu_huong_thu_chi", '{"tu_ngay": "2020-01-01", "den_ngay": "2026-01-01"}', "không hợp lệ"),
    ("lay_tai_khoan", '{"ma_nguoi_dung": "id-nguoi-khac"}', "không hợp lệ"),                  # LLM cố truyền ID người dùng
    ("lay_tong_quan", '{"ma_nguoi_dung": "id-nguoi-khac", "thang": "2026-08"}', "không hợp lệ"),
])
async def test_tham_so_sai_tra_loi_nhu_ket_qua_khong_nem_ngoai_le(an, session_factory, ten, raw, fragment):
    kq = await chay(an, session_factory, ten, raw=raw)
    assert fragment in kq["loi"]


async def test_chuoi_rong_la_tham_so_rong(an, session_factory):
    assert "tai_khoans" in await chay(an, session_factory, "lay_tai_khoan", raw="")


async def test_loi_noi_bo_khong_ro_ri_chi_tiet(an, session_factory, monkeypatch):
    async def hong(*a, **k):
        raise RuntimeError("mật khẩu DB: hunter2 @ 10.0.0.5")

    monkeypatch.setitem(tools.TOOLS, "lay_tai_khoan", tools.Tool("lay_tai_khoan", "x", tools.KhongThamSo, hong, "x"))
    kq = await chay(an, session_factory, "lay_tai_khoan")
    assert "hunter2" not in json.dumps(kq) and "loi" in kq


async def test_ket_qua_qua_lon_bi_chan(an, session_factory, monkeypatch):
    await du_lieu_mau(an)
    monkeypatch.setattr(tools, "MAX_KET_QUA_KY_TU", 200)
    assert "quá lớn" in (await chay(an, session_factory, "lay_tong_quan", {"thang": "2026-08"}))["loi"]


@pytest.mark.skipif(not LA_POSTGRES, reason="READ ONLY transaction chỉ có trên PostgreSQL")
async def test_cong_cu_khong_ghi_duoc_du_co_loi_logic(an, session_factory, monkeypatch):
    from sqlalchemy import text

    async def xoa_het(s, ctx, a):
        await s.execute(text("DELETE FROM tai_khoan_ngan_hang"))   # giả lập một lỗi logic nguy hiểm trong công cụ

    vi = await an.tao_vi("Không được xoá", "1")
    monkeypatch.setitem(tools.TOOLS, "lay_tai_khoan", tools.Tool("lay_tai_khoan", "x", tools.KhongThamSo, xoa_het, "x"))
    assert "loi" in await chay(an, session_factory, "lay_tai_khoan")
    monkeypatch.undo()
    assert len((await an.get("/tai-khoan")).json()) == 1 and D(await an.so_du(vi["ma_vi"])) == D("1")
