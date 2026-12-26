import jwt
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models import NguoiDung
from app.models.enums import TrangThaiNguoiDung, VaiTro
from tests.conftest import MAT_KHAU, dang_ky


async def test_dang_ky_tao_san_14_danh_muc_va_khong_lo_mat_khau(client):
    r = await client.post("/api/v1/auth/dang-ky", json={"email": " An@Example.com ", "mat_khau": MAT_KHAU, "ho_ten": "An"})
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "an@example.com" and body["vai_tro"] == "NGUOIDUNG"
    assert "mat_khau_ma_hoa" not in body and "mat_khau" not in body

    an = await dang_ky(client, "khac@example.com")
    dms = (await an.get("/danh-muc")).json()
    assert len(dms) == 14
    assert {d["trang_thai"] for d in dms} == {"DADUYET"}
    assert sum(d["loai"] == "THU" for d in dms) == 4


async def test_dang_ky_trung_email_409(client):
    await dang_ky(client, "an@example.com")
    r = await client.post("/api/v1/auth/dang-ky", json={"email": "AN@example.com", "mat_khau": MAT_KHAU, "ho_ten": "X"})
    assert r.status_code == 409 and r.json()["code"] == "EMAIL_DA_TON_TAI"


async def test_dang_nhap_phan_biet_sai_mat_khau_va_tai_khoan_khong_ton_tai(client, an):
    sai_mk = await client.post("/api/v1/auth/dang-nhap", json={"email": an.email, "mat_khau": "SaiMatKhau1"})
    sai_email = await client.post("/api/v1/auth/dang-nhap", json={"email": "ko-co@example.com", "mat_khau": "SaiMatKhau1"})
    assert sai_mk.status_code == 401 and sai_mk.json()["code"] == "SAI_MAT_KHAU"
    assert sai_email.status_code == 401 and sai_email.json()["code"] == "TAI_KHOAN_KHONG_TON_TAI"


async def test_quen_mat_khau_va_dat_lai_mat_khau(client, an):
    not_found = await client.post("/api/v1/auth/quen-mat-khau", json={"email": "ko-co@example.com"})
    assert not_found.status_code == 404 and not_found.json()["code"] == "TAI_KHOAN_KHONG_TON_TAI"

    req = await client.post("/api/v1/auth/quen-mat-khau", json={"email": an.email})
    assert req.status_code == 200
    otp = req.json()["otp_demo"]
    assert len(otp) == 6

    bad_otp = await client.post(
        "/api/v1/auth/dat-lai-mat-khau",
        json={"email": an.email, "ma_otp": "000000" if otp != "000000" else "111111", "mat_khau_moi": "MatKhauMoi99"},
    )
    assert bad_otp.status_code == 400 and bad_otp.json()["code"] == "OTP_KHONG_HOP_LE"

    ok = await client.post(
        "/api/v1/auth/dat-lai-mat-khau",
        json={"email": an.email, "ma_otp": otp, "mat_khau_moi": "MatKhauMoi99"},
    )
    assert ok.status_code == 200
    assert (await client.post("/api/v1/auth/dang-nhap", json={"email": an.email, "mat_khau": "MatKhauMoi99"})).status_code == 200


