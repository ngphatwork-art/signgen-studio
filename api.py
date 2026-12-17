# -*- coding: utf-8 -*-
"""Gọi API gen ảnh: OpenAI Images (edits) hoặc Google Gemini."""
import base64
import json
import os
import re
import time

import requests


class ApiError(Exception):
    pass


RETRIES = 4
TIMEOUT = 240

# Google trả 429 kèm "check your plan and billing details" khi model KHÔNG có
# quota trong gói đang dùng (điển hình: key miễn phí gọi model tạo ảnh). Thử
# lại bao nhiêu lần cũng vô ích, nên nhận diện để dừng ngay và báo đúng bệnh.
_QUOTA_HINTS = ("exceeded your current quota", "resource_exhausted",
                "quota exceeded", "billing details")


def _is_quota_error(body):
    low = (body or "").lower()
    return any(h in low for h in _QUOTA_HINTS)


def _retry_delay(body, default=None):
    """Google trả về retryDelay: "37s" — đọc ra số giây (None nếu không có)."""
    m = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body or "")
    if not m:
        return default
    try:
        return min(120.0, float(m.group(1)))
    except ValueError:
        return default


def explain_429(body):
    """Câu giải thích ngắn gọn cho 429, dùng chung cho log và hộp thoại."""
    if _is_quota_error(body):
        return (
            "HẾT QUOTA (HTTP 429) — model này không có hạn mức trong gói đang "
            "dùng.\n"
            "Gói MIỄN PHÍ của Google không kèm model tạo ảnh (Nano Banana / "
            "gemini-*-image): key free vẫn ĐỌC ảnh được bằng model chữ, nhưng "
            "gọi gen ảnh luôn trả 429.\n"
            "Cách chạy tiếp: (1) bật billing cho key này trong Google AI Studio "
            "rồi trả tiền theo ảnh (~$0.03–0.13/ảnh), hoặc (2) dùng relay trả "
            "phí ở Cài đặt, hoặc (3) nếu là hạn mức theo phút thì chờ vài phút "
            "rồi thử lại.")
    return ("HTTP 429 — bị giới hạn tần suất (quá nhiều request/phút). "
            "Chờ vài phút hoặc giảm 'Số request song song' trong Cài đặt.")

# Giá ước lượng gpt-image / token output $30/1M → quy đổi gần đúng USD/ảnh 1024.
# Bảng chỉ để hiển thị chi phí dự kiến ở footer; manifest ghi usage token thật.
COST_USD = {"high": 0.25, "medium": 0.10, "low": 0.04,
            "xhigh": 0.40, "max": 0.55}

DEFAULT_TP_BASE = "https://api.xah.io"
DEFAULT_TP_MODEL = "haiphu95pdp/gpt-image-2"

# fal.ai (queue API): key dạng "Key <FAL_KEY>", submit -> poll -> lấy kết quả
FAL_BASE = "https://queue.fal.run"
FAL_API = "https://api.fal.ai"
DEFAULT_FAL_MODEL = "blackforestlabs/flux-3.1/fast/edit-image"
# Model đọc ảnh (Pro) trên fal: openrouter/router/vision, chọn LLM vision
FAL_VISION_MODEL = "openrouter/router/vision"
FAL_READ_LLMS = ["google/gemini-3.1-flash-lite", "google/gemini-2.5-flash",
                 "google/gemini-2.5-flash-lite", "openai/gpt-4o",
                 "openai/gpt-4.1", "qwen/qwen3-vl-32b-instruct",
                 "x-ai/grok-4-fast"]
# Giá fal (USD/ảnh, 2026) cho flux-3.1 fast edit-image theo tier resolution
FAL_COST_USD = {"1k": 0.015, "2k": 0.04, "4k": 0.11}

# Kiểu gọi thực tế của request gần nhất: "edits" | "generations" | "gemini"
LAST_MODE = ""




