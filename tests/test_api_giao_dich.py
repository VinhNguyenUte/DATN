import asyncio
from decimal import Decimal as D

import pytest

from tests.conftest import LA_POSTGRES, dong


async def test_tao_chi_tru_so_du_va_tinh_thanh_tien(an):
    vi = await an.tao_vi(so_du="1000000")
    an_uong, cf = await an.danh_muc("Ăn uống"), await an.danh_muc("Giải trí")
    gd = await an.tao_gd(vi["ma_vi"], [dong(an_uong, "Phở", "50000"), dong(cf, "Cà phê", "30000", "2")], ghi_chu="Hôm nay")
    assert [D(c["thanh_tien"]) for c in gd["chi_tiets"]] == [D("50000"), D("60000")]
    assert D(gd["tong_tien"]) == D("110000")
    assert D(await an.so_du(vi["ma_vi"])) == D("890000")


async def test_thu_cong_so_du_va_lam_tron(an):
    vi = await an.tao_vi(so_du="0")
    luong = await an.danh_muc("Lương")
    gd = await an.tao_gd(vi["ma_vi"], [dong(luong, "Lương T10", "15000000"), dong(luong, "Thưởng KPI", "10000.50", "1.5")])
    assert D(gd["chi_tiets"][1]["thanh_tien"]) == D("15000.75")
    assert D(await an.so_du(vi["ma_vi"])) == D("15015000.75")


async def test_khong_cho_lan_thu_chi_trong_mot_giao_dich(an):
    vi = await an.tao_vi()
    r = await an.post("/giao-dich", {"ma_vi": vi["ma_vi"], "chi_tiets": [dong(await an.danh_muc("Lương")), dong(await an.danh_muc("Ăn uống"))]})
    assert r.status_code == 400 and r.json()["code"] == "GIAO_DICH_LAN_LOAI"
    assert D(await an.so_du(vi["ma_vi"])) == D("1000000")           # không có gì bị ghi
    assert (await an.get("/giao-dich")).json()["tong"] == 0


async def test_khong_dung_duoc_vi_hoac_danh_muc_cua_nguoi_khac(an, binh):
    vi_an, vi_binh = await an.tao_vi(), await binh.tao_vi()
    dm_an, dm_binh = await an.danh_muc("Ăn uống"), await binh.danh_muc("Ăn uống")
    assert (await an.post("/giao-dich", {"ma_vi": vi_binh["ma_vi"], "chi_tiets": [dong(dm_an)]})).status_code == 404
    r = await an.post("/giao-dich", {"ma_vi": vi_an["ma_vi"], "chi_tiets": [dong(dm_binh)]})
    assert r.status_code == 404 and r.json()["code"] == "DANH_MUC_KHONG_TON_TAI"
    assert D(await binh.so_du(vi_binh["ma_vi"])) == D("1000000")


async def test_cach_ly_giao_dich_giua_cac_user(an, binh):
    vi = await an.tao_vi()
    gd = await an.tao_gd(vi["ma_vi"], [dong(await an.danh_muc("Ăn uống"))])
    gid = gd["ma_giao_dich"]
    assert (await binh.get(f"/giao-dich/{gid}")).status_code == 404
    assert (await binh.patch(f"/giao-dich/{gid}", {"ghi_chu": "hack"})).status_code == 404
    assert (await binh.delete(f"/giao-dich/{gid}")).status_code == 404
    assert (await binh.get("/giao-dich")).json()["tong"] == 0
    assert (await an.get(f"/giao-dich/{gid}")).status_code == 200


async def test_validation_dau_vao(an):
    vi = await an.tao_vi()
    dm = await an.danh_muc("Ăn uống")
    bad = [
        {"ma_vi": vi["ma_vi"], "chi_tiets": []},
        {"ma_vi": vi["ma_vi"], "chi_tiets": [dong(dm, don_gia="-5")]},
        {"ma_vi": vi["ma_vi"], "chi_tiets": [dong(dm, so_luong="0")]},
        {"ma_vi": vi["ma_vi"], "chi_tiets": [{**dong(dm), "thanh_tien": "1"}]},   # client không được gửi thanh_tien
        {"ma_vi": "khong-phai-uuid", "chi_tiets": [dong(dm)]},
    ]
    for body in bad:
        assert (await an.post("/giao-dich", body)).status_code == 422, body
    assert D(await an.so_du(vi["ma_vi"])) == D("1000000")


