from decimal import Decimal as D

from tests.conftest import dong


async def du_lieu_mau(an):
    """Dữ liệu cố định quanh tháng 8/2026 (giờ VN), gồm các ca ranh giới tháng và khác tiền tệ."""
    vnd, usd = await an.tao_vi("VND", "5000000"), await an.tao_vi("USD", "100", tien_te="USD")
    dm = {t: await an.danh_muc(t) for t in ("Ăn uống", "Di chuyển", "Mua sắm", "Giải trí", "Lương")}
    v = vnd["ma_vi"]
    await an.tao_gd(v, [dong(dm["Ăn uống"], don_gia="100000")], "2026-07-20T12:00:00+07:00")            # tháng trước
    await an.tao_gd(v, [dong(dm["Lương"], don_gia="10000000")], "2026-07-25T12:00:00+07:00")            # tháng trước
    await an.tao_gd(v, [dong(dm["Lương"], don_gia="20000000")], "2026-08-01T08:00:00+07:00")
    await an.tao_gd(v, [dong(dm["Ăn uống"], don_gia="200000"), dong(dm["Ăn uống"], don_gia="100000")], "2026-08-05T12:00:00+07:00")
    await an.tao_gd(v, [dong(dm["Di chuyển"], don_gia="100000")], "2026-08-05T18:00:00+07:00")
    await an.tao_gd(v, [dong(dm["Ăn uống"], don_gia="100000")], "2026-08-10T12:00:00+07:00")
    await an.tao_gd(v, [dong(dm["Mua sắm"], don_gia="500000")], "2026-08-31T23:30:00+07:00")            # cuối tháng
    await an.tao_gd(v, [dong(dm["Giải trí"], don_gia="999000")], "2026-09-01T00:30:00+07:00")           # 17:30 UTC ngày 31/8 nhưng là THÁNG 9
    await an.tao_gd(usd["ma_vi"], [dong(dm["Ăn uống"], don_gia="20")], "2026-08-06T12:00:00+07:00")      # ví USD
    await an.post("/ngan-sach", {"ma_danh_muc": dm["Ăn uống"], "gioi_han_ngan_sach": "500000",
                                  "ngay_bat_dau": "2026-08-01", "ngay_ket_thuc": "2026-08-31"})
    await an.post("/ngan-sach", {"ma_danh_muc": dm["Ăn uống"], "gioi_han_ngan_sach": "999",
                                  "ngay_bat_dau": "2026-06-01", "ngay_ket_thuc": "2026-06-30"})          # ngoài kỳ -> không hiện
    return vnd, usd


async def test_tong_quan_thang_8(an):
    await du_lieu_mau(an)
    r = await an.get("/dashboard/tong-quan", params={"thang": "2026-08"})
    assert r.status_code == 200, r.text
    d = r.json()

    assert d["ky"] == {"tu_ngay": "2026-08-01", "den_ngay": "2026-08-31"} and d["tien_te"] == "VND"
    assert D(d["tong_thu"]) == D("20000000") and D(d["tong_chi"]) == D("1000000")      # 1/9 00:30 KHÔNG nằm trong tháng 8
    assert D(d["chenh_lech"]) == D("19000000") and d["ti_le_tiet_kiem"] == 95.0
    assert d["so_giao_dich"] == 5
    assert D(d["tong_so_du"]) == D("32901000")                                          # số dư hiện tại, không theo kỳ, chỉ ví VND

    chi = {c["ten"]: c for c in d["chi_theo_danh_muc"]}
    assert [c["ten"] for c in d["chi_theo_danh_muc"]] == ["Mua sắm", "Ăn uống", "Di chuyển"]   # giảm dần
    assert D(chi["Ăn uống"]["tong"]) == D("400000") and chi["Ăn uống"]["ti_le"] == 40.0
    assert chi["Mua sắm"]["ti_le"] == 50.0 and chi["Di chuyển"]["ti_le"] == 10.0
    assert chi["Ăn uống"]["bieu_tuong"] == "🍜"
    assert [(c["ten"], D(c["tong"])) for c in d["thu_theo_danh_muc"]] == [("Lương", D("20000000"))]

    ss = d["so_voi_ky_truoc"]
    assert ss["ky"] == {"tu_ngay": "2026-07-01", "den_ngay": "2026-07-31"}               # nguyên tháng -> tháng trước
    assert D(ss["tong_thu"]) == D("10000000") and D(ss["tong_chi"]) == D("100000")
    assert ss["thay_doi_thu_phan_tram"] == 100.0 and ss["thay_doi_chi_phan_tram"] == 900.0

    xh = {x["ngay"]: x for x in d["xu_huong_theo_ngay"]}
    assert len(d["xu_huong_theo_ngay"]) == 31 and "2026-09-01" not in xh                 # đủ 31 ngày, kể cả ngày không giao dịch
    assert D(xh["2026-08-01"]["thu"]) == D("20000000") and D(xh["2026-08-05"]["chi"]) == D("400000")
    assert D(xh["2026-08-31"]["chi"]) == D("500000") and D(xh["2026-08-02"]["chi"]) == 0
    assert D(sum(D(x["chi"]) for x in xh.values())) == D(d["tong_chi"])                  # xu hướng khớp tổng

    assert len(d["ngan_sach"]) == 1                                                      # chỉ ngân sách giao với kỳ
    ns = d["ngan_sach"][0]
    assert ns["ten_danh_muc"] == "Ăn uống" and D(ns["da_chi"]) == D("400000") and ns["ti_le_su_dung"] == 80.0
    assert {v["ten"] for v in d["tai_khoan"]} == {"VND", "USD"}


