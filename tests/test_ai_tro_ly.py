import asyncio
import json

import pytest
from sqlalchemy import select

from app.ai import agent
from app.ai.llm.base import LLMNotConfigured, LLMUnavailable
from app.ai.tools import ToolContext
from app.core.config import get_settings
from app.models import LichSuTuongTacAI, NguoiDung
from app.schemas.ai import TroLyChatRequest
from app.services import tro_ly_service
from tests.fakes import DutGiuaChung, ScriptedLLM, goi_tool, nhieu_tool, van_ban
from tests.test_api_dashboard import du_lieu_mau

CHAT = "/ai/tro-ly/chat"


def doc_sse(text: str) -> list[tuple[str, dict]]:
    ra = []
    for khoi in text.split("\n\n"):
        if not khoi.strip() or khoi.startswith(":"):
            continue
        dong = khoi.split("\n")
        ra.append((next(d[7:] for d in dong if d.startswith("event: ")), json.loads(next(d[6:] for d in dong if d.startswith("data: ")))))
    return ra


def ten_su_kien(evs):
    return [e for e, _ in evs]


def van_ban_tra_loi(evs) -> str:
    return "".join(d["delta"] for e, d in evs if e == "noi_dung")


async def hoi(nguoi, noi_dung, ma_phien=None):
    r = await nguoi.post(CHAT, {"noi_dung": noi_dung, **({"ma_phien": ma_phien} if ma_phien else {})})
    return r, (doc_sse(r.text) if r.status_code == 200 else None)


async def tin_nhan_db(session_factory, ma_phien):
    async with session_factory() as s:
        rows = (await s.scalars(select(LichSuTuongTacAI).where(LichSuTuongTacAI.ma_phien == ma_phien).order_by(LichSuTuongTacAI.ngay_tao))).all()
        return [(r.nguoi_gui.value, r.noi_dung) for r in rows]


# =============== Vòng agent (không qua HTTP) ===============
async def chay_agent(llm, session_factory, nguoi, toi_da_vong=6, messages=None):
    ctx = ToolContext(session_factory, nguoi.user["ma_nguoi_dung"])
    return [ev async for ev in agent.chay_agent(llm, messages or [{"role": "user", "content": "hỏi"}], ctx, toi_da_vong=toi_da_vong)]


async def test_agent_goi_cong_cu_roi_tra_loi(an, session_factory):
    await du_lieu_mau(an)
    llm = ScriptedLLM(goi_tool("lay_tong_quan", {"thang": "2026-08"}, text="Để mình kiểm tra nhé."), "Bạn chi nhiều nhất vào Mua sắm.")
    evs = await chay_agent(llm, session_factory, an)
    assert [type(e).__name__ for e in evs if not isinstance(e, agent.NoiDung)] == ["DangTraCuu", "HoanTat"]
    hoan_tat = evs[-1]
    assert hoan_tat.text == "Để mình kiểm tra nhé.\n\nBạn chi nhiều nhất vào Mua sắm." and hoan_tat.so_vong == 2
    assert hoan_tat.usage.prompt_tokens == 20 and hoan_tat.usage.completion_tokens == 10
    # vòng 2 nhận đúng chuỗi: assistant(tool_calls) rồi tool(kết quả JSON thật)
    m = llm.calls[1]["messages"]
    assert m[-2]["role"] == "assistant" and m[-2]["tool_calls"][0]["function"]["name"] == "lay_tong_quan"
    assert m[-1]["role"] == "tool" and m[-1]["tool_call_id"] == "call_1"
    assert json.loads(m[-1]["content"])["chi_theo_danh_muc"][0]["ten"] == "Mua sắm"
    assert llm.calls[0]["tools"] and {t["function"]["name"] for t in llm.calls[0]["tools"]} >= {"lay_tong_quan", "tim_giao_dich"}