async def test_sua_giao_dich_dieu_chinh_so_du(an):
    vi = await an.tao_vi(so_du="1000000")
    an_uong, luong = await an.danh_muc("Ăn uống"), await an.danh_muc("Lương")
    gd = await an.tao_gd(vi["ma_vi"], [dong(an_uong, "Phở", "100000")])
    gid, ma_vi = gd["ma_giao_dich"], vi["ma_vi"]
    assert D(await an.so_du(ma_vi)) == D("900000")

    # chỉ sửa ghi chú -> số dư không đổi
    assert (await an.patch(f"/giao-dich/{gid}", {"ghi_chu": "Ghi chú mới"})).json()["ghi_chu"] == "Ghi chú mới"
    assert D(await an.so_du(ma_vi)) == D("900000")

    # thay các dòng: 100k -> 250k  => số dư giảm thêm 150k
    r = await an.patch(f"/giao-dich/{gid}", {"chi_tiets": [dong(an_uong, "Tiệc", "250000")]})
    assert r.status_code == 200 and D(r.json()["tong_tien"]) == D("250000") and len(r.json()["chi_tiets"]) == 1
    assert D(await an.so_du(ma_vi)) == D("750000")

    # đổi từ CHI sang THU 400k: hoàn 250k rồi cộng 400k => 1.000.000 - 0 + 400.000
    r = await an.patch(f"/giao-dich/{gid}", {"chi_tiets": [dong(luong, "Hoàn tiền", "400000")]})
    assert r.status_code == 200
    assert D(await an.so_du(ma_vi)) == D("1400000")


async def test_doi_vi_cua_giao_dich_hoan_vi_cu_ap_vi_moi(an):
    v1, v2 = await an.tao_vi("V1", "1000000"), await an.tao_vi("V2", "500000")
    gd = await an.tao_gd(v1["ma_vi"], [dong(await an.danh_muc("Ăn uống"), don_gia="200000")])
    assert D(await an.so_du(v1["ma_vi"])) == D("800000")
    r = await an.patch(f"/giao-dich/{gd['ma_giao_dich']}", {"ma_vi": v2["ma_vi"]})
    assert r.status_code == 200 and r.json()["ma_vi"] == v2["ma_vi"]
    assert D(await an.so_du(v1["ma_vi"])) == D("1000000")
    assert D(await an.so_du(v2["ma_vi"])) == D("300000")


async def test_xoa_giao_dich_hoan_lai_so_du(an):
    vi = await an.tao_vi(so_du="1000000")
    chi = await an.tao_gd(vi["ma_vi"], [dong(await an.danh_muc("Ăn uống"), don_gia="300000")])
    thu = await an.tao_gd(vi["ma_vi"], [dong(await an.danh_muc("Lương"), don_gia="5000000")])
    assert D(await an.so_du(vi["ma_vi"])) == D("5700000")
    assert (await an.delete(f"/giao-dich/{chi['ma_giao_dich']}")).status_code == 204
    assert D(await an.so_du(vi["ma_vi"])) == D("6000000")
    assert (await an.delete(f"/giao-dich/{thu['ma_giao_dich']}")).status_code == 204
    assert D(await an.so_du(vi["ma_vi"])) == D("1000000")
    assert (await an.get(f"/giao-dich/{chi['ma_giao_dich']}")).status_code == 404
    assert (await an.delete(f"/giao-dich/{chi['ma_giao_dich']}")).status_code == 404