def _post(url, *, headers=None, json_body=None, files=None, data=None):
    """POST có backoff cho lỗi mạng / 5xx; 429 xử lý riêng; 4xx khác raise luôn."""
    last_error = "không rõ"
    for attempt in range(RETRIES + 1):
        try:
            resp = requests.post(url, headers=headers, json=json_body,
                                 files=files, data=data, timeout=TIMEOUT)
            if resp.status_code in (429, 500, 502, 503, 504):
                body = resp.text[:500]
                # Hết credits / hết quota thì retry cũng vô ích -> dừng ngay.
                if ("insufficient_quota" in body
                        or "credit_balance_exhausted" in body):
                    raise ApiError("HẾT CREDITS: " + body)
                if resp.status_code == 429:
                    # 429 vì model không có quota trong gói (key free + model
                    # tạo ảnh): chờ mấy chục giây cũng không hết -> báo luôn.
                    if _is_quota_error(body) and _retry_delay(body) is None:
                        raise ApiError(explain_429(body))
                    delay = _retry_delay(body, 2 ** attempt * 2)
                    last_error = explain_429(body)
                    time.sleep(min(90.0, delay))
                    continue
                last_error = f"HTTP {resp.status_code}: {resp.text[:300]}"
            elif resp.status_code >= 400:
                body = resp.text[:500]
                if resp.status_code in (401, 403):
                    raise ApiError(
                        f"HTTP {resp.status_code} - key bị từ chối hoặc thiếu quyền: "
                        f"{body}")
                # Lỗi do request (sai key, sai model, nội dung bị chặn...) thì không thử lại.
                raise ApiError(f"HTTP {resp.status_code}: {body}")
            else:
                return resp.json()
        except requests.RequestException as exc:
            last_error = str(exc)
        time.sleep(min(30, 2 ** attempt * 2))
    raise ApiError(f"Hết số lần thử lại: {last_error}")


def _gemini_base(settings):
    return (settings.get("base_url") or "").rstrip("/") or "https://generativelanguage.googleapis.com"


def _openai_base(settings):
    return (settings.get("base_url") or "").rstrip("/") or "https://api.openai.com"


def _gemini_generate(png_bytes, prompt, settings):
    base = _gemini_base(settings)
    url = f"{base}/v1beta/models/{settings['model']}:generateContent"
    body = {
        "contents": [{"parts": [
            {"text": prompt},
            {"inline_data": {"mime_type": "image/png",
                             "data": base64.b64encode(png_bytes).decode()}},
        ]}],
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }
    headers = {"x-goog-api-key": settings["api_key"],
               "Content-Type": "application/json"}
    # Relay (không phải Google) mới cần Bearer. Gửi Bearer cho Google sẽ bị 401.
    if "generativelanguage.googleapis.com" not in base:
        headers["Authorization"] = f"Bearer {settings['api_key']}"
    data = _post(url, headers=headers, json_body=body)
    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"]), 0.0
    raise ApiError("Gemini không trả về ảnh: " + json.dumps(data, ensure_ascii=False)[:400])


def _openai_edits(png_bytes, prompt, settings, quality, optional=True):
    url = f"{_openai_base(settings)}/v1/images/edits"
    files = [("image[]", ("main.png", png_bytes, "image/png"))]
    form = {"model": settings["model"], "prompt": prompt, "n": "1",
            "size": "1024x1024", "quality": quality, "output_format": "png"}
    if optional:
        # Tham số giúp giữ chi tiết sản phẩm; tự bỏ nếu API cũ không nhận.
        form.update({"input_fidelity": "high", "background": "opaque",
                     "moderation": "auto"})
    if settings["model"].startswith("gpt-image-2"):
        # Dòng 2.x: điều khiển mức "suy nghĩ" trước khi vẽ (không tính thêm phí).
        form["complexity"] = "high"
    try:
        data = _post(url, headers={"Authorization": f"Bearer {settings['api_key']}"},
                     files=files, data=form)
    except ApiError as exc:
        msg = str(exc)
        if optional and ("HTTP 400" in msg) and ("unknown" in msg.lower() or "unsupported" in msg.lower()):
            return _openai_edits(png_bytes, prompt, settings, quality, optional=False)
        raise
    item = (data.get("data") or [{}])[0]
    if not item.get("b64_json"):
        raise ApiError("OpenAI không trả về ảnh: " + json.dumps(data, ensure_ascii=False)[:400])
    return base64.b64decode(item["b64_json"]), COST_USD.get(quality, 0.0)


