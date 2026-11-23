from decimal import Decimal as D

from tests.conftest import dong


async def test_vi_crud_va_cach_ly_du_lieu(an, binh):
    vi = await an.tao_vi("Techcombank", "2500000")
    assert D(vi["so_du"]) == D("2500000") and vi["tien_te"] == "VND"
    assert len((await an.get("/tai-khoan")).json()) == 1

    r = await an.patch(f"/tai-khoan/{vi['ma_vi']}", {"ten": "TCB", "so_du": "3000000"})
    assert r.json()["ten"] == "TCB" and D(r.json()["so_du"]) == D("3000000")

    # người khác không thấy / không sửa / không xóa được (404, không phải 403 -> không lộ sự tồn tại)
    assert (await binh.get(f"/tai-khoan/{vi['ma_vi']}")).status_code == 404
    assert (await binh.patch(f"/tai-khoan/{vi['ma_vi']}", {"ten": "hack"})).status_code == 404
    assert (await binh.delete(f"/tai-khoan/{vi['ma_vi']}")).status_code == 404
    assert (await binh.get("/tai-khoan")).json() == []

    assert (await an.delete(f"/tai-khoan/{vi['ma_vi']}")).status_code == 204
    assert (await an.get(f"/tai-khoan/{vi['ma_vi']}")).status_code == 404


async def test_khong_xoa_duoc_vi_da_co_giao_dich(an):
    vi = await an.tao_vi()
    await an.tao_gd(vi["ma_vi"], [dong(await an.danh_muc("Ăn uống"))])
    r = await an.delete(f"/tai-khoan/{vi['ma_vi']}")
    assert r.status_code == 409 and r.json()["code"] == "VI_DANG_DUOC_DUNG"


async def test_vi_validation(an):
    for body in ({"ten": "", "loai": "NGANHANG"}, {"ten": "x", "loai": "BITCOIN"}, {"ten": "x", "loai": "NGANHANG", "tien_te": "vnd"}):
        assert (await an.post("/tai-khoan", body)).status_code == 422


async def test_danh_muc_tao_trung_ten_va_loc(an, binh):
    r = await an.post("/danh-muc", {"ten": "Thú cưng", "loai": "CHI", "bieu_tuong": "🐶"})
    assert r.status_code == 201 and r.json()["trang_thai"] == "CHUADUYET"

    r = await an.post("/danh-muc", {"ten": "thú CƯNG", "loai": "CHI"})   # trùng không phân biệt hoa thường
    assert r.status_code == 409 and r.json()["code"] == "DANH_MUC_TRUNG"
    assert (await an.post("/danh-muc", {"ten": "Thú cưng", "loai": "THU"})).status_code == 201  # khác loại thì được

    assert [d["ten"] for d in (await an.get("/danh-muc", params={"tu_khoa": "thú"})).json()] == ["Thú cưng", "Thú cưng"]
    assert len((await an.get("/danh-muc", params={"loai": "THU"})).json()) == 5
    assert len((await an.get("/danh-muc", params={"trang_thai": "CHUADUYET"})).json()) == 2
    # binh có danh mục riêng, "Thú cưng" của an không tồn tại với binh
    assert (await binh.get("/danh-muc", params={"tu_khoa": "thú"})).json() == []


async def test_danh_muc_xoa_va_cach_ly(an, binh):
    dm = (await an.post("/danh-muc", {"ten": "Tạm", "loai": "CHI"})).json()
    assert (await binh.delete(f"/danh-muc/{dm['ma_danh_muc']}")).status_code == 404
    assert (await binh.patch(f"/danh-muc/{dm['ma_danh_muc']}", {"ten": "hack"})).status_code == 404

    vi = await an.tao_vi()
    await an.tao_gd(vi["ma_vi"], [dong(dm["ma_danh_muc"])])
    r = await an.delete(f"/danh-muc/{dm['ma_danh_muc']}")
    assert r.status_code == 409 and r.json()["code"] == "DANH_MUC_DANG_DUOC_DUNG"

    dm2 = (await an.post("/danh-muc", {"ten": "Chưa dùng", "loai": "CHI"})).json()
    assert (await an.delete(f"/danh-muc/{dm2['ma_danh_muc']}")).status_code == 204


async def test_quy_trinh_duyet_danh_muc(an, admin):
    dm = (await an.post("/danh-muc", {"ten": "Cá cược", "loai": "CHI"})).json()
    id_ = dm["ma_danh_muc"]
    vi = await an.tao_vi()

    # user thường không duyệt được
    assert (await an.patch(f"/admin/danh-muc/{id_}/duyet", {"trang_thai": "DADUYET"})).status_code == 403

    cho_duyet = (await admin.get("/admin/danh-muc")).json()
    assert cho_duyet["tong"] == 1 and cho_duyet["items"][0]["ma_danh_muc"] == id_

    # Bị từ chối -> không dùng được cho giao dịch mới
    assert (await admin.patch(f"/admin/danh-muc/{id_}/duyet", {"trang_thai": "TUCHOI"})).status_code == 200
    r = await an.post("/giao-dich", {"ma_vi": vi["ma_vi"], "chi_tiets": [dong(id_)]})
    assert r.status_code == 400 and r.json()["code"] == "DANH_MUC_BI_TU_CHOI"
    assert (await an.post("/ngan-sach", {"ma_danh_muc": id_, "gioi_han_ngan_sach": "1000",
                                          "ngay_bat_dau": "2026-08-01", "ngay_ket_thuc": "2026-08-31"})).status_code == 400

    # Đổi tên = gửi lại để duyệt -> về CHUADUYET -> dùng lại được
    r = await an.patch(f"/danh-muc/{id_}", {"ten": "Giải trí mạo hiểm"})
    assert r.json()["trang_thai"] == "CHUADUYET"
    assert (await an.post("/giao-dich", {"ma_vi": vi["ma_vi"], "chi_tiets": [dong(id_)]})).status_code == 201

    assert (await admin.patch(f"/admin/danh-muc/{id_}/duyet", {"trang_thai": "DADUYET"})).json()["trang_thai"] == "DADUYET"
    assert (await admin.get("/admin/danh-muc")).json()["tong"] == 0


async def test_chuan_hoa_unicode_nfd_nfc_khong_tao_trung(an):
    import unicodedata

    nfc = "Thú cưng"
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfc != nfd and len(nfd) > len(nfc)
    r = await an.post("/danh-muc", {"ten": nfd, "loai": "CHI"})            # bàn phím iOS có thể gửi dạng này
    assert r.status_code == 201 and r.json()["ten"] == nfc                  # được lưu ở dạng NFC chuẩn
    assert (await an.post("/danh-muc", {"ten": nfc.upper(), "loai": "CHI"})).status_code == 409
    assert len((await an.get("/danh-muc", params={"tu_khoa": nfd})).json()) == 1
