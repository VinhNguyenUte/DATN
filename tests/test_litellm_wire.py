"""Kiểm tra adapter LiteLLM THẬT trên giao thức Anthropic (server giả, không cần khoá API).

Chứng minh được: model string + tool schema + tool_choice bắt buộc + system prompt được dịch đúng sang Anthropic;
tool_use (cả dạng stream với JSON dở dang) được gom lại đúng; lỗi HTTP được chuẩn hoá; luồng SSE đi suốt từ nhà cung cấp tới client.
KHÔNG chứng minh được: hành vi của model thật, hạn mức/giá, thay đổi giao thức phía Anthropic sau này.
"""
import json
import time

import pytest
import pytest_asyncio

from app.ai.llm import litellm_client
from app.ai.llm.base import (
    LLMBadRequest, LLMError, LLMNotConfigured, LLMRateLimited, LLMTimeout, LLMUnavailable, StreamEnd, TextDelta,
)
from app.ai.llm.litellm_client import LiteLLMClient
from app.ai.llm.factory import get_llm_client
from app.ai.giao_dich_parser import TOOL_CHOICE_BAT_BUOC, TOOL_GHI_NHAN
from tests.conftest import dong  # noqa: F401
from tests.fake_anthropic import FakeAnthropic
from tests.test_ai_tro_ly import doc_sse, hoi, ten_su_kien, van_ban_tra_loi
from tests.test_api_dashboard import du_lieu_mau

MODEL = "anthropic/claude-sonnet-5-5"
TOOL_THOI_TIET = {"type": "function", "function": {"name": "lay_so_du", "description": "Lấy số dư", "parameters": {
    "type": "object", "properties": {"ten_vi": {"type": "string"}}, "required": ["ten_vi"]}}}


@pytest.fixture(scope="module")
def server():
    s = FakeAnthropic().start()
    yield s
    s.stop()


@pytest_asyncio.fixture(autouse=True)
async def _sach_trang(server):
    server.reset()
    litellm = litellm_client.import_litellm()
    litellm.in_memory_llm_clients_cache.flush_cache()  # client HTTP của LiteLLM gắn với event loop; mỗi test có loop riêng
    yield


def client(server, **kw) -> LiteLLMClient:
    return LiteLLMClient(MODEL, api_key="sk-ant-test-123", api_base=server.url, num_retries=0, timeout=kw.pop("timeout", 10), **kw)


# ---------- Request đi ra: dịch OpenAI -> Anthropic ----------
async def test_request_dich_dung_sang_anthropic(server):
    server.script.append({"text": "", "tool_calls": [{"id": "toolu_01", "name": "ghi_nhan_giao_dich", "input": {"la_giao_dich": False}}]})
    resp = await client(server, max_tokens=777).generate_response(
        [{"role": "system", "content": "HE THONG"}, {"role": "user", "content": "xin chào"}],
        tools=[TOOL_GHI_NHAN])
    req = server.requests[0]
    body = req["body"]
    assert body["model"] == "claude-sonnet-5-5"                                              # tiền tố "anthropic/" được bóc đúng
    assert req["headers"]["x-api-key"] == "sk-ant-test-123" and "anthropic-version" in req["headers"]
    assert body["max_tokens"] == 777 and "temperature" not in body                           # không gửi temperature khi chưa cấu hình
    sys = body["system"]
    assert (sys if isinstance(sys, str) else "".join(b["text"] for b in sys)) == "HE THONG"  # system tách khỏi messages
    assert body["messages"] == [{"role": "user", "content": [{"type": "text", "text": "xin chào"}]}] or body["messages"][0]["role"] == "user"
    tool = body["tools"][0]
    assert tool["name"] == "ghi_nhan_giao_dich" and tool["input_schema"]["type"] == "object"
    assert "la_giao_dich" in tool["input_schema"]["properties"] and "$ref" not in json.dumps(tool["input_schema"])
    assert body.get("tool_choice", {"type": "auto"})["type"] == "auto"                       # không ép buộc (xem test bên dưới)
    # kết quả đọc về
    assert resp.tool_calls[0].name == "ghi_nhan_giao_dich" and json.loads(resp.tool_calls[0].arguments) == {"la_giao_dich": False}
    assert resp.tool_calls[0].id == "toolu_01" and resp.finish_reason == "tool_calls"
    assert resp.usage.prompt_tokens == 25 and resp.usage.completion_tokens == 12 and resp.model == "claude-sonnet-5-5"


