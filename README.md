# SignGen Studio

GUI desktop gen **5 ảnh listing** từ **1 ảnh main** (theo spec `202612022316.txt`).
Mỗi ảnh main → đúng 5 ảnh (cá nhân hoá, size/space, chế tác, đời thường, quà tặng),
cùng một sản phẩm nhưng khác bối cảnh và góc máy.

## Tải bản chạy sẵn (.exe, không cần Python)
1. Vào mục **Releases** → tải `SignGenStudio.exe`.
2. Đặt file vào một thư mục riêng, double-click để chạy.
3. App tự tạo `settings.json` + thư mục `output` **ngay cạnh file exe**, nên cả thư mục
   copy sang máy khác vẫn giữ cài đặt.
4. Lần đầu Windows SmartScreen có thể hỏi → **More info** → **Run anyway**.

> Windows 10/11 64-bit. File ~17 MB, chạy độc lập, không cần cài Python.

## Chạy từ mã nguồn
```
py -3 -m pip install -r requirements.txt
py -3 app.py
```
hoặc double-click `run_gui.bat` (tự cài thư viện rồi mở app).

## Tự build lại EXE
Double-click `build_exe.bat` (cần Python + pip). Kết quả: `dist\SignGenStudio.exe`.

## Kiểm tra cập nhật

App tự hỏi GitHub Releases khoảng 1 giây sau khi mở. Nếu có bản mới hơn, một dải
vàng hiện ở thanh tiêu đề: `⬆ vX.Y.Z — tải về` (bấm để mở trang tải, ✕ để ẩn).
Mở ⚙ Cài đặt để xem phiên bản hiện tại và bấm **⬆ Kiểm tra cập nhật** thủ công.

Số phiên bản nằm trong `updater.py` (`APP_VERSION`) — mỗi lần phát hành nhớ tăng
số này, nếu không app cũ sẽ không biết có bản mới.

> Lưu ý: các bản **trước v4.0.0** không có đoạn code này nên không thể tự báo
> cập nhật. Người dùng bản cũ cần được nhắc qua release notes / README.

## 3 chế độ chạy
| Chế độ | Hành vi |
|---|---|
| **Tự động** | Gen liên tục hết 5 ảnh của từng SKU, không dừng. |
| **Thủ công** | Gen 1 ảnh → dừng chờ bạn xem, có ô nhập prompt sửa rồi gen lại. |
| **Pro** | Tự đọc **Tên / Chủ đề / Màu nhấn** từ ảnh main bằng model vision, rồi gen 5 ảnh theo prompt riêng của từng góc (theo spec PDF). Bấm Bắt đầu 1 lần là chạy **tất cả ảnh main** trong danh sách, mỗi ảnh tự đọc thông tin riêng. |

### Chế độ Pro
1. Thêm bao nhiêu ảnh main cũng được (mỗi ảnh 1 SKU, 1 tên, 1 chủ đề khác nhau) →
   bấm **▶ Bắt đầu** một lần.
   Tool chạy lần lượt từng ảnh, **tự đọc** Tên / Chủ đề / Màu nhấn từ chính ảnh đó
   (model vision trả JSON `{name, theme, accent}`) rồi gen luôn 5 ảnh — không cần
   bấm thêm bước nào. Log ghi `[Pro] (2/3) ảnh main SOPHIE` để biết đang ở đâu.
2. Mỗi ảnh có bộ Tên / Chủ đề / Màu nhấn **riêng**, **mới thêm luôn để trống**
   (không dính dữ liệu của ảnh trước). Mặc định các ô ở trạng thái **chỉ đọc**;
   tick **Cho sửa tay** ở card ẢNH MAIN nếu muốn sửa/ghi đè trước khi gen.
   Nếu đọc ảnh thất bại, tool tự mở khoá các ô để bạn nhập tay.
3. Tuỳ chọn: gắn **ảnh mẫu bố cục** cho từng ảnh (5 ô số dưới panel) — khi có ảnh mẫu,
   prompt tự ghép thêm đoạn preamble và gửi 2 ảnh theo đúng thứ tự [ảnh main, ảnh mẫu].
   **Chuột trái** = chọn/đổi ảnh · **✕ hoặc chuột phải** = xoá ô · **xoá hết** = bỏ tất cả.
4. Chạy song song (mặc định 3 request, đổi trong Cài đặt).
   Mỗi ảnh độc lập: ảnh lỗi không chặn ảnh khác. Prompt thật lưu ở
   `output/prompts_used/<SKU>_0X_pro.txt`, manifest ghi `mode: pro`.