def _openai_generations(png_bytes, prompt, settings, quality):
    """POST /v1/images/generations (JSON) - dùng cho relay chỉ hỗ trợ generations."""
    url = f"{_openai_base(settings)}/v1/images/generations"
    headers = {"Authorization": f"Bearer {settings['api_key']}",
               "Content-Type": "application/json"}
    body = {"model": settings["model"], "prompt": prompt, "n": 1,
            "size": "1024x1024", "quality": quality, "output_format": "png"}
    if settings.get("tp_send_ref"):
        # Tuỳ chọn: một số relay nhận ảnh tham chiếu qua field image (data URL).
        body["image"] = ["data:image/png;base64,"
                         + base64.b64encode(png_bytes).decode()]
    try:
        data = _post(url, headers=headers, json_body=body)
    except ApiError as exc:
        # Relay tối giản có thể không nhận quality/output_format/image -> gửi lại tối thiểu.
        msg = str(exc)
        if "400" in msg and any(t in msg.lower() for t in ("unknown", "unsupported", "invalid",
                                                           "extra", "not allowed")):
            minimal = {"model": settings["model"], "prompt": prompt, "n": 1,
                       "size": "1024x1024"}
            data = _post(url, headers=headers, json_body=minimal)
        else:
            raise
    item = (data.get("data") or [{}])[0]
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"]), 0.0
    if item.get("url"):
        resp = requests.get(item["url"], timeout=TIMEOUT)
        resp.raise_for_status()
        return resp.content, 0.0
    raise ApiError("API không trả về ảnh: " + json.dumps(data, ensure_ascii=False)[:400])


def _thirdparty_generate(png_bytes, prompt, settings, quality):
    """Bên thứ 3: tự thử edits (giữ sản phẩm) rồi fallback generations."""
    global LAST_MODE
    conf = dict(settings)
    conf["base_url"] = (settings.get("tp_base_url") or DEFAULT_TP_BASE).rstrip("/")
    conf["model"] = settings.get("model") or DEFAULT_TP_MODEL
    mode = settings.get("tp_mode") or "auto"

    if mode == "generations":
        LAST_MODE = "generations"
        return _openai_generations(png_bytes, prompt, conf, quality)
    if mode == "chat":
        LAST_MODE = "chat"
        return _openai_chat_image(png_bytes, prompt, conf, quality)

    try:
        out = _openai_edits(png_bytes, prompt, conf, quality)
        LAST_MODE = "edits"
        return out
    except ApiError as exc:
        msg = str(exc)
        fallback = any(t in msg for t in ("404", "405", "400", "unsupported",
                                          "not found", "Not Found", "does not exist"))
        if mode == "auto" and fallback:
            LAST_MODE = "generations"
            return _openai_generations(png_bytes, prompt, conf, quality)
        raise