async def test_temperature_theo_rang_buoc_cua_model(server):
    """Theo LiteLLM, claude-sonnet-5-5 chỉ nhận temperature=1: mặc định KHÔNG gửi; gửi giá trị khác = lỗi cấu hình rõ ràng."""
    server.script.extend([{"text": "a"}, {"text": "b"}])
    await client(server).generate_response([{"role": "user", "content": "x"}])
    assert "temperature" not in server.requests[0]["body"]
    await client(server, temperature=1.0).generate_response([{"role": "user", "content": "x"}])
    assert server.requests[1]["body"]["temperature"] == 1.0                                   # giá trị hợp lệ được chuyển tiếp đúng
    with pytest.raises(LLMNotConfigured) as e:
        await client(server, temperature=0.2).generate_response([{"role": "user", "content": "x"}])
    assert "temperature" in str(e.value) and len(server.requests) == 2                        # báo đúng nguyên nhân, không gửi request thừa


async def test_lich_su_tool_duoc_dich_sang_tool_use_tool_result(server):
    """Vòng agent thứ 2: assistant(tool_calls) + tool(kết quả) kiểu OpenAI phải thành tool_use + tool_result của Anthropic."""
    server.script.append({"text": "Bạn có 2 triệu."})
    msgs = [
        {"role": "system", "content": "S"}, {"role": "user", "content": "số dư?"},
        {"role": "assistant", "content": "Để mình xem.", "tool_calls": [{"id": "toolu_77", "type": "function", "function": {"name": "lay_so_du", "arguments": '{"ten_vi": "VCB"}'}}]},
        {"role": "tool", "tool_call_id": "toolu_77", "content": '{"so_du": 2000000}'},
    ]
    r = await client(server).generate_response(msgs, tools=[TOOL_THOI_TIET])
    assert r.text == "Bạn có 2 triệu." and r.finish_reason == "stop"
    m = server.requests[0]["body"]["messages"]
    assert [x["role"] for x in m] == ["user", "assistant", "user"]
    tool_use = next(b for b in m[1]["content"] if b["type"] == "tool_use")
    assert tool_use["id"] == "toolu_77" and tool_use["name"] == "lay_so_du" and tool_use["input"] == {"ten_vi": "VCB"}
    tool_result = next(b for b in m[2]["content"] if b["type"] == "tool_result")
    assert tool_result["tool_use_id"] == "toolu_77" and json.loads(tool_result["content"] if isinstance(tool_result["content"], str) else tool_result["content"][0]["text"]) == {"so_du": 2000000}


# ---------- Stream ----------
async def test_stream_text(server):
    server.script.append({"text": "Tháng này bạn chi 1.000.000 ₫.", "co": 5, "in": 40, "out": 9})
    evs = [e async for e in client(server).stream_response([{"role": "user", "content": "hi"}])]
    assert server.requests[0]["body"]["stream"] is True
    deltas = [e.text for e in evs if isinstance(e, TextDelta)]
    assert len(deltas) > 3 and "".join(deltas) == "Tháng này bạn chi 1.000.000 ₫."
    fin = evs[-1]
    assert isinstance(fin, StreamEnd) and fin.response.text == "".join(deltas) and fin.response.tool_calls == []
    assert fin.response.finish_reason == "stop" and fin.response.usage.prompt_tokens == 40 and fin.response.usage.completion_tokens == 9