5 prompt Pro (lifestyle / kích thước 6–24" / chất lượng / cách trưng bày / quà tặng)
nằm trong `pro_prompts.py`, placeholder `[NAME]`, `[THEME]`, `[ACCENT]`.
Nếu prompt còn placeholder sót lại, tool báo lỗi và **không** gọi API.

Cài đặt thêm cho Pro: **Model đọc ảnh** (mặc định `gemini-2.5-flash`) và
**Số request song song** (1–5).

Chuyển chế độ bằng nút gạt trên header, đổi được cả khi đang chạy (ảnh kế tiếp
sẽ theo chế độ mới).

## Cài đặt API
Bấm **⚙ Cài đặt**:
- **Nhà cung cấp**: `openai` (dùng Images *edits*) hoặc `gemini`.
- **Model**: chọn từ danh sách — mặc định `gpt-image-2.6-sunburst` (chi tiết cao),
  `gpt-image-2.6-flare` (nhanh), vẫn giữ `gpt-image-2.5-*` và `gpt-image-1`.
- **API key**: lưu trong `settings.json` (đã gitignore, không bao giờ ghi vào log).
- **Quality**: `high` | `medium` | `low`.
- **Upscale**: 1024 / 2048 / 3000 / 4096 px (Pillow LANCZOS).
- **Thư mục lưu**: mặc định `output/`.

Không nhập key trong app thì tool đọc `OPENAI_API_KEY` / `GEMINI_API_KEY` từ biến môi trường.

## Kết quả
```
output/
  <SKU>/
    1.png                      # ảnh main gốc, đã upscale (giữ đúng tỉ lệ)
    2.png                      # 5 góc, chỉ giữ ảnh đã upscale
    3.png
    4.png
    5.png
    6.png
    manifest.json
  prompts_used/<SKU>_01.txt    # prompt thật đã gửi
```
Đúng **6 ảnh PNG tên `1.png` → `6.png` nằm chung 1 thư mục `<SKU>/`** —
`1.png` là ảnh main, `2.png`–`6.png` lần lượt là 5 góc. Không lưu ảnh raw của
API, không nén thành `.zip`. File cũ theo tên trước đây (`00_main.png`,
`01_personalization.png`, `*_raw.png`, `<SKU>.zip`...) sẽ tự bị xoá khi ảnh
đó được gen lại.

SKU = tên file ảnh main không có extension (`OLIVIA-001.jpg` → `OLIVIA-001`).
Tên trên biển mặc định lấy từ phần đầu của tên file (`Olivia`) và sửa được trong sidebar.

## Ghi chú kỹ thuật
- Mọi request đều gửi **ảnh main gốc**, không bao giờ dùng output trước làm input (tránh drift).
- `n=1` mỗi request, vì 5 góc có brief khác nhau.
- Lỗi mạng / 429 / 5xx tự retry có backoff; lỗi 4xx (sai key, bị chặn) dừng ngay ảnh đó.
- Tham số `input_fidelity` / `background` / `moderation` tự bỏ nếu API không hỗ trợ.
- Chi phí ước tính hiển thị ở footer (bảng giá trong `api.py → COST_USD`).

## Bên thứ 3 (relay tương thích chuẩn OpenAI)

Dùng được cả key bán lại qua relay, ví dụ `api.xah.io`:

⚙ Cài đặt → **Nhà cung cấp** = `thirdparty`
- **Model**: `haiphu95pdp/gpt-image-2` (gõ được model khác nếu relay có)
- **Base URL bên thứ 3**: `https://api.xah.io` (đã điền sẵn, đổi được)
- **Kiểu gọi**:
  - `auto` (khuyến nghị) — thử `POST /v1/images/edits` trước (giữ chi tiết sản phẩm);
    relay trả 400/404/405 thì tự chuyển `POST /v1/images/generations`.
  - `edits` — chỉ gọi multipart edits (ảnh tham chiếu đi qua `image[]`).
  - `chat` — `/v1/chat/completions` với ảnh main dạng `image_url` data-URI; dùng cho
    nhóm Gemini-image / Nano Banana trên relay (nhóm này thường không có route edits).
  - `generations` — chỉ JSON prompt, **không gửi ảnh main**.
- **Gửi kèm ảnh main**: chỉ có tác dụng ở kiểu `generations`, gửi ảnh dạng
  `data:image/png;base64,...` trong field `image`. Bật nếu relay hỗ trợ (nhiều relay không),
  tắt thì ảnh gen ra sẽ lệch sản phẩm.

Nếu relay báo lỗi param lạ, app tự gửi lại với body tối thiểu
`{model, prompt, n, size}` giống đúng curl mẫu.

## fal.ai (FLUX 3.1 Fast Edit)

Dùng key lấy ở https://fal.ai/dashboard → **Keys** (dạng `key-id:secret`):

⚙ Cài đặt → **Nhà cung cấp** = `fal`
- **API key**: dán key fal (app gửi header `Authorization: Key <key>`).
- **Model**: `blackforestlabs/flux-3.1/fast/edit-image` (mặc định, gõ được model fal khác).
- **Upscale (px)** quyết định tier tính phí của fal: `1024` → `1k`
  ($0.015/ảnh), `2048` → `2k` ($0.04/ảnh), `3000`/`4096` → `4k` ($0.11/ảnh).
  Ảnh luôn xuất 1:1, PNG; ảnh main gửi kèm dạng data-URI (model nhận tới 10 ảnh
  tham chiếu nên chế độ Pro gửi được cả ảnh mẫu bố cục).
- **Model đọc ảnh (Pro)**: fal đọc ảnh qua `openrouter/router/vision`
  (mặc định `google/gemini-3.1-flash-lite`; đổi được trong combobox).
- App submit lên `https://queue.fal.run/<model>`, chờ tới `COMPLETED` rồi tải
  ảnh từ URL kết quả. Key sai → báo `fal từ chối API key (HTTP 401/403)`;
  hết credits → `HẾT CREDITS fal (HTTP 402)`.
- Nút **Kiểm tra API** gọi `GET https://api.fal.ai/v1/models` (không tốn tiền).

## Cho người khác test
1. Tải `SignGenStudio.exe` từ **Releases**, đặt vào 1 thư mục riêng, mở app.
2. Tải `settings.example.json` về, **đổi tên thành `settings.json`**, đặt cạnh file exe
   → app mở lên đã sẵn provider `gemini` + model `gemini-nano-banana-3` + quality high.
3. Mở ⚙ Cài đặt, **dán API key Gemini của bạn** (aistudio.google.com/apikey, miễn phí)
   → Lưu. Nếu ô Model/đọc ảnh thiếu model gì, bấm **⟳ Lấy model từ API key**.
4. Thêm 1 ảnh main → chọn chế độ **Pro** → bấm **▶ Bắt đầu** (tool tự đọc ảnh rồi gen 5 ảnh).

> File `settings.json` chứa key KHÔNG được commit/push lên GitHub — repo chỉ có
> `settings.example.json` (không chứa key). Ai có key riêng của họ.

## Chọn model: chỉ cần nhập API key
Trong ⚙ Cài đặt, sau khi dán key, bấm **⟳ Lấy model từ API key**:
- Tool gọi `/v1beta/models` (Gemini) hoặc `/v1/models` (OpenAI/relay), **không tốn tiền**.
- Ô **Model** được điền toàn bộ model tạo ảnh của tài khoản đó (mới nhất lên đầu,
  nano-banana ưu tiên trước).
- Ô **Model đọc ảnh (Pro)** được điền các model chữ/vision (mới nhất lên đầu).

Không cần gõ tay tên model, và khi nhà cung cấp đổi tên/khai tử model thì chỉ bấm lại nút này.

Danh sách gợi ý sẵn (đã kiểm tra bằng key thật):
`gemini-nano-banana-3` · `gemini-nano-banana-2.1` · `nano-banana-pro-preview` ·
`gemini-3.1-flash-image` · `gemini-3-pro-image` · `gemini-3.1-flash-lite-image` ·
`gemini-2.5-flash-image` — model đọc ảnh: `gemini-3.8-flash`, `gemini-flash-latest`…

> `gemini-2.5-flash` đã bị Google khoá với tài khoản mới → mặc định đọc ảnh dùng
> `gemini-3.8-flash`.

## Cấu trúc
```
app.py      # GUI tkinter
api.py      # gọi OpenAI Images edits / Gemini, retry, cost
prompts.py  # MASTER_PROMPT + 5 angle + repair prompts
core.py     # ảnh main, upscale, manifest, thumbnail
```

## Chưa có (so với spec đầy đủ)
- QA tự động bằng vision model (bước kiểm tra sai tên/sai size).
- CLI `signgen run/resume/qa/cost` và `--mock`.
- Chạy song song nhiều SKU cùng lúc (hiện tuần tự từng ảnh main — an toàn cho rate limit tier thấp).