async def test_agent_nhieu_cong_cu_mot_vong_va_tu_sua_khi_goi_sai(an, session_factory):
    await du_lieu_mau(an)
    llm = ScriptedLLM(
        nhieu_tool(("lay_tai_khoan", {}), ("lay_ngan_sach", {})),
        goi_tool("tim_giao_dich", {"tu_ngay": "2026-08-10", "den_ngay": "2026-08-01"}),      # model gọi sai
        goi_tool("tim_giao_dich", {"tu_ngay": "2026-08-01", "den_ngay": "2026-08-31", "loai": "CHI", "sap_xep": "so_tien_giam_dan", "gioi_han": 1}),
        "Khoản lớn nhất là 500.000 ₫.")
    evs = await chay_agent(llm, session_factory, an)
    assert sum(isinstance(e, agent.DangTraCuu) for e in evs) == 4 and evs[-1].so_vong == 4
    loi = json.loads(llm.calls[2]["messages"][-1]["content"])
    assert "không hợp lệ" in loi["loi"]                                                       # lỗi được trả ngược cho model
    assert json.loads(llm.calls[3]["messages"][-1]["content"])["giao_dichs"][0]["tong_tien"] == 500000
    assert [m["tool_call_id"] for m in llm.calls[1]["messages"] if m["role"] == "tool"] == ["call_1", "call_2"]


async def test_agent_cong_cu_la_khong_lam_sap_luong(an, session_factory):
    llm = ScriptedLLM(goi_tool("xoa_tat_ca_giao_dich", {}), "Xin lỗi, mình không có chức năng đó.")
    evs = await chay_agent(llm, session_factory, an)
    assert "không tồn tại" in json.loads(llm.calls[1]["messages"][-1]["content"])["loi"] and isinstance(evs[-1], agent.HoanTat)


async def test_agent_het_luot_cong_cu_thi_ep_tra_loi(an, session_factory):
    llm = ScriptedLLM(goi_tool("lay_tai_khoan", {}), goi_tool("lay_tai_khoan", {}, id="c2"), "Tạm tổng hợp từ dữ liệu đã có.")
    evs = await chay_agent(llm, session_factory, an, toi_da_vong=2)
    assert evs[-1].text == "Tạm tổng hợp từ dữ liệu đã có." and evs[-1].so_vong == 3
    assert "KHÔNG gọi thêm công cụ" in llm.calls[2]["messages"][-1]["content"]                # vòng cuối có chỉ thị ngừng tra cứu


async def test_agent_model_van_doi_cong_cu_o_vong_cuoi_thi_ket_thuc_an_toan(an, session_factory):
    llm = ScriptedLLM(goi_tool("lay_tai_khoan", {}), goi_tool("lay_tai_khoan", {}, id="c2"))
    evs = await chay_agent(llm, session_factory, an, toi_da_vong=1)
    assert isinstance(evs[-1], agent.HoanTat) and "chưa tra cứu đủ" in evs[-1].text
    assert sum(isinstance(e, agent.DangTraCuu) for e in evs) == 1                              # lần đòi thứ 2 KHÔNG được thực thi