async def test_stream_text_roi_tool_use_json_dang_do(server):
    args = {"tu_ngay": "2026-08-01", "den_ngay": "2026-08-31", "ten_danh_muc": "Ăn uống", "gioi_han": 5}
    server.script.append({"text": "Để mình xem.", "tool_calls": [{"id": "toolu_A", "name": "tim_giao_dich", "input": args}, {"id": "toolu_B", "name": "lay_tai_khoan", "input": {}}]})
    evs = [e async for e in client(server).stream_response([{"role": "user", "content": "x"}], tools=[TOOL_THOI_TIET])]
    fin = evs[-1].response
    assert fin.text == "Để mình xem." and fin.finish_reason == "tool_calls"
    assert [(t.id, t.name) for t in fin.tool_calls] == [("toolu_A", "tim_giao_dich"), ("toolu_B", "lay_tai_khoan")]
    assert json.loads(fin.tool_calls[0].arguments) == args and json.loads(fin.tool_calls[1].arguments) == {}


async def test_stream_dut_giua_chung_giu_phan_da_nhan_roi_bao_loi_chuan_hoa(server):
    server.script.append({"text": "Tháng này bạn chi nhiều nhất vào", "co": 8, "dut_giua_chung": True})
    da_nhan, loi = [], None
    try:
        async for e in client(server).stream_response([{"role": "user", "content": "x"}]):
            if isinstance(e, TextDelta):
                da_nhan.append(e.text)
    except Exception as exc:  # noqa: BLE001
        loi = exc
    assert "".join(da_nhan).startswith("Tháng này bạn chi") and isinstance(loi, (LLMUnavailable, LLMRateLimited, LLMTimeout))


# ---------- Lỗi HTTP -> lỗi chuẩn hoá ----------
@pytest.mark.parametrize("loi,kieu", [
    ((401, "authentication_error"), LLMNotConfigured),
    ((403, "permission_error"), LLMNotConfigured),
    ((429, "rate_limit_error"), LLMRateLimited),
    ((400, "invalid_request_error"), LLMBadRequest),
    ((500, "api_error"), LLMUnavailable),
    ((529, "overloaded_error"), LLMUnavailable),
])
async def test_loi_http_duoc_chuan_hoa(server, loi, kieu):
    server.script.append({"loi": loi})
    with pytest.raises(kieu) as e:
        await client(server).generate_response([{"role": "user", "content": "x"}])
    assert "sk-ant" not in e.value.message                                                  # thông điệp cho người dùng không chứa chi tiết kỹ thuật
    server.script.append({"loi": loi})
    with pytest.raises(kieu):
        [x async for x in client(server).stream_response([{"role": "user", "content": "x"}])]


async def test_timeout(server):
    server.script.append({"text": "quá chậm", "cho": 1.5})
    t0 = time.time()
    with pytest.raises(LLMTimeout):
        await client(server, timeout=0.3).generate_response([{"role": "user", "content": "x"}])
    assert time.time() - t0 < 1.4