async def test_danh_sach_loc_phan_trang_sap_xep(an):
    v1, v2 = await an.tao_vi("V1", "0"), await an.tao_vi("V2", "0")
    an_uong, di_chuyen, luong = await an.danh_muc("Ăn uống"), await an.danh_muc("Di chuyển"), await an.danh_muc("Lương")
    await an.tao_gd(v1["ma_vi"], [dong(an_uong, "Phở bò", "50000")], "2026-08-01T12:00:00+07:00", "ăn sáng")
    await an.tao_gd(v1["ma_vi"], [dong(di_chuyen, "Grab", "40000")], "2026-08-02T12:00:00+07:00")
    await an.tao_gd(v2["ma_vi"], [dong(an_uong, "Bún chả", "60000")], "2026-08-03T12:00:00+07:00", "giảm giá 50% nhé")
    await an.tao_gd(v2["ma_vi"], [dong(luong, "Lương", "9000000")], "2026-08-04T12:00:00+07:00")
    await an.tao_gd(v1["ma_vi"], [dong(an_uong, "Cơm", "45000")], "2026-08-05T12:00:00+07:00")

    ds = (await an.get("/giao-dich")).json()
    assert ds["tong"] == 5
    ngays = [g["ngay_giao_dich"][:10] for g in ds["items"]]
    assert ngays == sorted(ngays, reverse=True)                      # mới nhất trước

    f = lambda **p: an.get("/giao-dich", params=p)  # noqa: E731
    assert (await f(tu_ngay="2026-08-02", den_ngay="2026-08-04")).json()["tong"] == 3
    assert (await f(tu_ngay="2026-08-04")).json()["tong"] == 2
    assert (await f(den_ngay="2026-08-01")).json()["tong"] == 1
    assert (await f(loai="THU")).json()["tong"] == 1
    assert (await f(loai="CHI")).json()["tong"] == 4
    assert (await f(ma_vi=v2["ma_vi"])).json()["tong"] == 2
    assert (await f(ma_danh_muc=an_uong)).json()["tong"] == 3
    assert (await f(tu_khoa="grab")).json()["tong"] == 1               # tên mặt hàng, không phân biệt hoa thường
    assert (await f(tu_khoa="ăn sáng")).json()["tong"] == 1            # ghi chú
    assert (await f(tu_khoa="50%")).json()["tong"] == 1                # '%' được escape, không phải wildcard
    assert (await f(tu_khoa="%")).json()["tong"] == 1
    assert (await f(tu_khoa="_")).json()["tong"] == 0                  # '_' không phải wildcard
    assert (await f(loai="CHI", ma_vi=v1["ma_vi"], tu_ngay="2026-08-02")).json()["tong"] == 2

    p1 = (await f(kich_thuoc=2, trang=1)).json()
    p3 = (await f(kich_thuoc=2, trang=3)).json()
    assert p1["tong"] == 5 and len(p1["items"]) == 2 and len(p3["items"]) == 1 and p3["trang"] == 3
    ids = {g["ma_giao_dich"] for t in (1, 2, 3) for g in (await f(kich_thuoc=2, trang=t)).json()["items"]}
    assert len(ids) == 5                                               # không trùng, không sót

    for bad in ({"kich_thuoc": 1000}, {"trang": 0}, {"loai": "KHAC"}, {"tu_ngay": "2026-08-10", "den_ngay": "2026-08-01"}, {"la": 1}):
        assert (await f(**bad)).status_code == 422, bad


async def test_ranh_gioi_ngay_tinh_theo_gio_viet_nam(an):
    vi = await an.tao_vi(so_du="0")
    dm = await an.danh_muc("Ăn uống")
    # 00:30 ngày 1/9 giờ VN = 17:30 ngày 31/8 UTC -> vẫn phải thuộc ngày 1/9
    await an.tao_gd(vi["ma_vi"], [dong(dm)], "2026-09-01T00:30:00+07:00")
    await an.tao_gd(vi["ma_vi"], [dong(dm)], "2026-08-31T23:30:00+07:00")
    thang9 = (await an.get("/giao-dich", params={"tu_ngay": "2026-09-01", "den_ngay": "2026-09-30"})).json()
    thang8 = (await an.get("/giao-dich", params={"tu_ngay": "2026-08-01", "den_ngay": "2026-08-31"})).json()
    assert thang9["tong"] == 1 and thang8["tong"] == 1
    # input không kèm timezone được hiểu là giờ VN
    await an.tao_gd(vi["ma_vi"], [dong(dm)], "2026-09-15T01:00:00")
    assert (await an.get("/giao-dich", params={"tu_ngay": "2026-09-15", "den_ngay": "2026-09-15"})).json()["tong"] == 1


@pytest.mark.skipif(not LA_POSTGRES, reason="cần PostgreSQL thật: SQLite dùng 1 connection nên không có song song thực sự")
async def test_song_song_khong_mat_cap_nhat_so_du(an):
    vi = await an.tao_vi(so_du="10000000")
    dm = await an.danh_muc("Ăn uống")
    body = {"ma_vi": vi["ma_vi"], "chi_tiets": [dong(dm, don_gia="10000")]}
    kq = await asyncio.gather(*(an.post("/giao-dich", body) for _ in range(40)))
    assert all(r.status_code == 201 for r in kq)
    assert D(await an.so_du(vi["ma_vi"])) == D("10000000") - 40 * D("10000")   # không mất lần cập nhật nào


@pytest.mark.skipif(not LA_POSTGRES, reason="cần PostgreSQL thật")
async def test_song_song_xoa_cung_giao_dich_chi_hoan_mot_lan(an):
    vi = await an.tao_vi(so_du="1000000")
    gd = await an.tao_gd(vi["ma_vi"], [dong(await an.danh_muc("Ăn uống"), don_gia="100000")])
    kq = await asyncio.gather(*(an.delete(f"/giao-dich/{gd['ma_giao_dich']}") for _ in range(8)))
    assert sorted(r.status_code for r in kq) == [204] + [404] * 7
    assert D(await an.so_du(vi["ma_vi"])) == D("1000000")                      # chỉ hoàn đúng 1 lần
