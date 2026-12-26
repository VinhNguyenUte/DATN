from decimal import Decimal

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import desc, select

from app.api.deps import CurrentUser, DbSession
from app.models import ChiTietTietKiem, MucTieuTietKiem, TaiKhoanNganHang
from app.models.enums import TrangThaiMucTieu
from app.schemas.tiet_kiem import (
    ChiTietTietKiemCreate,
    ChiTietTietKiemRead,
    MucTieuTietKiemCreate,
    MucTieuTietKiemRead,
    MucTieuTietKiemUpdate,
)

router = APIRouter(prefix="/tiet-kiem", tags=["Mục tiêu tiết kiệm"])


@router.get("", response_model=list[MucTieuTietKiemRead])
async def danh_sach_muc_tieu(db: DbSession, user: CurrentUser):
    rows = (
        await db.scalars(
            select(MucTieuTietKiem)
            .where(MucTieuTietKiem.ma_nguoi_dung == user.ma_nguoi_dung)
            .order_by(desc(MucTieuTietKiem.ngay_tao))
        )
    ).all()
    return rows


@router.post("", response_model=MucTieuTietKiemRead, status_code=status.HTTP_201_CREATED)
async def tao_muc_tieu(payload: MucTieuTietKiemCreate, db: DbSession, user: CurrentUser):
    mt = MucTieuTietKiem(
        ma_nguoi_dung=user.ma_nguoi_dung,
        tieu_de=payload.tieu_de.strip(),
        so_tien_muc_tieu=payload.so_tien_muc_tieu,
        so_tien_hien_tai=Decimal("0"),
        ngay_muc_tieu=payload.ngay_muc_tieu,
        trang_thai=TrangThaiMucTieu.DANGTHUCHIEN,
    )
    db.add(mt)
    await db.commit()
    await db.refresh(mt)
    return mt


@router.patch("/{ma_muc_tieu}", response_model=MucTieuTietKiemRead)
async def cap_nhat_muc_tieu(
    ma_muc_tieu: str, payload: MucTieuTietKiemUpdate, db: DbSession, user: CurrentUser
):
    mt = await db.scalar(
        select(MucTieuTietKiem).where(
            MucTieuTietKiem.ma_muc_tieu == ma_muc_tieu,
            MucTieuTietKiem.ma_nguoi_dung == user.ma_nguoi_dung,
        )
    )
    if not mt:
        raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu tiết kiệm")

    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(mt, k, v)
    await db.commit()
    await db.refresh(mt)
    return mt


@router.delete("/{ma_muc_tieu}", status_code=status.HTTP_204_NO_CONTENT)
async def xoa_muc_tieu(ma_muc_tieu: str, db: DbSession, user: CurrentUser):
    mt = await db.scalar(
        select(MucTieuTietKiem).where(
            MucTieuTietKiem.ma_muc_tieu == ma_muc_tieu,
            MucTieuTietKiem.ma_nguoi_dung == user.ma_nguoi_dung,
        )
    )
    if not mt:
        raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu tiết kiệm")
    await db.delete(mt)
    await db.commit()


@router.get("/{ma_muc_tieu}/chi-tiet", response_model=list[ChiTietTietKiemRead])
async def danh_sach_chi_tiet(ma_muc_tieu: str, db: DbSession, user: CurrentUser):
    mt = await db.scalar(
        select(MucTieuTietKiem).where(
            MucTieuTietKiem.ma_muc_tieu == ma_muc_tieu,
            MucTieuTietKiem.ma_nguoi_dung == user.ma_nguoi_dung,
        )
    )
    if not mt:
        raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu tiết kiệm")

    rows = (
        await db.scalars(
            select(ChiTietTietKiem)
            .where(ChiTietTietKiem.ma_muc_tieu == ma_muc_tieu)
            .order_by(desc(ChiTietTietKiem.ngay_tao))
        )
    ).all()
    return rows


@router.post(
    "/{ma_muc_tieu}/nap-rut",
    response_model=ChiTietTietKiemRead,
    status_code=status.HTTP_201_CREATED,
)
async def nap_rut_tiet_kiem(
    ma_muc_tieu: str, payload: ChiTietTietKiemCreate, db: DbSession, user: CurrentUser
):
    mt = await db.scalar(
        select(MucTieuTietKiem).where(
            MucTieuTietKiem.ma_muc_tieu == ma_muc_tieu,
            MucTieuTietKiem.ma_nguoi_dung == user.ma_nguoi_dung,
        )
    )
    if not mt:
        raise HTTPException(status_code=404, detail="Không tìm thấy mục tiêu tiết kiệm")

    vi = await db.scalar(
        select(TaiKhoanNganHang).where(
            TaiKhoanNganHang.ma_vi == payload.ma_vi,
            TaiKhoanNganHang.ma_nguoi_dung == user.ma_nguoi_dung,
        )
    )
    if not vi:
        raise HTTPException(status_code=404, detail="Không tìm thấy ví")

    if payload.so_tien > 0 and vi.so_du < payload.so_tien:
        raise HTTPException(status_code=400, detail="Số dư ví không đủ để nạp")
    if payload.so_tien < 0 and mt.so_tien_hien_tai + payload.so_tien < 0:
        raise HTTPException(status_code=400, detail="Số tiền rút vượt quá số tiền hiện có")

    vi.so_du = vi.so_du - payload.so_tien
    mt.so_tien_hien_tai = mt.so_tien_hien_tai + payload.so_tien
    if mt.so_tien_hien_tai >= mt.so_tien_muc_tieu:
        mt.trang_thai = TrangThaiMucTieu.HOANTHANH
    elif mt.trang_thai == TrangThaiMucTieu.HOANTHANH:
        mt.trang_thai = TrangThaiMucTieu.DANGTHUCHIEN

    ct = ChiTietTietKiem(
        ma_vi=vi.ma_vi,
        ma_muc_tieu=mt.ma_muc_tieu,
        so_tien=payload.so_tien,
        ghi_chu=payload.ghi_chu,
    )
    db.add(ct)
    await db.commit()
    await db.refresh(ct)
    return ct
