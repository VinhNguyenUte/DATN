from decimal import Decimal as D

from tests.conftest import dong

THANG8 = {"ngay_bat_dau": "2026-08-01", "ngay_ket_thuc": "2026-08-31"}


async def tao_ns(nguoi, ma_danh_muc, gioi_han, **kw):
    return await nguoi.post("/ngan-sach", {"ma_danh_muc": ma_danh_muc, "gioi_han_ngan_sach": gioi_han, **{**THANG8, **kw}})


async def test_tien_do_ngan_sach_theo_giao_dich(an):
    vi = await an.tao_vi(so_du="10000000")
    an_uong, di_chuyen = await an.danh_muc("Ăn uống"), await an.danh_muc("Di chuyển")
    r = await tao_ns(an, an_uong, "1000000")
    assert r.status_code == 201
    ns = r.json()
    assert ns["ten_danh_muc"] == "Ăn uống" and D(ns["da_chi"]) == 0 and ns["vuot_han_muc"] is False

    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="300000"), dong(an_uong, don_gia="200000")], "2026-08-10T12:00:00+07:00")
    await an.tao_gd(vi["ma_vi"], [dong(di_chuyen, don_gia="999999")], "2026-08-11T12:00:00+07:00")     # khác danh mục
    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="777777")], "2026-09-01T00:00:00+07:00")       # ngoài kỳ (đúng ranh giới)
    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="100000")], "2026-08-31T23:59:00+07:00")       # trong kỳ (ngày cuối)

    ns = (await an.get(f"/ngan-sach/{ns['ma_ngan_sach']}")).json()
    assert D(ns["da_chi"]) == D("600000") and D(ns["con_lai"]) == D("400000")
    assert ns["ti_le_su_dung"] == 60.0 and ns["vuot_han_muc"] is False

    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="500000")], "2026-08-20T12:00:00+07:00")
    ns = (await an.get(f"/ngan-sach/{ns['ma_ngan_sach']}")).json()
    assert D(ns["con_lai"]) == D("-100000") and ns["vuot_han_muc"] is True and ns["ti_le_su_dung"] == 110.0


async def test_ngan_sach_tong_va_chi_tinh_vi_vnd(an):
    vnd, usd = await an.tao_vi("VND", "10000000"), await an.tao_vi("USD", "1000", tien_te="USD")
    an_uong, di_chuyen = await an.danh_muc("Ăn uống"), await an.danh_muc("Di chuyển")
    tong = (await tao_ns(an, None, "5000000")).json()
    assert tong["ma_danh_muc"] is None and tong["ten_danh_muc"] is None
    await an.tao_gd(vnd["ma_vi"], [dong(an_uong, don_gia="100000")], "2026-08-05T12:00:00+07:00")
    await an.tao_gd(vnd["ma_vi"], [dong(di_chuyen, don_gia="200000")], "2026-08-06T12:00:00+07:00")
    await an.tao_gd(usd["ma_vi"], [dong(an_uong, don_gia="50")], "2026-08-07T12:00:00+07:00")       # ví USD không tính vào ngân sách VND
    assert D((await an.get(f"/ngan-sach/{tong['ma_ngan_sach']}")).json()["da_chi"]) == D("300000")