def gemini_multi(images, prompt, settings):
    """Gọi Gemini với NHIỀU ảnh đầu vào (chế độ Pro: [ảnh main, ảnh mẫu]).
    Trả (png_bytes, text) - png_bytes có thể None nếu model chỉ trả chữ."""
    base = _gemini_base(settings)
    url = f"{base}/v1beta/models/{settings['model']}:generateContent"
    parts = [{"inline_data": {"mime_type": "image/png",
                              "data": base64.b64encode(img).decode()}}
             for img in images]
    parts.append({"text": prompt})
    body = {"contents": [{"parts": parts}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]}}
    headers = {"x-goog-api-key": settings["api_key"],
               "Content-Type": "application/json"}
    if "generativelanguage.googleapis.com" not in base:
        headers["Authorization"] = f"Bearer {settings['api_key']}"
    data = _post(url, headers=headers, json_body=body)

    png = None
    texts = []
    for cand in data.get("candidates", []):
        for part in cand.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data") and png is None:
                png = base64.b64decode(inline["data"])
            if part.get("text"):
                texts.append(part["text"])
    text = "\n".join(texts)
    if png is None and not text:
        raise ApiError("Model không trả ảnh lẫn chữ: "
                       + json.dumps(data, ensure_ascii=False)[:400])
    return png, text


def gemini_read(png_bytes, prompt, settings, model=None):
    """Gọi model đọc ảnh (vision) và trả text."""
    conf = dict(settings, model=(model or settings.get("read_model")
                                 or settings["model"]))
    base = _gemini_base(conf)
    url = f"{base}/v1beta/models/{conf['model']}:generateContent"
    body = {"contents": [{"parts": [
        {"inline_data": {"mime_type": "image/png",
                         "data": base64.b64encode(png_bytes).decode()}},
        {"text": prompt},
    ]}], "generationConfig": {"responseModalities": ["TEXT"]}}
    headers = {"x-goog-api-key": conf["api_key"],
               "Content-Type": "application/json"}
    if "generativelanguage.googleapis.com" not in base:
        headers["Authorization"] = f"Bearer {conf['api_key']}"
    data = _post(url, headers=headers, json_body=body)
    texts = [part.get("text", "")
             for cand in data.get("candidates", [])
             for part in cand.get("content", {}).get("parts", [])]
    out = "\n".join(t for t in texts if t).strip()
    if not out:
        raise ApiError("Model đọc ảnh không trả text: "
                       + json.dumps(data, ensure_ascii=False)[:300])
    return out


def _model_sort_key(name):
    """Xếp model mới nhất lên đầu: -latest trước, rồi theo số version giảm dần."""
    import re as _re
    latest = 0 if "latest" in name else 1
    nums = [int(x) for x in _re.findall(r"\d+", name)][:2]
    while len(nums) < 2:
        nums.append(0)
    return (latest, -nums[0], -nums[1], name)


def list_models(settings):
    """Lấy danh sách model từ API key hiện tại (không tốn tiền).
    Trả (image_models, text_models)."""
    provider = settings.get("provider")
    key = settings.get("api_key", "")

    if provider == "fal":
        # fal không có endpoint liệt kê model công khai -> trả danh sách gợi ý.
        return [DEFAULT_FAL_MODEL], list(FAL_READ_LLMS)

    if provider == "gemini":
        base = (settings.get("gem_base_url") or "").rstrip("/") \
            or "https://generativelanguage.googleapis.com"
        headers = {"x-goog-api-key": key}
        if "generativelanguage.googleapis.com" not in base:
            headers["Authorization"] = f"Bearer {key}"
        try:
            resp = requests.get(f"{base}/v1beta/models", headers=headers,
                                timeout=40)
        except requests.RequestException as exc:
            raise ApiError(f"Không kết nối được: {exc}") from exc
        if resp.status_code != 200:
            raise ApiError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        names = []
        for item in resp.json().get("models", []):
            name = item.get("name", "").replace("models/", "")
            methods = item.get("supportedGenerationMethods") or []
            if name and "generateContent" in methods:
                names.append(name)
        images = [n for n in names if "image" in n or "banana" in n]
        skip = ("embedding", "tts", "veo", "lyria", "robotics", "computer-use",
                "transcribe", "gemma", "antigravity", "deep-research", "omni")
        texts = []
        for n in names:
            if n in images:
                continue
            if not (n.startswith("gemini") and ("flash" in n or "pro" in n)):
                continue
            if any(x in n for x in skip):
                continue
            texts.append(n)
        texts.sort(key=_model_sort_key)
        images.sort(key=lambda n: (0 if "banana" in n else 1,) + _model_sort_key(n))
        return images, texts

    # OpenAI / relay: /v1/models
    url = f"{_openai_base(settings)}/v1/models"
    try:
        resp = requests.get(url, headers={"Authorization": f"Bearer {key}"},
                            timeout=40)
    except requests.RequestException as exc:
        raise ApiError(f"Không kết nối được: {exc}") from exc
    if resp.status_code != 200:
        raise ApiError(f"HTTP {resp.status_code}: {resp.text[:300]}")
    ids = [m.get("id") for m in resp.json().get("data", []) if m.get("id")]
    images = [i for i in ids if "image" in i.lower()]
    return sorted(images), sorted(i for i in ids if i not in images)