async def test_dang_nhap_google(client, monkeypatch):
    # Thiếu id_token/access_token -> bị từ chối 422
    no_tok = await client.post("/api/v1/auth/google", json={})
    assert no_tok.status_code == 422

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class _FakeAsyncClient:
        def __init__(self, payload: dict, status_code: int = 200):
            self._payload = payload
            self._status = status_code

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, **kwargs):
            return _FakeResp(self._status, self._payload)

    # Email chưa được Google xác thực -> từ chối 401
    monkeypatch.setattr(
        "app.services.auth_service.httpx.AsyncClient",
        lambda **kw: _FakeAsyncClient({"email": "unverified@gmail.com", "email_verified": False}),
    )
    unverified = await client.post("/api/v1/auth/google", json={"access_token": "fake-google-access-token"})
    assert unverified.status_code == 401 and unverified.json()["code"] == "GOOGLE_EMAIL_CHUA_XAC_THUC"

    # Email đã được Google xác thực -> tạo tài khoản & trả về JWT
    monkeypatch.setattr(
        "app.services.auth_service.httpx.AsyncClient",
        lambda **kw: _FakeAsyncClient(
            {"email": "google.user@gmail.com", "email_verified": "true", "name": "Google User"}
        ),
    )
    r = await client.post("/api/v1/auth/google", json={"id_token": "fake-google-id-token"})
    assert r.status_code == 200
    tok = r.json()["access_token"]
    me = await client.get("/api/v1/nguoi-dung/toi", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200 and me.json()["email"] == "google.user@gmail.com"


async def test_oauth2_form_cho_swagger(client, an):
    r = await client.post("/api/v1/auth/token", data={"username": an.email, "password": MAT_KHAU})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"


async def test_truy_cap_can_token(client, an):
    assert (await client.get("/api/v1/nguoi-dung/toi")).status_code == 401
    bad = await client.get("/api/v1/nguoi-dung/toi", headers={"Authorization": "Bearer rac"})
    assert bad.status_code == 401 and bad.json()["code"] == "TOKEN_KHONG_HOP_LE"
    assert (await an.get("/nguoi-dung/toi")).json()["email"] == an.email


async def test_refresh_token_va_chong_dung_nham_loai(client, an):
    tok = (await client.post("/api/v1/auth/dang-nhap", json={"email": an.email, "mat_khau": MAT_KHAU})).json()
    # refresh token KHÔNG dùng được như access token
    r = await client.get("/api/v1/nguoi-dung/toi", headers={"Authorization": f"Bearer {tok['refresh_token']}"})
    assert r.status_code == 401
    # access token KHÔNG dùng được để làm mới
    r = await client.post("/api/v1/auth/lam-moi", json={"refresh_token": tok["access_token"]})
    assert r.status_code == 401
    r = await client.post("/api/v1/auth/lam-moi", json={"refresh_token": tok["refresh_token"]})
    assert r.status_code == 200
    moi = r.json()["access_token"]
    assert (await client.get("/api/v1/nguoi-dung/toi", headers={"Authorization": f"Bearer {moi}"})).status_code == 200


async def test_token_het_han_va_gia_mao(client, an):
    s = get_settings()
    het_han = jwt.encode({"sub": an.user["ma_nguoi_dung"], "type": "access", "exp": 1}, s.SECRET_KEY, algorithm=s.ALGORITHM)
    r = await client.get("/api/v1/nguoi-dung/toi", headers={"Authorization": f"Bearer {het_han}"})
    assert r.status_code == 401 and r.json()["code"] == "TOKEN_HET_HAN"
    gia = jwt.encode({"sub": an.user["ma_nguoi_dung"], "type": "access", "exp": 9999999999}, "khoa-khac-" * 5, algorithm="HS256")
    assert (await client.get("/api/v1/nguoi-dung/toi", headers={"Authorization": f"Bearer {gia}"})).status_code == 401
    # alg=none
    none_tok = jwt.encode({"sub": an.user["ma_nguoi_dung"], "type": "access", "exp": 9999999999}, None, algorithm="none")
    assert (await client.get("/api/v1/nguoi-dung/toi", headers={"Authorization": f"Bearer {none_tok}"})).status_code == 401


async def test_doi_mat_khau(client, an):
    r = await an.post("/nguoi-dung/toi/doi-mat-khau", {"mat_khau_cu": "SaiSai123", "mat_khau_moi": "MatKhauMoi99"})
    assert r.status_code == 400 and r.json()["code"] == "MAT_KHAU_CU_SAI"
    r = await an.post("/nguoi-dung/toi/doi-mat-khau", {"mat_khau_cu": MAT_KHAU, "mat_khau_moi": "MatKhauMoi99"})
    assert r.status_code == 204
    assert (await client.post("/api/v1/auth/dang-nhap", json={"email": an.email, "mat_khau": MAT_KHAU})).status_code == 401
    assert (await client.post("/api/v1/auth/dang-nhap", json={"email": an.email, "mat_khau": "MatKhauMoi99"})).status_code == 200


async def test_admin_chan_nguoi_dung_co_hieu_luc_ngay(client, session_factory, an, binh):
    async with session_factory() as s:  # nâng binh lên admin (tạo admin đầu tiên làm bằng script)
        u = await s.scalar(select(NguoiDung).where(NguoiDung.email == binh.email))
        u.vai_tro = VaiTro.QUANTRIVIEN
        await s.commit()

    assert (await an.get("/admin/nguoi-dung")).status_code == 403        # user thường bị cấm
    ds = (await binh.get("/admin/nguoi-dung", params={"tu_khoa": "an@"})).json()
    assert ds["tong"] == 1

    assert (await binh.patch(f"/admin/nguoi-dung/{binh.user['ma_nguoi_dung']}", {"trang_thai": "CHAN"})).status_code == 400  # tự chặn mình

    r = await binh.patch(f"/admin/nguoi-dung/{an.user['ma_nguoi_dung']}", {"trang_thai": "CHAN"})
    assert r.status_code == 200 and r.json()["trang_thai"] == "CHAN"
    # token cũ của an bị từ chối NGAY, đăng nhập lại cũng bị chặn
    assert (await an.get("/nguoi-dung/toi")).status_code == 403
    r = await client.post("/api/v1/auth/dang-nhap", json={"email": an.email, "mat_khau": MAT_KHAU})
    assert r.status_code == 403 and r.json()["code"] == "TAI_KHOAN_BI_CHAN"


async def test_validation_422(client):
    r = await client.post("/api/v1/auth/dang-ky", json={"email": "khong-phai-email", "mat_khau": "123", "ho_ten": ""})
    assert r.status_code == 422