# =============== API chat (SSE) ===============
async def test_chat_stream_day_du_va_luu_lich_su(an, session_factory, llm):
    await du_lieu_mau(an)
    llm.script.extend([goi_tool("lay_tong_quan", {"thang": "2026-08"}, text="Để mình xem. "), "Bạn tiêu nhiều nhất vào Mua sắm (500.000 ₫, 50%)."])
    r, evs = await hoi(an, "Tháng 8 tôi tiêu nhiều nhất vào khoản gì?")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    assert "no-cache" in r.headers["cache-control"] and r.headers["x-accel-buffering"] == "no"

    ten = ten_su_kien(evs)
    assert ten[0] == "phien" and ten[-1] == "hoan_tat" and "loi" not in ten
    assert ten.index("trang_thai") < len(ten) - 1 and ten.count("trang_thai") == 1
    tt = next(d for e, d in evs if e == "trang_thai")
    assert tt == {"buoc": "tra_cuu", "cong_cu": "lay_tong_quan", "mo_ta": "Đang tính tổng quan thu chi…"}
    assert ten.count("noi_dung") > 3                                                          # chữ về theo nhiều mảnh nhỏ
    tra_loi = van_ban_tra_loi(evs)
    assert tra_loi == "Để mình xem. \n\nBạn tiêu nhiều nhất vào Mua sắm (500.000 ₫, 50%)."          # đoạn mở đầu được tách đoạn khỏi câu trả lời

    phien, hoan_tat = evs[0][1], evs[-1][1]
    assert phien["phien_moi"] is True and hoan_tat["ma_phien"] == phien["ma_phien"] and hoan_tat["ma_tin_nhan"]
    assert hoan_tat["su_dung"]["so_vong"] == 2

    # DB: câu hỏi + câu trả lời ĐÚNG như người dùng thấy, đúng thứ tự; phiên có tiêu đề tự đặt
    assert await tin_nhan_db(session_factory, phien["ma_phien"]) == [("NGUOIDUNG", "Tháng 8 tôi tiêu nhiều nhất vào khoản gì?"), ("TROLYTHONGMINH", tra_loi)]
    ds = (await an.get("/ai/tro-ly/phien")).json()
    assert ds["tong"] == 1 and ds["items"][0]["tieu_de"] == "Tháng 8 tôi tiêu nhiều nhất vào khoản gì?"
    # LLM thấy system prompt có ngày hôm nay + tên người dùng, và câu hỏi
    he_thong = llm.calls[0]["messages"][0]["content"]
    assert "Nguyễn An" in he_thong and "VND" in he_thong and llm.calls[0]["messages"][-1] == {"role": "user", "content": "Tháng 8 tôi tiêu nhiều nhất vào khoản gì?"}


async def test_chat_tiep_tuc_phien_dua_lich_su_vao_ngu_canh(an, llm):
    llm.script.extend(["Chào An!", "Mình nhớ câu trước."])
    _, e1 = await hoi(an, "xin chào")
    ma_phien = e1[0][1]["ma_phien"]
    _, e2 = await hoi(an, "bạn nhớ không?", ma_phien)
    assert e2[0][1]["phien_moi"] is False and e2[0][1]["ma_phien"] == ma_phien
    vai_tro = [m["role"] for m in llm.calls[1]["messages"]]
    assert vai_tro == ["system", "user", "assistant", "user"]
    assert llm.calls[1]["messages"][2]["content"] == "Chào An!" and llm.calls[1]["messages"][3]["content"] == "bạn nhớ không?"
    assert len((await an.get(f"/ai/tro-ly/phien/{ma_phien}")).json()["tin_nhans"]) == 4


async def test_lich_su_duoc_cat_theo_so_tin_va_so_ky_tu(an, llm, monkeypatch):
    llm.script.extend(["a1", "a2", "a3", "a4"])
    _, e = await hoi(an, "q1")
    ma = e[0][1]["ma_phien"]
    for q in ("q2", "q3"):
        await hoi(an, q, ma)
    monkeypatch.setattr(get_settings(), "AI_HISTORY_MESSAGES", 3)                             # 6 tin cũ, chỉ giữ 3 gần nhất
    await hoi(an, "q4", ma)
    nd = [(m["role"], m["content"]) for m in llm.calls[3]["messages"][1:]]
    assert nd == [("user", "q3"), ("assistant", "a3"), ("user", "q4")]                       # 3 tin gần nhất là (a2,q3,a3) -> bỏ a2 vì không được mở đầu bằng assistant

    monkeypatch.setattr(get_settings(), "AI_HISTORY_MESSAGES", 20)
    monkeypatch.setattr(get_settings(), "AI_HISTORY_MAX_CHARS", 1000)
    llm.script.append("ok")
    await an.post(CHAT, {"noi_dung": "x" * 1500, "ma_phien": ma})
    llm.script.append("ok2")
    await hoi(an, "câu cuối", ma)
    assert [(m["role"], m["content"]) for m in llm.calls[-1]["messages"][1:]] == [("user", "câu cuối")]   # tin 1500 ký tự vượt ngân sách ký tự -> toàn bộ lịch sử cũ bị loại