def probe(settings):
    """Dò endpoint (không tốn tiền): xem route nào tồn tại.
    Trả về dict {path: status_code hoặc lỗi}. 401/403 = route có nhưng key sai;
    404/405 = không có route; 400/422 = có route nhưng thiếu tham số."""
    result = {}
    if settings.get("provider") == "fal":
        try:
            r = requests.get(f"{FAL_API}/v1/models",
                             headers={"Authorization":
                                      f"Key {settings.get('api_key', '')}"},
                             params={"limit": 1}, timeout=30)
            result["api.fal.ai/v1/models"] = r.status_code
        except requests.RequestException as exc:
            result["api.fal.ai/v1/models"] = str(exc)
        return result

    if settings.get("provider") == "gemini":
        base = (settings.get("gem_base_url") or "").rstrip("/") \
            or "https://generativelanguage.googleapis.com"
        headers = {"x-goog-api-key": settings.get("api_key", "")}
        if "generativelanguage.googleapis.com" not in base:
            headers["Authorization"] = f"Bearer {settings.get('api_key', '')}"
        try:
            r = requests.get(f"{base}/v1beta/models", headers=headers, timeout=30)
            result["/v1beta/models"] = r.status_code
        except requests.RequestException as exc:
            result["/v1beta/models"] = str(exc)
        return result

    conf = dict(settings)
    if settings.get("provider") == "thirdparty":
        conf["base_url"] = settings.get("tp_base_url") or DEFAULT_TP_BASE
    base = _openai_base(conf)
    auth = {"Authorization": f"Bearer {settings.get('api_key', '')}"}
    result = {}

    try:
        r = requests.get(f"{base}/v1/models", headers=auth, timeout=30)
        result["/v1/models"] = r.status_code
    except requests.RequestException as exc:
        result["/v1/models"] = str(exc)

    for path in ("/v1/images/edits", "/v1/images/generations"):
        try:
            r = requests.post(f"{base}{path}", headers={**auth,
                              "Content-Type": "application/json"}, json={}, timeout=30)
            result[path] = r.status_code
        except requests.RequestException as exc:
            result[path] = str(exc)
    return result


def supports_edits(probe_result):
    status = probe_result.get("/v1/images/edits")
    return isinstance(status, int) and status not in (404, 405, 501)


def _bytes_from_url(url):
    if url.startswith("data:"):
        header, _, b64 = url.partition(",")
        if "base64" in header:
            return base64.b64decode(b64)
    resp = requests.get(url, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.content


def _openai_chat_image(png_bytes, prompt, settings, quality):
    """Gen/nhận ảnh qua /v1/chat/completions (dùng cho model Gemini-image/Nano
    Banana trên relay - nhóm này thường không có route images/edits)."""
    url = f"{_openai_base(settings)}/v1/chat/completions"
    body = {
        "model": settings["model"],
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {
                "url": "data:image/png;base64," + base64.b64encode(png_bytes).decode()}},
        ]}],
    }
    data = _post(url, headers={"Authorization": f"Bearer {settings['api_key']}",
                               "Content-Type": "application/json"}, json_body=body)
    msg = ((data.get("choices") or [{}])[0].get("message") or {})

    for img in msg.get("images") or []:
        candidate = img.get("image_url", {}).get("url") if isinstance(img, dict) else None
        if candidate:
            return _bytes_from_url(candidate), 0.0

    content = msg.get("content") or ""
    if not isinstance(content, str):
        content = json.dumps(content, ensure_ascii=False)
    match = re.search(r"data:image/[\w+.-]+;base64,([A-Za-z0-9+/=\s]+)", content)
    if match:
        return base64.b64decode(re.sub(r"\s+", "", match.group(1))), 0.0
    match = re.search(r"https?://[^\s)\"'<>]+?\.(?:png|jpe?g|webp)[^\s)\"'<>]*", content)
    if match:
        return _bytes_from_url(match.group(0)), 0.0
    raise ApiError("Chat API không trả về ảnh: "
                   + content[:300] + " | " + json.dumps(data, ensure_ascii=False)[:200])