async def test_ngan_sach_quy_tac_nghiep_vu(an, binh):
    an_uong, luong = await an.danh_muc("Ăn uống"), await an.danh_muc("Lương")
    r = await tao_ns(an, luong, "1000")
    assert r.status_code == 400 and r.json()["code"] == "NGAN_SACH_SAI_LOAI"                 # chỉ CHI
    assert (await tao_ns(an, await binh.danh_muc("Ăn uống"), "1000")).status_code == 404        # danh mục người khác
    assert (await tao_ns(an, an_uong, "0")).status_code == 422
    assert (await tao_ns(an, an_uong, "100", ngay_bat_dau="2026-09-01", ngay_ket_thuc="2026-08-01")).status_code == 422

    ns = (await tao_ns(an, an_uong, "1000000")).json()
    r = await tao_ns(an, an_uong, "5", ngay_bat_dau="2026-08-31", ngay_ket_thuc="2026-09-30")    # chồng 1 ngày
    assert r.status_code == 409 and r.json()["code"] == "NGAN_SACH_CHONG_LAN"
    assert (await tao_ns(an, an_uong, "5", ngay_bat_dau="2026-09-01", ngay_ket_thuc="2026-09-30")).status_code == 201  # liền kề thì được
    assert (await tao_ns(an, None, "5")).status_code == 201                                       # ngân sách tổng không xung đột với theo danh mục

    # sửa
    r = await an.patch(f"/ngan-sach/{ns['ma_ngan_sach']}", {"gioi_han_ngan_sach": "2000000"})
    assert D(r.json()["gioi_han_ngan_sach"]) == D("2000000")
    r = await an.patch(f"/ngan-sach/{ns['ma_ngan_sach']}", {"ngay_ket_thuc": "2026-07-01"})     # < ngày bắt đầu đã lưu
    assert r.status_code == 400 and r.json()["code"] == "NGAY_KHONG_HOP_LE"
    r = await an.patch(f"/ngan-sach/{ns['ma_ngan_sach']}", {"ngay_ket_thuc": "2026-09-15"})     # kéo dài đè lên ngân sách tháng 9
    assert r.status_code == 409

    # cách ly + xóa
    assert (await binh.get(f"/ngan-sach/{ns['ma_ngan_sach']}")).status_code == 404
    assert (await binh.delete(f"/ngan-sach/{ns['ma_ngan_sach']}")).status_code == 404
    assert (await an.delete(f"/ngan-sach/{ns['ma_ngan_sach']}")).status_code == 204
    assert (await an.get(f"/ngan-sach/{ns['ma_ngan_sach']}")).status_code == 404


async def test_danh_sach_ngan_sach_loc_va_phan_trang(an):
    an_uong, di_chuyen = await an.danh_muc("Ăn uống"), await an.danh_muc("Di chuyển")
    await tao_ns(an, an_uong, "100")
    await tao_ns(an, di_chuyen, "100")
    await tao_ns(an, an_uong, "100", ngay_bat_dau="2026-09-01", ngay_ket_thuc="2026-09-30")
    assert (await an.get("/ngan-sach")).json()["tong"] == 3
    assert (await an.get("/ngan-sach", params={"hieu_luc_tai": "2026-08-15"})).json()["tong"] == 2
    assert (await an.get("/ngan-sach", params={"hieu_luc_tai": "2026-09-15", "ma_danh_muc": an_uong})).json()["tong"] == 1
    p = (await an.get("/ngan-sach", params={"kich_thuoc": 2, "trang": 2})).json()
    assert p["tong"] == 3 and len(p["items"]) == 1


# ---------------- Thông báo ----------------
async def thong_bao(nguoi, **p):
    return (await nguoi.get("/thong-bao", params=p)).json()


async def test_canh_bao_vuot_ngan_sach_chi_bao_mot_lan_luc_vuot(an):
    vi = await an.tao_vi(so_du="10000000")
    an_uong = await an.danh_muc("Ăn uống")
    await tao_ns(an, an_uong, "100000")
    t = "2026-08-10T12:00:00+07:00"

    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="60000")], t)
    assert (await thong_bao(an))["tong"] == 0                         # 60% chưa vượt
    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="50000")], t)  # 110.000 > 100.000 -> vượt
    tb = await thong_bao(an)
    assert tb["tong"] == 1 and tb["items"][0]["loai"] == "VUOTHANMUC" and tb["items"][0]["da_xem"] is False
    assert "110.000 ₫" in tb["items"][0]["noi_dung"] and "100.000 ₫" in tb["items"][0]["noi_dung"]
    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="10000")], t)   # đã vượt từ trước -> không báo lại
    assert (await thong_bao(an))["tong"] == 1
    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="999999")], "2026-10-10T12:00:00+07:00")  # ngoài kỳ ngân sách
    assert (await thong_bao(an))["tong"] == 1