async def test_phien_cua_nguoi_khac_hoac_khong_ton_tai_la_404_va_khong_goi_llm(an, binh, llm):
    llm.script.append("chào")
    _, e = await hoi(an, "xin chào")
    ma = e[0][1]["ma_phien"]
    for nguoi, ma_phien in ((binh, ma), (an, "00000000-0000-4000-8000-000000000000")):
        r = await nguoi.post(CHAT, {"noi_dung": "đọc trộm", "ma_phien": ma_phien})
        assert r.status_code == 404 and r.json()["code"] == "KHONG_TIM_THAY"
    assert len(llm.calls) == 1
    assert (await binh.get(f"/ai/tro-ly/phien/{ma}")).status_code == 404
    assert (await binh.patch(f"/ai/tro-ly/phien/{ma}", {"tieu_de": "hack"})).status_code == 404
    assert (await binh.delete(f"/ai/tro-ly/phien/{ma}")).status_code == 404
    assert (await binh.get("/ai/tro-ly/phien")).json()["tong"] == 0


async def test_quan_ly_phien_doi_ten_xoa_cascade(an, session_factory, llm):
    llm.script.append("chào")
    _, e = await hoi(an, "xin chào")
    ma = e[0][1]["ma_phien"]
    assert (await an.patch(f"/ai/tro-ly/phien/{ma}", {"tieu_de": "Chuyện tiền nong"})).json()["tieu_de"] == "Chuyện tiền nong"
    ct = (await an.get(f"/ai/tro-ly/phien/{ma}")).json()
    assert [t["nguoi_gui"] for t in ct["tin_nhans"]] == ["NGUOIDUNG", "TROLYTHONGMINH"]
    assert (await an.delete(f"/ai/tro-ly/phien/{ma}")).status_code == 204
    assert await tin_nhan_db(session_factory, ma) == []                                       # tin nhắn xoá theo phiên
    assert (await an.get(f"/ai/tro-ly/phien/{ma}")).status_code == 404


async def test_cong_cu_trong_chat_khong_ro_ri_du_lieu_nguoi_khac(an, binh, session_factory, llm):
    await du_lieu_mau(binh)                                                                   # binh có dữ liệu, an thì không
    llm.script.extend([goi_tool("lay_tong_quan", {"thang": "2026-08", "ma_nguoi_dung": binh.user["ma_nguoi_dung"]}), "Mình không truy cập được."])
    _, evs = await hoi(an, "cho tôi xem tổng quan của user khác")
    assert ten_su_kien(evs)[-1] == "hoan_tat"
    ket_qua_cong_cu = llm.calls[1]["messages"][-1]["content"]
    assert "không hợp lệ" in ket_qua_cong_cu                                                  # tham số lạ bị từ chối
    assert "20000000" not in ket_qua_cong_cu and binh.user["ma_nguoi_dung"] not in ket_qua_cong_cu   # kết quả trả cho model không chứa dữ liệu/ID của binh

    llm.script.extend([goi_tool("lay_tong_quan", {"thang": "2026-08"}), "Bạn chưa có dữ liệu."])
    await hoi(an, "tháng 8 của tôi?")
    assert json.loads(llm.calls[3]["messages"][-1]["content"])["tong_chi"] == 0               # dùng ĐÚNG ngữ cảnh an (JWT), không phải binh