def _fal_headers(api_key):
    return {"Authorization": f"Key {api_key}", "Content-Type": "application/json"}


def _fal_resolution(settings):
    """Upscale (px) trong Cài đặt -> tier của fal: 1k / 2k / 4k."""
    try:
        px = int(settings.get("upscale") or 2048)
    except (TypeError, ValueError):
        px = 2048
    if px <= 1536:
        return "1k"
    if px <= 2560:
        return "2k"
    return "4k"


def _fal_http(method, url, api_key, body=None, timeout=60):
    """Gọi fal REST: trả JSON, lỗi -> ApiError với thông báo dễ hiểu."""
    try:
        if method == "POST":
            resp = requests.post(url, headers=_fal_headers(api_key), json=body,
                                 timeout=timeout)
        else:
            resp = requests.get(url, headers={"Authorization": f"Key {api_key}"},
                                timeout=timeout)
    except requests.RequestException as exc:
        raise ApiError(f"Không kết nối được fal: {exc}") from exc
    if resp.status_code in (401, 403):
        raise ApiError(f"fal từ chối API key (HTTP {resp.status_code}): "
                       f"{resp.text[:300]}")
    if resp.status_code == 402:
        raise ApiError("HẾT CREDITS fal (HTTP 402): " + resp.text[:300])
    if resp.status_code >= 400:
        raise ApiError(f"fal HTTP {resp.status_code}: {resp.text[:400]}")
    try:
        return resp.json()
    except ValueError as exc:
        raise ApiError("fal trả về không phải JSON: " + resp.text[:200]) from exc


def _fal_run(model, body, api_key, timeout=TIMEOUT):
    """Submit lên queue fal, chờ tới COMPLETED, trả JSON kết quả cuối."""
    model = (model or DEFAULT_FAL_MODEL).strip().strip("/")
    submit = _fal_http("POST", f"{FAL_BASE}/{model}", api_key, body, timeout=90)
    req_id = submit.get("request_id") or ""
    status_url = submit.get("status_url")
    response_url = submit.get("response_url")
    if not status_url and req_id:
        status_url = f"{FAL_BASE}/{model}/requests/{req_id}/status"
    if not response_url and req_id:
        response_url = f"{FAL_BASE}/{model}/requests/{req_id}"
    if not status_url or not response_url:
        raise ApiError("fal không trả về status_url/response_url: "
                       + json.dumps(submit, ensure_ascii=False)[:300])
    deadline = time.time() + timeout
    delay = 1.0
    while True:
        if time.time() > deadline:
            raise ApiError(f"fal quá thời gian chờ ({timeout}s) — "
                           f"request {req_id}")
        time.sleep(delay)
        st = _fal_http("GET", status_url, api_key)
        status = (st.get("status") or "").upper()
        if status == "COMPLETED":
            break
        if status in ("FAILED", "ERROR", "CANCELLED"):
            raise ApiError("fal báo lỗi: "
                           + json.dumps(st, ensure_ascii=False)[:300])
        delay = min(3.0, delay + 0.5)
    return _fal_http("GET", response_url, api_key)