async def test_canh_bao_ngan_sach_tong_va_theo_danh_muc_doc_lap(an):
    vi = await an.tao_vi(so_du="10000000")
    an_uong = await an.danh_muc("Ăn uống")
    await tao_ns(an, an_uong, "100000")
    await tao_ns(an, None, "150000", ngay_bat_dau="2026-08-01", ngay_ket_thuc="2026-08-31")
    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="120000")], "2026-08-10T12:00:00+07:00")   # vượt ngân sách Ăn uống, chưa vượt tổng
    assert [t["loai"] for t in (await thong_bao(an))["items"]] == ["VUOTHANMUC"]
    await an.tao_gd(vi["ma_vi"], [dong(await an.danh_muc("Di chuyển"), don_gia="40000")], "2026-08-11T12:00:00+07:00")  # tổng 160k > 150k
    tb = (await thong_bao(an))["items"]
    assert len(tb) == 2 and all(t["loai"] == "VUOTHANMUC" for t in tb)


async def test_canh_bao_nguy_co_tham_hut(an):
    vi = await an.tao_vi("Ví nhỏ", "100000")
    an_uong = await an.danh_muc("Ăn uống")
    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="80000")])
    assert (await thong_bao(an))["tong"] == 0
    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="50000")])         # 20.000 - 50.000 = -30.000
    tb = (await thong_bao(an))["items"]
    assert len(tb) == 1 and tb[0]["loai"] == "NGUYCOTHAMHUT" and "-30.000 ₫" in tb[0]["noi_dung"]
    await an.tao_gd(vi["ma_vi"], [dong(an_uong, don_gia="10000")])         # đã âm sẵn -> không báo lại
    assert (await thong_bao(an))["tong"] == 1
    assert D(await an.so_du(vi["ma_vi"])) == D("-40000")                    # vẫn ghi nhận đủ, không chặn người dùng


async def test_the_tin_dung_am_khong_bao_tham_hut(an):
    the = await an.tao_vi("Visa", "0", loai="THETINDUNG")
    await an.tao_gd(the["ma_vi"], [dong(await an.danh_muc("Mua sắm"), don_gia="5000000")])
    assert (await thong_bao(an))["tong"] == 0 and D(await an.so_du(the["ma_vi"])) == D("-5000000")


async def test_api_thong_bao_doc_dem_xoa_va_cach_ly(an, binh):
    vi = await an.tao_vi("Nhỏ", "10")
    for _ in range(1):
        await an.tao_gd(vi["ma_vi"], [dong(await an.danh_muc("Ăn uống"), don_gia="50")])
    assert (await an.get("/thong-bao/chua-doc/so-luong")).json() == {"so_luong": 1}
    tb = (await thong_bao(an))["items"][0]
    assert (await binh.patch(f"/thong-bao/{tb['ma_thong_bao']}", {"da_xem": True})).status_code == 404
    assert (await binh.get("/thong-bao/chua-doc/so-luong")).json() == {"so_luong": 0}

    assert (await an.patch(f"/thong-bao/{tb['ma_thong_bao']}", {"da_xem": True})).json()["da_xem"] is True
    assert (await an.get("/thong-bao/chua-doc/so-luong")).json() == {"so_luong": 0}
    assert (await thong_bao(an, da_xem="false"))["tong"] == 0 and (await thong_bao(an, da_xem="true"))["tong"] == 1

    await an.patch(f"/thong-bao/{tb['ma_thong_bao']}", {"da_xem": False})
    assert (await an.post("/thong-bao/danh-dau-tat-ca-da-doc")).json() == {"da_cap_nhat": 1}
    assert (await an.delete(f"/thong-bao/{tb['ma_thong_bao']}")).status_code == 204
    assert (await thong_bao(an))["tong"] == 0
