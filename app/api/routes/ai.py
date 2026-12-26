from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import StreamingResponse

from app.ai.llm.base import LLMClient
from app.ai.llm.factory import get_llm_client
from app.api.deps import AiUser, CurrentUser, DbSession, MaPath, PhanTrang, SessionFactory
from app.models.enums import LoaiPhanTich
from app.schemas.ai import (
    AIPhanTichCapNhat, AIPhanTichRead, KetQuaNhapNhanh, NhapNhanhRequest, OcrHoaDonRequest, PhanTichYeuCau,
    PhienHoiThoaiCapNhat, PhienHoiThoaiChiTiet, PhienHoiThoaiRead, TroLyChatRequest,
)
from app.schemas.common import KetQuaPhanTrang
from app.services import ai_giao_dich_service, ai_phan_tich_service, tro_ly_service

router = APIRouter(prefix="/ai", tags=["AI"])

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",  # no-transform: proxy không được nén/gộp luồng
    "X-Accel-Buffering": "no",                  # nginx: tắt buffering, nếu không chữ sẽ bị gom lại rồi mới tới client
    "Connection": "keep-alive",
}


# ---------- (a) Nhập giao dịch bằng ngôn ngữ tự nhiên ----------
@router.post(
    "/nhap-nhanh", response_model=KetQuaNhapNhanh,
    summary="Nhập giao dịch bằng câu tự do (vd 'hôm nay ăn trưa 50k'): AI trích xuất -> tự lưu nếu chắc chắn, ngược lại trả bản nháp",
)
async def nhap_nhanh(req: NhapNhanhRequest, user: AiUser, factory: SessionFactory, llm: LLMClient = Depends(get_llm_client)):
    return await ai_giao_dich_service.nhap_nhanh(factory, llm, user.ma_nguoi_dung, req)


@router.post(
    "/ocr-hoa-don", response_model=KetQuaNhapNhanh,
    summary="Quét ảnh hóa đơn bằng AI OCR để trích xuất giao dịch (trả bản nháp để xác nhận)",
)
async def ocr_hoa_don(req: OcrHoaDonRequest, user: AiUser, factory: SessionFactory, llm: LLMClient = Depends(get_llm_client)):
    return await ai_giao_dich_service.ocr_hoa_don(factory, llm, user.ma_nguoi_dung, req)


# ---------- (b) Trợ lý tài chính: chat streaming (SSE) ----------
@router.post(
    "/tro-ly/chat", response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "SSE: phien → (trang_thai | noi_dung)* → hoan_tat | loi"}},
    summary="Chat với trợ lý tài chính, trả lời dạng stream (Server-Sent Events)",
)
async def chat(req: TroLyChatRequest, user: AiUser, factory: SessionFactory, llm: LLMClient = Depends(get_llm_client)):
    luot = await tro_ly_service.chuan_bi_luot_chat(factory, user, req)  # lỗi tại đây vẫn là HTTP status chuẩn
    return StreamingResponse(
        tro_ly_service.luong_chat(factory, llm, user, luot), media_type="text/event-stream; charset=utf-8", headers=SSE_HEADERS
    )


@router.get("/tro-ly/phien", response_model=KetQuaPhanTrang[PhienHoiThoaiRead], summary="Danh sách phiên hội thoại (mới nhất trước)")
async def ds_phien(p: PhanTrang, user: CurrentUser, db: DbSession):
    rows, tong = await tro_ly_service.danh_sach_phien(db, user.ma_nguoi_dung, p)
    return KetQuaPhanTrang[PhienHoiThoaiRead](items=[PhienHoiThoaiRead.model_validate(r) for r in rows], tong=tong, trang=p.trang, kich_thuoc=p.kich_thuoc)


@router.get("/tro-ly/phien/{ma_phien}", response_model=PhienHoiThoaiChiTiet, summary="Toàn bộ tin nhắn của một phiên")
async def chi_tiet_phien(ma_phien: MaPath, user: CurrentUser, db: DbSession):
    return await tro_ly_service.chi_tiet_phien(db, user.ma_nguoi_dung, ma_phien)


@router.patch("/tro-ly/phien/{ma_phien}", response_model=PhienHoiThoaiRead)
async def doi_ten_phien(ma_phien: MaPath, data: PhienHoiThoaiCapNhat, user: CurrentUser, db: DbSession):
    return await tro_ly_service.doi_ten_phien(db, user.ma_nguoi_dung, ma_phien, data.tieu_de)


@router.delete("/tro-ly/phien/{ma_phien}", status_code=204)
async def xoa_phien(ma_phien: MaPath, user: CurrentUser, db: DbSession):
    await tro_ly_service.xoa_phien(db, user.ma_nguoi_dung, ma_phien)
    return Response(status_code=204)


# ---------- Báo cáo phân tích AI (bảng AIPhanTich) ----------
@router.post("/phan-tich", response_model=AIPhanTichRead, status_code=201,
             summary="Tạo báo cáo AI (phân tích hành vi / đề xuất chi tiêu / kế hoạch tiết kiệm). Không stream, có thể mất vài giây")
async def tao_phan_tich(req: PhanTichYeuCau, user: AiUser, factory: SessionFactory, llm: LLMClient = Depends(get_llm_client)):
    return await ai_phan_tich_service.tao_phan_tich(factory, llm, user, req.loai, req.thang)


@router.get("/phan-tich", response_model=KetQuaPhanTrang[AIPhanTichRead])
async def ds_phan_tich(p: PhanTrang, user: CurrentUser, db: DbSession, loai: LoaiPhanTich | None = Query(None)):
    rows, tong = await ai_phan_tich_service.danh_sach(db, user.ma_nguoi_dung, loai, p)
    return KetQuaPhanTrang[AIPhanTichRead](items=[AIPhanTichRead.model_validate(r) for r in rows], tong=tong, trang=p.trang, kich_thuoc=p.kich_thuoc)


@router.patch("/phan-tich/{ma_phan_tich}", response_model=AIPhanTichRead, summary="Đánh dấu đã áp dụng gợi ý")
async def cap_nhat_phan_tich(ma_phan_tich: MaPath, data: AIPhanTichCapNhat, user: CurrentUser, db: DbSession):
    return await ai_phan_tich_service.danh_dau_ap_dung(db, user.ma_nguoi_dung, ma_phan_tich, data.duoc_ap_dung)


@router.delete("/phan-tich/{ma_phan_tich}", status_code=204)
async def xoa_phan_tich(ma_phan_tich: MaPath, user: CurrentUser, db: DbSession):
    await ai_phan_tich_service.xoa(db, user.ma_nguoi_dung, ma_phan_tich)
    return Response(status_code=204)
