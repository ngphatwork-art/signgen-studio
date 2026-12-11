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

# Giá ước lượng gpt-image / token output $30/1M → quy đổi gần đúng USD/ảnh 1024.
# Bảng chỉ để hiển thị chi phí dự kiến ở footer; manifest ghi usage token thật.
COST_USD = {"high": 0.25, "medium": 0.10, "low": 0.04,
            "xhigh": 0.40, "max": 0.55}

DEFAULT_TP_BASE = "https://api.xah.io"
DEFAULT_TP_MODEL = "haiphu95pdp/gpt-image-2"

# Kiểu gọi thực tế của request gần nhất: "edits" | "generations" | "gemini"
LAST_MODE = ""




def _post(url, *, headers=None, json_body=None, files=None, data=None):
    """POST có backoff cho lỗi mạng / 429 / 5xx; 4xx khác thì raise luôn."""
    last_error = "không rõ"
    for attempt in range(RETRIES + 1):
        try:
            resp = requests.post(url, headers=headers, json=json_body,
                                 files=files, data=data, timeout=TIMEOUT)
            if resp.status_code in (429, 500, 502, 503, 504):
                body = resp.text[:500]
                # Hết credits / hết quota thì retry cũng vô ích -> dừng ngay.
                if "insufficient_quota" in body or "credit_balance_exhausted" in body:
                    raise ApiError("HẾT CREDITS: " + body)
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


def generate(png_bytes, prompt, settings, quality="high"):
    """Trả về (png_bytes, cost_usd)."""
    if not settings.get("api_key"):
        raise ApiError("Chưa có API key. Bấm Cài đặt API để nhập key.")
    provider = settings["provider"]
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
    return (os.environ.get("OPENAI_API_KEY") or os.environ.get("GEMINI_API_KEY") or "").strip()