def _fal_edit(images, prompt, settings):
    """Gen ảnh bằng fal (mặc định blackforestlabs/flux-3.1/fast/edit-image).

    images: list bytes PNG (1 ảnh cho Auto/Thủ công, [main, mẫu] cho Pro).
    Trả (png_bytes, cost_usd). Ảnh gửi dạng data URI (model nhận tối đa 10).
    """
    global LAST_MODE
    key = (settings.get("api_key") or "").strip()
    if not key:
        raise ApiError("Chưa có fal API key. Bấm ⚙ Cài đặt để nhập key.")
    model = (settings.get("model") or DEFAULT_FAL_MODEL).strip()
    res = _fal_resolution(settings)
    body = {
        "prompt": prompt,
        "image_urls": ["data:image/png;base64,"
                       + base64.b64encode(img).decode() for img in images],
        "aspect_ratio": "1:1",
        "resolution": res,
        "output_format": "png",
        "safety_tolerance": 2,
    }
    LAST_MODE = "fal"
    data = _fal_run(model, body, key)
    imgs = data.get("images") or []
    if not imgs or not imgs[0].get("url"):
        raise ApiError("fal không trả về ảnh: "
                       + json.dumps(data, ensure_ascii=False)[:400])
    png = _bytes_from_url(imgs[0]["url"])
    return png, FAL_COST_USD.get(res, 0.0)


def _fal_read(png_bytes, prompt, settings):
    """Đọc ảnh -> text bằng VLM trên fal (openrouter/router/vision)."""
    key = (settings.get("api_key") or "").strip()
    model = (settings.get("read_model") or "").strip()
    if "/" not in model:
        model = FAL_READ_LLMS[0]
    body = {
        "prompt": prompt,
        "image_urls": ["data:image/png;base64,"
                       + base64.b64encode(png_bytes).decode()],
        "model": model,
    }
    data = _fal_run(FAL_VISION_MODEL, body, key, timeout=180)
    out = (data.get("output") or "").strip()
    if not out:
        raise ApiError("fal VLM không trả text: "
                       + json.dumps(data, ensure_ascii=False)[:300])
    return out


def read_image(png_bytes, prompt, settings, model=None):
    """Đọc ảnh -> text. Gemini dùng gemini_read; fal dùng VLM trên fal."""
    if settings.get("provider") == "fal":
        return _fal_read(png_bytes, prompt, settings)
    return gemini_read(png_bytes, prompt, settings, model)


def edit_multi(images, prompt, settings):
    """Nhiều ảnh đầu vào (Pro: [ảnh main, ảnh mẫu]). Trả (png_bytes, text)."""
    if settings.get("provider") == "fal":
        png, _cost = _fal_edit(images, prompt, settings)
        return png, ""
    return gemini_multi(images, prompt, settings)


def generate(png_bytes, prompt, settings, quality="high"):
    """Trả về (png_bytes, cost_usd)."""
    if not settings.get("api_key"):
        raise ApiError("Chưa có API key. Bấm Cài đặt API để nhập key.")
    provider = settings["provider"]
    if provider == "fal":
        return _fal_edit([png_bytes], prompt, settings)
    if provider == "thirdparty":
        return _thirdparty_generate(png_bytes, prompt, settings, quality)
    if provider == "openai":
        return _openai_edits(png_bytes, prompt, settings, quality)
    # gemini (Google chính thức hoặc relay qua đường /v1beta)
    conf = dict(settings)
    conf["base_url"] = settings.get("gem_base_url") or settings.get("base_url") or ""
    global LAST_MODE
    LAST_MODE = "gemini"
    return _gemini_generate(png_bytes, prompt, conf)


def available_key():
    """Key lấy từ biến môi trường nếu người dùng không nhập trong app."""
    return (os.environ.get("OPENAI_API_KEY") or os.environ.get("GEMINI_API_KEY")
            or os.environ.get("FAL_KEY") or "").strip()
