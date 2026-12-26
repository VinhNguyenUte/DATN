"""Điều phối: ngữ cảnh người dùng -> LLM trích xuất -> kiểm tra -> (tự lưu | bản nháp)."""
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai import giao_dich_parser as parser
from app.ai.llm.base import LLMClient
from app.core.config import get_settings
from app.core.exceptions import AppError, NotFoundError
from app.core.timeutils import now_vn
from app.models import DanhMuc, TaiKhoanNganHang
from app.models.enums import TrangThaiDanhMuc
from app.schemas.ai import KetQuaNhapNhanh, LyDoXacNhan, NhapNhanhRequest, OcrHoaDonRequest
from app.schemas.giao_dich import ChiTietGiaoDichCreate, GiaoDichCreate, GiaoDichRead
from app.services import giao_dich_service

log = logging.getLogger(__name__)
settings = get_settings()


async def _tai_ngu_canh(session: AsyncSession, ma_nguoi_dung: str) -> parser.NguCanh:
    dms = (await session.scalars(
        select(DanhMuc).where(DanhMuc.ma_nguoi_dung == ma_nguoi_dung, DanhMuc.trang_thai != TrangThaiDanhMuc.TUCHOI).order_by(DanhMuc.ten)
    )).all()
    vis = (await session.scalars(
        select(TaiKhoanNganHang).where(TaiKhoanNganHang.ma_nguoi_dung == ma_nguoi_dung).order_by(TaiKhoanNganHang.ngay_tao)
    )).all()
    return parser.NguCanh(
        now=now_vn(),
        danh_mucs=[parser.DanhMucCtx(d.ma_danh_muc, d.ten, d.loai) for d in dms],
        vis=[parser.ViCtx(v.ma_vi, v.ten, v.tien_te) for v in vis],
    )


async def _xu_ly_ket_qua(
    factory: async_sessionmaker[AsyncSession],
    ma_nguoi_dung: str,
    kq_llm: parser.KetQuaLLM,
    ctx: parser.NguCanh,
    *,
    ma_vi_yeu_cau: str | None,
    tu_dong_luu: bool,
    ghi_chu_mac_dinh: str,
    tach_rieng_giao_dich: bool = False,
) -> KetQuaNhapNhanh:
    kq = parser.giai_quyet(kq_llm, ctx, ma_vi_yeu_cau=ma_vi_yeu_cau, nguong_xac_nhan=settings.AI_NGUONG_XAC_NHAN_SO_TIEN)

    if not kq.la_giao_dich:
        return KetQuaNhapNhanh(trang_thai="KHONG_PHAI_GIAO_DICH", thong_diep=kq.thong_diep)
    ket_qua = dict(thong_diep=kq.thong_diep, ly_do=kq.ly_do, ban_nhap=kq.ban_nhap)
    if not kq.ban_nhap:
        return KetQuaNhapNhanh(trang_thai="CAN_XAC_NHAN", **ket_qua)
    if not tu_dong_luu:
        return KetQuaNhapNhanh(trang_thai="XEM_TRUOC", **ket_qua)
    if not kq.co_the_tu_luu:
        return KetQuaNhapNhanh(trang_thai="CAN_XAC_NHAN", **ket_qua)

    try:
        async with factory() as s:
            da_luu = []
            for b in kq.ban_nhap:
                if tach_rieng_giao_dich and len(b.chi_tiets) > 1:
                    for c in b.chi_tiets:
                        note = f"{c.ten_mat_hang} ({b.ghi_chu})" if b.ghi_chu else c.ten_mat_hang
                        data = GiaoDichCreate(
                            ma_vi=b.ma_vi, ngay_giao_dich=b.ngay_giao_dich, ghi_chu=note[:200],
                            chi_tiets=[ChiTietGiaoDichCreate(ma_danh_muc=c.ma_danh_muc, ten_mat_hang=c.ten_mat_hang,
                                                             so_luong=c.so_luong, don_gia=c.don_gia)],
                        )
                        da_luu.append(await giao_dich_service.tao(s, ma_nguoi_dung, data, commit=False))
                else:
                    data = GiaoDichCreate(
                        ma_vi=b.ma_vi, ngay_giao_dich=b.ngay_giao_dich, ghi_chu=b.ghi_chu or ghi_chu_mac_dinh,
                        chi_tiets=[ChiTietGiaoDichCreate(ma_danh_muc=c.ma_danh_muc, ten_mat_hang=c.ten_mat_hang,
                                                         so_luong=c.so_luong, don_gia=c.don_gia) for c in b.chi_tiets],
                    )
                    da_luu.append(await giao_dich_service.tao(s, ma_nguoi_dung, data, commit=False))
            await s.commit()
            giao_dichs = [GiaoDichRead.model_validate(g) for g in da_luu]
    except AppError as exc:
        log.info("AI giao dịch: không tự lưu được (%s)", exc.code)
        ket_qua["ly_do"] = [*kq.ly_do, LyDoXacNhan(ma=exc.code, thong_diep=exc.message)]
        return KetQuaNhapNhanh(trang_thai="CAN_XAC_NHAN", **ket_qua)
    return KetQuaNhapNhanh(trang_thai="DA_LUU", giao_dichs=giao_dichs, **ket_qua)


async def nhap_nhanh(
    factory: async_sessionmaker[AsyncSession], llm: LLMClient, ma_nguoi_dung: str, req: NhapNhanhRequest
) -> KetQuaNhapNhanh:
    async with factory() as s:
        ctx = await _tai_ngu_canh(s, ma_nguoi_dung)
    if req.ma_vi and not any(v.ma == req.ma_vi for v in ctx.vis):
        raise NotFoundError("Không tìm thấy ví / tài khoản")

    kq_llm = await parser.trich_xuat(
        llm, parser.xay_messages(ctx, req.van_ban), ep_buoc_cong_cu=settings.LLM_TOOL_CHOICE_BAT_BUOC
    )
    return await _xu_ly_ket_qua(
        factory, ma_nguoi_dung, kq_llm, ctx,
        ma_vi_yeu_cau=req.ma_vi, tu_dong_luu=req.tu_dong_luu, ghi_chu_mac_dinh=req.van_ban[:200],
    )


async def ocr_hoa_don(
    factory: async_sessionmaker[AsyncSession], llm: LLMClient, ma_nguoi_dung: str, req: OcrHoaDonRequest
) -> KetQuaNhapNhanh:
    async with factory() as s:
        ctx = await _tai_ngu_canh(s, ma_nguoi_dung)
    if req.ma_vi and not any(v.ma == req.ma_vi for v in ctx.vis):
        raise NotFoundError("Không tìm thấy ví / tài khoản")

    kq_llm = await parser.trich_xuat(
        llm,
        parser.xay_messages_ocr(ctx, req.hinh_anh_base64, req.mime_type),
        ep_buoc_cong_cu=settings.LLM_TOOL_CHOICE_BAT_BUOC,
    )
    return await _xu_ly_ket_qua(
        factory, ma_nguoi_dung, kq_llm, ctx,
        ma_vi_yeu_cau=req.ma_vi, tu_dong_luu=req.tu_dong_luu, ghi_chu_mac_dinh="Quét OCR hóa đơn",
        tach_rieng_giao_dich=True,
    )