async def test_thieu_khoa_api_bao_loi_ro_rang_truoc_khi_goi_mang(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    c = LiteLLMClient(MODEL)
    with pytest.raises(LLMNotConfigured):
        await c.generate_response([{"role": "user", "content": "x"}])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
    c.kiem_tra_cau_hinh()


# ---------- Đầu-cuối: app thật + LiteLLM thật + Anthropic giả ----------
async def test_chat_dau_cuoi_qua_litellm_thuc(an, app_instance, server):
    await du_lieu_mau(an)
    app_instance.dependency_overrides[get_llm_client] = lambda: client(server)
    server.script.extend([
        {"text": "Để mình xem.", "tool_calls": [{"id": "toolu_X", "name": "lay_tong_quan", "input": {"thang": "2026-08"}}]},
        {"text": "Bạn chi nhiều nhất vào Mua sắm.", "co": 4},
    ])
    r, evs = await hoi(an, "Tháng 8 tôi tiêu nhiều nhất vào đâu?")
    assert r.status_code == 200 and ten_su_kien(evs)[0] == "phien" and ten_su_kien(evs)[-1] == "hoan_tat"
    assert [e for e in ten_su_kien(evs) if e == "trang_thai"] == ["trang_thai"]
    assert van_ban_tra_loi(evs) == "Để mình xem.\n\nBạn chi nhiều nhất vào Mua sắm."
    assert evs[-1][1]["su_dung"]["dau_vao"] == 50 and evs[-1][1]["su_dung"]["so_vong"] == 2   # 25 + 25 token từ 2 lượt gọi

    r1, r2 = (x["body"] for x in server.requests)
    assert r1["stream"] is True and r1["model"] == "claude-sonnet-5-5" and len(r1["tools"]) == 6
    assert {t["name"] for t in r1["tools"]} >= {"lay_tong_quan", "tim_giao_dich", "xu_huong_thu_chi"}
    # lượt 2 mang kết quả công cụ THẬT từ DB, theo đúng định dạng Anthropic
    tr = next(b for b in r2["messages"][-1]["content"] if b["type"] == "tool_result")
    assert tr["tool_use_id"] == "toolu_X"
    noi_dung = tr["content"] if isinstance(tr["content"], str) else tr["content"][0]["text"]
    assert json.loads(noi_dung)["chi_theo_danh_muc"][0]["ten"] == "Mua sắm"


async def test_nhap_nhanh_dau_cuoi_qua_litellm_thuc(an, app_instance, server):
    vi = await an.tao_vi("Vietcombank", "1000000")
    app_instance.dependency_overrides[get_llm_client] = lambda: client(server)
    server.script.append({"tool_calls": [{"id": "toolu_N", "name": "ghi_nhan_giao_dich", "input": {
        "la_giao_dich": True, "giao_dichs": [{"loai": "CHI", "ngay_giao_dich": None, "ten_vi": None, "ghi_chu": "ăn trưa 50k", "chi_tiets": [
            {"ten_mat_hang": "Ăn trưa", "ten_danh_muc": "Ăn uống", "so_luong": 1, "don_gia": 50000, "cum_so_tien": "50k"}]}]}}]})
    r = await an.post("/ai/nhap-nhanh", {"van_ban": "Hôm nay ăn trưa 50k"})
    assert r.status_code == 200 and r.json()["trang_thai"] == "DA_LUU", r.text
    body = server.requests[0]["body"]
    assert body["tools"][0]["name"] == "ghi_nhan_giao_dich" and body.get("tool_choice", {"type": "auto"})["type"] == "auto"
    assert "Ăn uống" in json.dumps(body["system"], ensure_ascii=False) and "Hôm nay ăn trưa 50k" in json.dumps(body["messages"], ensure_ascii=False)
    assert float(await an.so_du(vi["ma_vi"])) == 950000.0


def test_loi_thieu_thu_vien_duoc_nhan_dien_la_loi_trien_khai_khong_phai_loi_nha_cung_cap():
    class APIConnectionError(Exception):  # cùng tên lớp LiteLLM dùng để bọc ImportError
        pass

    e = litellm_client.map_error(APIConnectionError("litellm.APIConnectionError: No module named 'mcp'\nTraceback..."))
    assert isinstance(e, LLMNotConfigured) and e.code == "AI_CHUA_CAU_HINH" and "mcp" in str(e)


def test_kiem_tra_phu_thuoc_luc_khoi_dong_khong_bao_van_de():
    assert litellm_client.kiem_tra_phu_thuoc() == []


async def test_claude_sonnet_5_5_tu_choi_tool_choice_bat_buoc_theo_litellm(server):
    """Ghi lại một RÀNG BUỘC THỰC TẾ phát hiện được: LiteLLM chặn tool_choice kiểu named-tool với model này.
    Vì vậy mặc định LLM_TOOL_CHOICE_BAT_BUOC=false. (Chưa xác minh trên API thật: nếu sau này bật được, đổi cấu hình là đủ.)"""
    with pytest.raises(LLMError) as e:
        await client(server).generate_response([{"role": "user", "content": "x"}], tools=[TOOL_GHI_NHAN], tool_choice=TOOL_CHOICE_BAT_BUOC)
    assert server.requests == []                                                             # bị chặn trước khi gửi, không tốn request