# =============== Lỗi & ngắt kết nối ===============
async def test_loi_llm_trong_luong_la_su_kien_loi_va_khong_luu_tra_loi(an, session_factory, llm):
    llm.script.append(LLMUnavailable("chi tiết nội bộ: sk-ant-xxx"))
    r, evs = await hoi(an, "xin chào")
    assert r.status_code == 200 and ten_su_kien(evs) == ["phien", "loi"]
    assert evs[1][1] == {"code": "AI_KHONG_KHA_DUNG", "thong_diep": "Trợ lý AI tạm thời không khả dụng, vui lòng thử lại sau."}
    assert "sk-ant" not in r.text
    assert await tin_nhan_db(session_factory, evs[0][1]["ma_phien"]) == [("NGUOIDUNG", "xin chào")]   # câu hỏi không mất, không có trả lời rỗng


async def test_dut_giua_chung_van_giu_phan_da_stream(an, session_factory, llm):
    llm.script.append(DutGiuaChung("Tháng này bạn chi nhiều nhất vào", LLMUnavailable("đứt")))
    _, evs = await hoi(an, "tháng này tôi chi gì?")
    assert ten_su_kien(evs)[-1] == "loi" and van_ban_tra_loi(evs) == "Tháng này bạn chi nhiều nhất vào"
    assert await tin_nhan_db(session_factory, evs[0][1]["ma_phien"]) == [
        ("NGUOIDUNG", "tháng này tôi chi gì?"), ("TROLYTHONGMINH", "Tháng này bạn chi nhiều nhất vào")]


async def test_khach_ngat_ket_noi_giua_chung_van_luu_phan_dang_do(an, session_factory):
    """Mô phỏng app đóng giữa chừng: đóng generator sau vài sự kiện (Starlette làm đúng việc này khi khách ngắt)."""
    async with session_factory() as s:
        user = await s.scalar(select(NguoiDung).where(NguoiDung.email == an.email))
    llm = ScriptedLLM(van_ban("Đây là một câu trả lời khá dài để bị ngắt giữa chừng."), chunk_delay=0.01, chunk_size=5)
    luot = await tro_ly_service.chuan_bi_luot_chat(session_factory, user, TroLyChatRequest(noi_dung="kể đi"))
    gen = tro_ly_service.luong_chat(session_factory, llm, user, luot)
    nhan = [await gen.__anext__() for _ in range(4)]                                          # phien + 3 mảnh chữ
    await gen.aclose()                                                                        # <- khách rời đi
    da_thay = "".join(d["delta"] for e, d in doc_sse("".join(nhan)) if e == "noi_dung")
    assert da_thay and len(da_thay) < len("Đây là một câu trả lời khá dài để bị ngắt giữa chừng.")
    assert await tin_nhan_db(session_factory, luot.ma_phien) == [("NGUOIDUNG", "kể đi"), ("TROLYTHONGMINH", da_thay)]


async def test_heartbeat_giu_ket_noi_khi_llm_cham(an, llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "AI_STREAM_HEARTBEAT_SECONDS", 0.05)
    llm.chunk_delay, llm.chunk_size = 0.12, 6
    llm.script.append("Câu trả lời đến chậm từng chút một")
    r, evs = await hoi(an, "chậm thôi")
    assert ": ping" in r.text and ten_su_kien(evs)[-1] == "hoan_tat"
    assert van_ban_tra_loi(evs) == "Câu trả lời đến chậm từng chút một"                       # heartbeat không làm mất/đảo chữ


async def test_vuot_thoi_gian_toi_da_cho_ca_luot(an, session_factory, llm, monkeypatch):
    monkeypatch.setattr(get_settings(), "AI_STREAM_DEADLINE_SECONDS", 0.15)
    llm.chunk_delay, llm.chunk_size = 0.1, 3
    llm.script.append("x" * 300)
    _, evs = await hoi(an, "kể chuyện dài")
    assert ten_su_kien(evs)[-1] == "loi" and evs[-1][1]["code"] == "AI_HET_THOI_GIAN"
    nd = van_ban_tra_loi(evs)
    assert 0 < len(nd) < 300
    assert (await tin_nhan_db(session_factory, evs[0][1]["ma_phien"]))[-1] == ("TROLYTHONGMINH", nd)