async def test_tong_quan_theo_tien_te_usd(an):
    await du_lieu_mau(an)
    d = (await an.get("/dashboard/tong-quan", params={"thang": "2026-08", "tien_te": "USD"})).json()
    assert D(d["tong_chi"]) == D("20") and D(d["tong_thu"]) == 0 and d["ti_le_tiet_kiem"] is None
    assert D(d["tong_so_du"]) == D("80") and d["so_giao_dich"] == 1
    assert d["so_voi_ky_truoc"]["thay_doi_chi_phan_tram"] is None                         # kỳ trước = 0 -> không chia cho 0


async def test_tong_quan_khoang_tuy_chon_va_ky_truoc_cung_do_dai(an):
    await du_lieu_mau(an)
    d = (await an.get("/dashboard/tong-quan", params={"tu_ngay": "2026-08-05", "den_ngay": "2026-08-10"})).json()
    assert D(d["tong_chi"]) == D("500000") and len(d["xu_huong_theo_ngay"]) == 6
    assert d["so_voi_ky_truoc"]["ky"] == {"tu_ngay": "2026-07-30", "den_ngay": "2026-08-04"}
    assert D(d["so_voi_ky_truoc"]["tong_thu"]) == D("20000000")                           # lương 1/8 rơi vào kỳ trước


async def test_tong_quan_mac_dinh_la_thang_hien_tai_va_user_moi_rong(an, binh):
    await du_lieu_mau(an)
    d = (await binh.get("/dashboard/tong-quan")).json()
    assert d["ky"]["tu_ngay"].endswith("-01")
    assert D(d["tong_thu"]) == D(d["tong_chi"]) == D(d["tong_so_du"]) == 0
    assert d["chi_theo_danh_muc"] == [] and d["ngan_sach"] == [] and d["tai_khoan"] == []
    assert len(d["xu_huong_theo_ngay"]) >= 28
    # dữ liệu của an không rò sang binh dù cùng kỳ
    d2 = (await binh.get("/dashboard/tong-quan", params={"thang": "2026-08"})).json()
    assert D(d2["tong_thu"]) == 0 and d2["so_giao_dich"] == 0


async def test_tong_quan_validation(an):
    bad = [
        {"thang": "2026-13"}, {"thang": "abc"},
        {"thang": "2026-08", "tu_ngay": "2026-08-01", "den_ngay": "2026-08-02"},    # không dùng cả hai
        {"tu_ngay": "2026-08-01"},                                                      # thiếu đầu kia
        {"tu_ngay": "2026-08-10", "den_ngay": "2026-08-01"},
        {"tu_ngay": "2024-01-01", "den_ngay": "2026-01-01"},                            # > 366 ngày
        {"tien_te": "vnd"},
    ]
    for p in bad:
        assert (await an.get("/dashboard/tong-quan", params=p)).status_code == 422, p
    assert (await an.get("/dashboard/tong-quan", params={"thang": "2026-08"})).status_code == 200


async def test_tong_quan_can_dang_nhap(client):
    assert (await client.get("/api/v1/dashboard/tong-quan")).status_code == 401