async def test_chua_cau_hinh_llm_la_503_truoc_khi_mo_stream(an, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = await an.post(CHAT, {"noi_dung": "xin chào"})                                         # không có fixture llm -> dùng adapter thật, chưa có khoá
    assert r.status_code == 503 and r.json()["code"] == "AI_CHUA_CAU_HINH" and r.headers["content-type"].startswith("application/json")
    assert (await an.get("/ai/tro-ly/phien")).json()["tong"] == 0                              # không tạo phiên rác


async def test_validation_xac_thuc_va_gioi_han_tan_suat(client, an, llm, monkeypatch):
    for body in ({"noi_dung": ""}, {"noi_dung": "x" * 2001}, {"noi_dung": "a", "ma_phien": "abc"}, {"noi_dung": "a", "khac": 1}):
        assert (await an.post(CHAT, body)).status_code == 422
    assert (await client.post("/api/v1" + CHAT, json={"noi_dung": "a"})).status_code == 401
    assert llm.calls == []

    from app.ai.rate_limit import limiter

    limiter.reset()
    monkeypatch.setattr(get_settings(), "AI_GIOI_HAN_MOI_PHUT", 2)
    llm.script.extend(["1", "2"])
    assert [(await an.post(CHAT, {"noi_dung": "a"})).status_code for _ in range(3)] == [200, 200, 429]


# =============== Báo cáo phân tích (AIPhanTich) ===============
async def test_phan_tich_tao_luu_liet_ke_danh_dau_xoa(an, binh, llm):
    await du_lieu_mau(an)
    llm.script.extend([goi_tool("lay_tong_quan", {"thang": "2026-08"}), "Bạn chi nhiều nhất vào mua sắm; nên đặt ngân sách 300.000 ₫."])
    r = await an.post("/ai/phan-tich", {"loai": "DEXUATCHITIEU", "thang": "2026-08"})
    assert r.status_code == 201
    pt = r.json()
    assert pt["loai"] == "DEXUATCHITIEU" and "ngân sách" in pt["noi_dung"] and pt["duoc_ap_dung"] is False
    yeu_cau = llm.calls[0]["messages"][-1]["content"]
    assert "tháng 08/2026" in yeu_cau and "01/08/2026" in yeu_cau and "31/08/2026" in yeu_cau

    ds = (await an.get("/ai/phan-tich", params={"loai": "DEXUATCHITIEU"})).json()
    assert ds["tong"] == 1 and (await an.get("/ai/phan-tich", params={"loai": "KEHOACHTIETKIEM"})).json()["tong"] == 0
    assert (await binh.get("/ai/phan-tich")).json()["tong"] == 0
    assert (await binh.patch(f"/ai/phan-tich/{pt['ma_phan_tich']}", {"duoc_ap_dung": True})).status_code == 404
    assert (await an.patch(f"/ai/phan-tich/{pt['ma_phan_tich']}", {"duoc_ap_dung": True})).json()["duoc_ap_dung"] is True
    assert (await binh.delete(f"/ai/phan-tich/{pt['ma_phan_tich']}")).status_code == 404
    assert (await an.delete(f"/ai/phan-tich/{pt['ma_phan_tich']}")).status_code == 204
    assert (await an.get("/ai/phan-tich")).json()["tong"] == 0


async def test_phan_tich_loi_khong_luu_ban_rong(an, llm):
    llm.script.append(van_ban("   "))
    r = await an.post("/ai/phan-tich", {"loai": "PHANTICHHANHVI"})
    assert r.status_code == 502 and r.json()["code"] == "AI_PHAN_HOI_KHONG_HOP_LE"
    assert (await an.get("/ai/phan-tich")).json()["tong"] == 0
    assert (await an.post("/ai/phan-tich", {"loai": "KHONG_CO"})).status_code == 422
    assert (await an.post("/ai/phan-tich", {"loai": "PHANTICHHANHVI", "thang": "2026-13"})).status_code == 422
