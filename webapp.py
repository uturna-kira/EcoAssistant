"""Веб-панели EcoAssistant на stdlib http.server (только stdlib + модули проекта)."""
from __future__ import annotations

import csv
import hmac
import html
import hashlib
import logging
import re
import secrets
import threading
import uuid
from email.parser import BytesParser
from email.policy import default as EMAIL_POLICY
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from config import VERSION
import volunteers as vol
import selection

logger = logging.getLogger(__name__)

MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_BODY_BYTES = 8 * 1024 * 1024
IMAGE_TYPES = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp",
}
CSP = ("default-src 'none'; connect-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; "
       "script-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
PLACEHOLDER_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80">'
                   '<rect width="80" height="80" rx="14" fill="#e5f1e6"/>'
                   '<path d="M24 48c0-14 12-24 30-24 0 16-10 28-30 24Z" fill="#8bc34a"/>'
                   '<path d="M24 56c6-12 14-20 26-26" fill="none" stroke="#356b3e" stroke-width="3"/></svg>')
PLACEHOLDER_PHOTO = "data:image/svg+xml;charset=utf-8," + quote(PLACEHOLDER_SVG, safe="")


class FormError(ValueError):
    """Некорректная форма/тело POST."""


class RequestError(Exception):
    """HTTP-ошибка чтения запроса с кодом ответа."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


BASE_CSS = r"""
:root{--green:#2e7d32;--dark:#1f3d2b;--bg:#f4f8f4;--line:#d5e3d7;--muted:#60756a}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{font-size:16px}
body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#1d2b22;background:var(--bg);line-height:1.45}
header.top{background:linear-gradient(120deg,#1f5e3a,#3d8b55);color:#fff;padding:20px clamp(12px,4vw,36px)}
header.top h1{margin:0 0 4px;font-size:clamp(1.35rem,4vw,2rem)}
header.top p{margin:0;opacity:.92}
nav.links{margin-top:12px;display:flex;gap:8px;flex-wrap:wrap}
nav.links a{color:#fff;background:rgba(255,255,255,.16);padding:8px 12px;border-radius:999px;text-decoration:none}
nav.links a[aria-current=page]{background:rgba(255,255,255,.32);font-weight:650}
main{max-width:1280px;margin:0 auto;padding:18px clamp(10px,3vw,28px) 36px}
.card{background:#fff;border:1px solid var(--line);border-radius:16px;padding:clamp(12px,3vw,22px);margin:0 0 18px;box-shadow:0 4px 18px rgba(30,70,40,.05)}
h2{margin:0 0 12px;font-size:1.2rem}
.notice{padding:10px 14px;border-radius:10px;margin:0 0 12px}
.notice.ok{background:#e7f5e9;color:#175b2b;border:1px solid #a9d7b2}
.notice.error{background:#fdecea;color:#8c1d18;border:1px solid #f2b8b5}
.toolbar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:12px}
.toolbar input[type=search]{min-width:min(100%,240px);flex:1 1 240px}
input,select,textarea{font:inherit;padding:10px 12px;border:1px solid #b8cdbd;border-radius:10px;background:#fff;color:inherit;max-width:100%}
button,.btn{font:inherit;cursor:pointer;border:0;border-radius:10px;padding:12px 18px;min-height:44px;display:inline-flex;align-items:center;justify-content:center;gap:8px;text-decoration:none}
.btn-primary{background:var(--green);color:#fff}
.btn-primary:hover{background:#1f5e2a}
.btn-secondary{background:#e6f0e7;color:#173b25}
.btn-link{color:var(--green);text-decoration:none}
.table-wrap{overflow-x:auto;-webkit-overflow-scrolling:touch;border:1px solid var(--line);border-radius:12px;background:#fff}
table{border-collapse:collapse;width:100%;min-width:860px}
th,td{padding:10px 12px;border-bottom:1px solid #e5eee7;text-align:left;vertical-align:middle}
th{background:#eef5ef;color:#234632;font-weight:650;white-space:nowrap}
tr:last-child td{border-bottom:0}
td.pick-cell,th.pick-head{width:62px;text-align:center;padding:8px}
input.pick{width:44px;height:44px;min-width:44px;min-height:44px;cursor:pointer;accent-color:var(--green);vertical-align:middle}
.vv{font-family:Consolas,monospace;white-space:nowrap;text-align:left;font-variant-numeric:tabular-nums}
.photo-edit{margin-top:4px;min-width:88px;font-size:14px}
.photo-edit summary{color:var(--green);cursor:pointer}
.photo-edit form{display:grid;gap:8px;width:230px;padding:8px 0}
.photo-edit input{width:100%}
.vol-table tr:target{background:#e7f5e9}
.avatar{width:56px;height:56px;object-fit:cover;border-radius:12px;display:block;background:#e8f2e8}
.muted{color:var(--muted);font-size:.9rem}
.empty{padding:22px;text-align:center;color:var(--muted)}
form.add{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
form.add label{display:flex;flex-direction:column;gap:5px;font-size:.92rem;color:#294635}
form.add .full{grid-column:1/-1}
form.add input[type=file]{padding:8px}
.hint{font-size:.84rem;color:var(--muted);margin:0}
.actions{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:12px}
.selected{font-weight:600}
footer{text-align:center;color:#5b7162;padding:10px 12px 28px;font-size:.9rem}
.version{background:transparent;border:0;color:inherit;font:inherit;min-height:0;padding:4px 6px;border-radius:6px;cursor:pointer;text-decoration:underline dotted}
.version:hover{background:#e2eee4}
.vol-table{min-width:900px}
.recycling-egg{position:fixed;inset:0;z-index:9999;background:rgba(8,35,20,.82);display:flex;align-items:center;justify-content:center;padding:18px;cursor:pointer}
.recycling-egg .egg-box{max-width:520px;width:100%;text-align:center;color:#f3fff5}
.recycling-egg svg{width:min(84vw,430px);height:auto;display:block;margin:0 auto 4px}
.recycling-egg h2{color:#f3fff5;font-size:clamp(1.2rem,5vw,1.7rem);margin:0 0 4px}
.recycling-egg p{margin:0;opacity:.85;font-size:.95rem}
#recycle-arrows path{animation:arrowGlow 1.6s ease-in-out infinite alternate}
#recycle-arrows path:nth-child(2){animation-delay:.3s}
#recycle-arrows path:nth-child(3){animation-delay:.6s}
.eco-leaf{animation:leafGlow 1.2s ease-in-out infinite alternate}
@keyframes arrowGlow{from{opacity:.72}to{opacity:1}}
@keyframes leafGlow{from{filter:drop-shadow(0 0 3px #b8f26b)}to{filter:drop-shadow(0 0 12px #e9ffbd)}}
"""

PAGE_TEMPLATE = """<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{title} — EcoAssistant</title>
<style>{css}</style>
</head>
<body data-version="{version}">
{body}
<footer>EcoAssistant · <button type="button" class="version" id="version-egg" aria-label="Версия EcoAssistant, нажмите три раза">v{version}</button></footer>
{overlay}
<script>{base_js}</script>
{scripts}
</body>
</html>"""

BASE_JS = r"""
(function () {
  var button = document.getElementById('version-egg');
  var overlay = document.getElementById('recycling-egg');
  if (!button || !overlay) return;
  var clicks = 0;
  button.addEventListener('click', function () {
    clicks += 1;
    if (clicks >= 3) {
      clicks = 0;
      overlay.hidden = false;
      button.setAttribute('aria-expanded', 'true');
      overlay.setAttribute('aria-hidden', 'false');
    }
  });
  function closeEgg() {
    overlay.hidden = true;
    button.setAttribute('aria-expanded', 'false');
    overlay.setAttribute('aria-hidden', 'true');
  }
  overlay.addEventListener('click', closeEgg);
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && !overlay.hidden) closeEgg();
  });
})();
"""

EGG_OVERLAY = """<div id="recycling-egg" class="recycling-egg" role="dialog" aria-modal="true" aria-label="Анимированный знак переработки" aria-hidden="true" hidden>
  <div class="egg-box">
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 360" role="img" aria-label="Знак переработки из трёх стрелок, по лентам бежит листик">
      <defs>
        <marker id="egg-arrow" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="3.2" markerHeight="3.2" orient="auto"><path d="M0 0 10 5 0 10Z" fill="#d8ff9e"/></marker>
      </defs>
      <g id="recycle-arrows" fill="none" stroke="#b8f26b" stroke-width="24" stroke-linecap="round" stroke-linejoin="round">
        <path d="M211 93 L307 258" marker-end="url(#egg-arrow)"/>
        <path d="M315 294 L86 294" marker-end="url(#egg-arrow)"/>
        <path d="M93 258 L189 93" marker-end="url(#egg-arrow)"/>
      </g>
      <g class="eco-leaf">
        <path d="M0 0 C9 -18 27 -23 42 -20 C44 -4 31 15 10 16 C5 11 2 6 0 0Z" fill="#eaffbd" stroke="#173f24" stroke-width="2.5"/>
        <path d="M6 2 C15 -3 24 -8 34 -15" fill="none" stroke="#173f24" stroke-width="2.5" stroke-linecap="round"/>
        <animateMotion dur="5s" repeatCount="indefinite" rotate="auto" path="M200 68 L334 292 L66 292 Z"/>
      </g>
    </svg>
    <h2>Переработка запущена!</h2>
    <p>Листик уже в пути. Нажмите в любом месте, чтобы закрыть.</p>
  </div>
</div>"""


def _esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def _safe_photo_name(name):
    """Только имя файла без каталогов, управляющих и запрещённых Windows символов."""
    text = "" if name is None else str(name)
    if not text or text in (".", "..") or text != text.strip() or "\x00" in text:
        return False
    if any(char in text for char in '/\\<>:"|?*'):
        return False
    if any(ord(char) < 32 for char in text):
        return False
    try:
        return Path(text).name == text
    except (OSError, ValueError):
        return False


def _image_kind(data):
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ""


def _upload_basename(filename):
    return re.split(r"[\\/]", str(filename or ""))[-1]


def save_uploaded_photo(filename, data, photos_dir):
    """Проверить сигнатуру/размер/расширение и сохранить под уникальным безопасным именем."""
    original = _upload_basename(filename)
    if not original or not _safe_photo_name(original):
        raise vol.VolunteerError("Некорректное имя загружаемого фото.")
    suffix = Path(original).suffix.lower()
    if suffix not in IMAGE_TYPES:
        raise vol.VolunteerError("Фото должно быть JPG, PNG, GIF или WebP.")
    if not data:
        raise vol.VolunteerError("Загруженный файл фото пуст.")
    if len(data) > MAX_PHOTO_BYTES:
        raise vol.VolunteerError("Фото больше 5 МБ — загрузите файл поменьше.")
    kind = _image_kind(data)
    if not kind or (kind == ".jpg" and suffix not in {".jpg", ".jpeg"}) or (kind != ".jpg" and kind != suffix):
        raise vol.VolunteerError("Содержимое файла не похоже на изображение JPG, PNG, GIF или WebP.")
    stem = re.sub(r"[^\w.-]+", "_", Path(original).stem, flags=re.UNICODE).strip("._-") or "photo"
    name = f"{stem[:50]}_{uuid.uuid4().hex[:8]}{suffix}"
    photos_dir = Path(photos_dir)
    photos_dir.mkdir(parents=True, exist_ok=True)
    target = photos_dir / name
    target.write_bytes(data)
    return name, target


def _parse_form(content_type, body):
    """Вернуть (поля, (имя_файла, байты) | None) для urlencoded или multipart."""
    content_type = content_type or ""
    if content_type.lower().startswith("application/x-www-form-urlencoded"):
        parsed = parse_qs(body.decode("utf-8", errors="replace"), keep_blank_values=True)
        return {key: values[-1].strip() for key, values in parsed.items()}, None
    if not content_type.lower().startswith("multipart/form-data"):
        raise FormError("Ожидалась форма multipart/form-data или application/x-www-form-urlencoded.")
    header = ("Content-Type: " + content_type + "\r\nMIME-Version: 1.0\r\n\r\n").encode("latin-1", errors="replace")
    try:
        message = BytesParser(policy=EMAIL_POLICY).parsebytes(header + body)
    except Exception as exc:
        raise FormError("Не удалось разобрать multipart-форму.") from exc
    if not message.is_multipart():
        raise FormError("Не удалось разобрать multipart-форму.")
    fields = {}
    upload = None
    for part in message.iter_parts():
        if part.get_content_disposition() != "form-data":
            continue
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        payload = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename is not None:
            if name == "photo_file":
                upload = (filename, payload)
        else:
            fields[name] = payload.decode("utf-8", errors="replace").strip()
    return fields, upload


def ensure_web_token(configured_token=""):
    """Взять WEB_TOKEN (секрет подписи) или сгенерировать на сессию; значение пишется в лог."""
    token = (configured_token or "").strip()
    if token:
        return token
    token = secrets.token_urlsafe(24)
    logger.warning("WEB_TOKEN не задан: сгенерирован секрет подписи на эту сессию: %s", token)
    return token


def sign_user(user_id, secret):
    """Первые 16 hex HMAC-SHA256(secret, str(user_id)) для персональной ссылки."""
    return hmac.new(
        str(secret).encode("utf-8"), str(user_id).encode("utf-8"), hashlib.sha256
    ).hexdigest()[:16]


def verify_user_signature(user_id, signature, secret):
    if not signature:
        return False
    return hmac.compare_digest(sign_user(user_id, secret), str(signature))


def user_query(user_id, secret):
    """Query-строка персональной ссылки: u=<vk_id>&sig=<16 hex>."""
    return urlencode({"u": str(user_id), "sig": sign_user(user_id, secret)})


def _photo_url(photo, query, photos_dir):
    if not _safe_photo_name(photo) or Path(photo).suffix.lower() not in IMAGE_TYPES:
        return PLACEHOLDER_PHOTO
    if not (Path(photos_dir) / photo).is_file():
        return PLACEHOLDER_PHOTO
    return f"/photos/{quote(photo, safe='')}?{query}"


def _page_header(active, query):
    action_href = "/action?" + query
    volunteers_href = "/volunteers?" + query
    current_action = ' aria-current="page"' if active == "action" else ""
    current_volunteers = ' aria-current="page"' if active == "volunteers" else ""
    return f"""<header class="top">
  <h1>♻️ EcoAssistant</h1>
  <p>Учёт вторсырья и волонтёры экосообщества</p>
  <nav class="links" aria-label="Разделы">
    <a href="{_esc(action_href)}"{current_action}>Участники акции</a>
    <a href="{_esc(volunteers_href)}"{current_volunteers}>Все волонтёры</a>
  </nav>
</header>"""


def render_page(title, body, query="", scripts=""):
    return PAGE_TEMPLATE.format(
        title=_esc(title), css=BASE_CSS, body=body, version=_esc(VERSION),
        overlay=EGG_OVERLAY, base_js=BASE_JS, scripts=scripts,
    )


ACTION_JS = r"""
(function () {
  var table = document.getElementById('action-table');
  var search = document.getElementById('search');
  var reset = document.getElementById('reset-search');
  var exportButton = document.getElementById('export-selected');
  var counter = document.getElementById('selected-count');
  if (!table || !search || !reset || !exportButton || !counter) return;
  var rows = Array.prototype.slice.call(table.querySelectorAll('tbody tr[data-fio]'));
  function rowName(row) { return (row.getAttribute('data-fio') || '').toLowerCase(); }
  function applyFilter() {
    var query = search.value.trim().toLowerCase();
    rows.forEach(function (row) {
      row.hidden = !!(query && rowName(row).indexOf(query) === -1);
    });
  }
  function updateCount() {
    var picked = table.querySelectorAll('input.pick:checked').length;
    counter.textContent = 'Выбрано: ' + picked;
  }
  function csvCell(value) {
    return '"' + String(value == null ? '' : value).replace(/"/g, '""') + '"';
  }
  search.addEventListener('input', applyFilter);
  reset.addEventListener('click', function () {
    search.value = '';
    applyFilter();
    search.focus();
  });
  table.addEventListener('change', function (event) {
    if (event.target && event.target.classList.contains('pick')) updateCount();
  });
  exportButton.addEventListener('click', function () {
    var picked = Array.prototype.slice.call(table.querySelectorAll('input.pick:checked'));
    if (!picked.length) {
      window.alert('Отметьте хотя бы одного волонтёра.');
      return;
    }
    var lines = [['ФИО', 'телефон', 'карта ВВ', 'роль'].map(csvCell).join(';')];
    picked.forEach(function (pick) {
      lines.push([pick.dataset.fio, pick.dataset.phone, pick.dataset.card, pick.dataset.role].map(csvCell).join(';'));
    });
    var blob = new Blob(['\ufeff' + lines.join('\r\n') + '\r\n'], {type: 'text/csv;charset=utf-8'});
    var link = document.createElement('a');
    var url = URL.createObjectURL(blob);
    link.href = url;
    link.download = 'uchastniki_akcii.csv';
    document.body.appendChild(link);
    link.click();
    link.remove();
    var ids = picked.map(function (pick) { return pick.dataset.id; }).join(',');
    var status = document.getElementById('export-status');
    exportButton.disabled = true;
    status.textContent = 'Сохраняем выбор…';
    fetch(exportButton.dataset.stats, {
      method: 'POST', body: new URLSearchParams({ids: ids}), keepalive: true
    }).then(function (response) {
      if (!response.ok) throw new Error();
      status.textContent = 'Выбор учтён. Порядок обновится при следующем открытии.';
    }).catch(function () {
      status.textContent = 'Выгрузка запущена, но статистику сохранить не удалось.';
    }).finally(function () { exportButton.disabled = false; });
    window.setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  });
  updateCount();
})();
"""


def _action_row(volunteer, query, photos_dir):
    name = vol.volunteer_name(volunteer) or "Без имени"
    phone = volunteer.get("телефон", "")
    card = volunteer.get("карта_ВВ", "")
    role = volunteer.get("роль", "")
    photo = _photo_url(volunteer.get("фото", ""), query, photos_dir)
    photo_alt = "Фото: " + name
    return f"""<tr data-fio="{_esc(name)}">
  <td class="pick-cell"><input type="checkbox" class="pick" data-id="{_esc(volunteer.get('id', ''))}" aria-label="Выбрать: {_esc(name)}" data-fio="{_esc(name)}" data-phone="{_esc(phone)}" data-card="{_esc(card)}" data-role="{_esc(role)}"></td>
  <td><img class="avatar" src="{_esc(photo)}" alt="{_esc(photo_alt)}" width="56" height="56" loading="lazy"></td>
  <td>{_esc(name)}</td>
  <td>{_esc(phone) or '<span class="muted">—</span>'}</td>
  <td class="vv">{_esc(card) or '<span class="muted">—</span>'}</td>
</tr>"""


def render_action(volunteers, query, photos_dir, error=None, form=None, notice=None):
    form = form or {}
    action_href = "/action?" + query
    rows = [_action_row(item, query, photos_dir) for item in volunteers]
    if not rows:
        rows = ['<tr><td class="empty" colspan="5">Волонтёров пока нет. Добавьте первого через форму ниже.</td></tr>']
    messages = []
    if notice:
        messages.append(f'<div class="notice ok" role="status">{_esc(notice)}</div>')
    if error:
        messages.append(f'<div class="notice error" role="alert">{_esc(error)}</div>')

    def val(name):
        return _esc(form.get(name, ""))

    body = _page_header("action", query) + f"""
<main>
  <section class="card">
    <h2>Участники акции</h2>
    {''.join(messages)}
    <div class="toolbar">
      <input type="search" id="search" placeholder="Поиск по ФИО" aria-label="Поиск по имени" autocomplete="off">
      <button type="button" id="reset-search" class="btn btn-secondary">Сбросить</button>
      <span class="muted">Отметки сохраняются при поиске</span>
    </div>
    <div class="table-wrap">
      <table id="action-table" class="action-table">
        <thead><tr><th class="pick-head" scope="col">Выбор</th><th scope="col">Фото</th><th scope="col">ФИО</th><th scope="col">Телефон</th><th scope="col">Карта ВВ</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table>
    </div>
    <div class="actions">
      <button type="button" id="export-selected" data-stats="/action/selection?{_esc(query)}" class="btn btn-primary">Выгрузить выбранных</button>
      <span id="selected-count" class="selected" aria-live="polite">Выбрано: 0</span>
    </div>
    <div class="muted" id="export-status" role="status"></div>
  </section>
  <section class="card" id="add">
    <h2>Добавить волонтёра</h2>
    <form class="add" method="post" action="{_esc(action_href)}" enctype="multipart/form-data">
      <label>Фамилия *<input name="фамилия" required maxlength="100" autocomplete="family-name" value="{val('фамилия')}"></label>
      <label>Имя *<input name="имя" required maxlength="100" autocomplete="given-name" value="{val('имя')}"></label>
      <label>Телефон<input name="телефон" type="tel" maxlength="40" autocomplete="tel" value="{val('телефон')}"></label>
      <label>Карта ВВ<input name="карта_ВВ" maxlength="60" value="{val('карта_ВВ')}"></label>
      <label>ВК (ссылка или id)<input name="vk" maxlength="200" placeholder="https://vk.com/id123 или id123" value="{val('vk')}"></label>
      <label>Роль<input name="роль" maxlength="100" value="{val('роль') or 'волонтёр'}"></label>
      <label>Дата рождения<input name="др" maxlength="5" placeholder="ДД.ММ" value="{val('др')}"></label>
      <label>Фото — загрузить файл<input type="file" name="photo_file" accept="image/jpeg,image/png,image/gif,image/webp"></label>
      <label>…или имя файла в photos/<input name="photo" maxlength="200" placeholder="ivan.jpg" value="{val('photo')}"></label>
      <p class="hint full">Обязательны фамилия и имя. ID присваивается автоматически. Фото: JPG, PNG, GIF или WebP до 5 МБ или имя уже существующего файла из photos/. Дубли по ФИО, телефону, карте ВВ, ВК отклоняются. День рождения укажите без года, например 15.07.</p>
      <div class="full"><button type="submit" class="btn btn-primary">Добавить волонтёра</button></div>
    </form>
  </section>
</main>"""
    return render_page("Участники акции", body, query, f"<script>{ACTION_JS}</script>")


def render_volunteers(volunteers, query, photos_dir, updated=""):
    rows = []
    for item in volunteers:
        name = vol.volunteer_name(item) or "Без имени"
        photo = _photo_url(item.get("фото", ""), query, photos_dir)
        vk_href = vol.vk_url(item.get("vk", ""))
        vk_html = (f'<a class="btn-link" href="{_esc(vk_href)}" target="_blank" rel="noopener noreferrer">{_esc(item.get("vk", ""))}</a>'
                   if vk_href else '<span class="muted">—</span>')
        ident = _esc(item.get("id", ""))
        action = "Заменить" if item.get("фото") else "Добавить"
        notice = '<div class="notice ok" role="status">Фото сохранено</div>' if ident and updated == ident else ""
        rows.append(f"""<tr id="v-{ident}">
  <td>{ident}</td>
  <td>{notice}<img class="avatar" src="{_esc(photo)}" alt="{_esc("Фото: " + name)}" width="56" height="56" loading="lazy">
    <details class="photo-edit"><summary>{action} фото</summary>
      <form method="post" enctype="multipart/form-data" action="/volunteers/photo?{_esc(query)}">
        <input type="hidden" name="id" value="{ident}">
        <input type="file" name="photo_file" required aria-label="Фото для {_esc(name)}" accept="image/jpeg,image/png,image/gif,image/webp">
        <button class="btn btn-primary" type="submit">Сохранить фото</button>
      </form>
    </details>
  </td>
  <td>{_esc(name)}</td>
  <td>{_esc(item.get("телефон", "")) or '<span class="muted">—</span>'}</td>
  <td class="vv">{_esc(item.get("карта_ВВ", "")) or '<span class="muted">—</span>'}</td>
  <td>{vk_html}</td>
  <td>{_esc(item.get("роль", "")) or '<span class="muted">—</span>'}</td>
  <td>{_esc(vol.birthday_label(item.get("др"))) or '<span class="muted">—</span>'}</td>
</tr>""")
    if not rows:
        rows = ['<tr><td class="empty" colspan="8">Волонтёров пока нет.</td></tr>']
    body = _page_header("volunteers", query) + f"""
<main>
  <section class="card">
    <h2>Все волонтёры <span class="muted">— {len(volunteers)}</span></h2>
    <p class="hint">Для загрузки нажмите «Добавить фото» или «Заменить фото» в строке волонтёра. JPG, PNG, GIF или WebP до 5 МБ.</p>
    <div class="table-wrap">
      <table class="vol-table">
        <thead><tr><th scope="col">№</th><th scope="col">Фото</th><th scope="col">ФИО</th><th scope="col">Телефон</th><th scope="col">Карта ВВ</th><th scope="col">ВК</th><th scope="col">Роль</th><th scope="col">Дата рождения</th></tr></thead>
        <tbody>{''.join(rows)}</tbody>
      </table>
    </div>
  </section>
</main>"""
    return render_page("Все волонтёры", body, query)


def make_handler(secret, bonus_users, volunteers_path, photos_dir):
    """Фабрика обработчика: секрет подписи, BONUS_USERS и пути замкнуты внутри."""
    class Handler(BaseHTTPRequestHandler):
        server_version = "EcoAssistant/2.0"

        def log_message(self, fmt, *args):
            # В query есть id и подпись; query в лог не пишем.
            message = re.sub(r"\?[^\s\"]*", "?***", fmt % args)
            logger.info("%s %s", self.address_string(), message)

        def _authorized(self, user_value, signature):
            if not (1 <= len(user_value) <= 20 and user_value.isdigit()):
                return False
            if str(int(user_value)) != user_value or int(user_value) not in self.bonus_users:
                return False
            return verify_user_signature(user_value, signature, self.secret)

        def _send(self, status, content_type, data, html_response=False, extra_headers=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            if html_response:
                self.send_header("Content-Security-Policy", CSP)
            for name, value in (extra_headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD" and data:
                self.wfile.write(data)

        def _send_html(self, status, title, body, query=""):
            data = render_page(title, body, query, "").encode("utf-8")
            self._send(status, "text/html; charset=utf-8", data, html_response=True)

        def _send_page(self, status, page):
            self._send(status, "text/html; charset=utf-8", page.encode("utf-8"), html_response=True)

        def _send_error_page(self, status, title, message):
            body = f'<main><section class="card"><h2>{_esc(title)}</h2><p>{_esc(message)}</p></section></main>'
            self._send_html(status, title, body, "")

        def _redirect(self, location):
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def _auth_from(self, params):
            return params.get("u", [""])[0], params.get("sig", [""])[0]

        def do_GET(self):
            parts = urlsplit(self.path)
            params = parse_qs(parts.query, keep_blank_values=True)
            user_value, signature = self._auth_from(params)
            if not self._authorized(user_value, signature):
                self._send_error_page(
                    403, "Доступ запрещён",
                    "Нужна персональная ссылка с параметрами u и sig. Получите её у бота командой /bonus.",
                )
                return
            auth_query = urlencode({"u": user_value, "sig": signature})
            try:
                if parts.path == "/action":
                    volunteers = vol.read_volunteers(self.volunteers_path)
                    notice = ("Волонтёр добавлен: " + params["added"][0]) if params.get("added") else None
                    volunteers = selection.action_order(volunteers, self.volunteers_path)
                    page = render_action(volunteers, auth_query, self.photos_dir, notice=notice)
                    self._send_page(200, page)
                elif parts.path == "/volunteers":
                    volunteers = vol.read_volunteers(self.volunteers_path)
                    page = render_volunteers(volunteers, auth_query, self.photos_dir, params.get("updated", [""])[0])
                    self._send_page(200, page)
                elif parts.path.startswith("/photos/"):
                    self._serve_photo(unquote(parts.path[len("/photos/"):]))
                else:
                    self._send_error_page(404, "Страница не найдена", "Проверьте адрес страницы.")
            except Exception:
                logger.exception("Веб-ошибка GET %s", parts.path)
                self._send_error_page(500, "Ошибка сервера", "Не удалось обработать запрос. Попробуйте ещё раз.")

        def _serve_photo(self, name):
            suffix = Path(name).suffix.lower()
            if not _safe_photo_name(name) or suffix not in IMAGE_TYPES:
                self._send_error_page(404, "Фото не найдено", "Файл отсутствует в photos/.")
                return
            root = Path(self.photos_dir).resolve()
            candidate = (root / name).resolve()
            try:
                candidate.relative_to(root)
            except ValueError:
                self._send_error_page(404, "Фото не найдено", "Файл отсутствует в photos/.")
                return
            if not candidate.is_file():
                self._send_error_page(404, "Фото не найдено", "Файл отсутствует в photos/.")
                return
            try:
                data = candidate.read_bytes()
            except OSError:
                logger.exception("Не удалось прочитать фото %s", name)
                self._send_error_page(404, "Фото не найдено", "Файл отсутствует в photos/.")
                return
            self._send(200, IMAGE_TYPES[suffix], data)

        def _read_body(self):
            header = self.headers.get("Content-Length")
            if header is None:
                raise RequestError("Не указан Content-Length.", 411)
            try:
                length = int(header)
            except ValueError as exc:
                raise RequestError("Некорректный Content-Length.", 400) from exc
            if length <= 0:
                raise RequestError("Пустое тело запроса.", 400)
            if length > MAX_BODY_BYTES:
                self.close_connection = True
                raise RequestError("Слишком большой запрос: лимит 8 МБ.", 413)
            body = self.rfile.read(length)
            if len(body) != length:
                raise RequestError("Запрос оборван.", 400)
            return body

        def do_POST(self):
            parts = urlsplit(self.path)
            params = parse_qs(parts.query, keep_blank_values=True)
            user_value, signature = self._auth_from(params)
            if not self._authorized(user_value, signature):
                self._send_error_page(
                    403, "Доступ запрещён",
                    "Нужна персональная ссылка с параметрами u и sig. Получите её у бота командой /bonus.",
                )
                return
            if parts.path not in ("/action", "/volunteers/photo", "/action/selection"):
                self._send_error_page(404, "Страница не найдена", "Проверьте адрес страницы.")
                return
            auth_query = urlencode({"u": user_value, "sig": signature})
            try:
                body = self._read_body()
                fields, upload = _parse_form(self.headers.get("Content-Type", ""), body)
            except RequestError as exc:
                self._send_error_page(exc.status, "Ошибка запроса", str(exc))
                return
            except FormError as exc:
                self._send_error_page(400, "Ошибка формы", str(exc))
                return

            if parts.path == "/action/selection":
                try:
                    rows = vol.read_volunteers(self.volunteers_path)
                    ok = selection.record_export(self.volunteers_path, fields.get("ids", "").split(","), rows)
                except (ValueError, OSError, csv.Error):
                    logger.warning("Не удалось записать статистику выбора участников.")
                    self._send_error_page(500, "Ошибка", "Не удалось обновить статистику.")
                    return
                self._send(200 if ok else 400, "text/plain", b"OK" if ok else b"Invalid selection")
                return
            if parts.path == "/volunteers/photo":
                self._update_photo(fields.get("id", "").strip(), upload, auth_query)
                return
            saved_path = None
            try:
                photo_name = fields.get("photo", "").strip()
                upload_name, upload_bytes = (upload or ("", b""))
                if upload_name:
                    photo_name, saved_path = save_uploaded_photo(upload_name, upload_bytes, self.photos_dir)
                elif photo_name:
                    suffix = Path(photo_name).suffix.lower()
                    if (not _safe_photo_name(photo_name) or suffix not in IMAGE_TYPES
                            or not (Path(self.photos_dir) / photo_name).is_file()):
                        raise vol.VolunteerError("Фото не найдено: укажите имя существующего jpg/png/gif/webp-файла из photos/ или загрузите файл.")
                fields["фото"] = photo_name
                added = vol.add_volunteer(fields, self.volunteers_path)
            except vol.VolunteerError as exc:
                if saved_path is not None:
                    try:
                        saved_path.unlink(missing_ok=True)
                    except OSError:
                        logger.exception("Не удалось удалить несохранённое фото %s", saved_path)
                volunteers = vol.read_volunteers(self.volunteers_path)
                volunteers = selection.action_order(volunteers, self.volunteers_path)
                page = render_action(volunteers, auth_query, self.photos_dir, error=str(exc), form=fields)
                self._send_page(400, page)
                return
            added_name = vol.volunteer_name(added) or "волонтёр"
            self._redirect("/action?" + urlencode({"u": user_value, "sig": signature, "added": added_name}))

        def _update_photo(self, ident, upload, auth_query):
            saved_path = None
            try:
                if not upload or not upload[0]:
                    raise vol.VolunteerError("Выберите файл фотографии.")
                name, saved_path = save_uploaded_photo(*upload, self.photos_dir)
                vol.set_photo(ident, name, self.volunteers_path)
            except (vol.VolunteerError, OSError, csv.Error, UnicodeError) as exc:
                if saved_path is not None:
                    saved_path.unlink(missing_ok=True)
                if isinstance(exc, vol.VolunteerError):
                    self._send_error_page(400, "Фото не сохранено", str(exc))
                else:
                    self._send_error_page(500, "Фото не сохранено", "Проверьте доступ к папке photos и закройте таблицу в Excel.")
                return
            self._redirect(f"/volunteers?{auth_query}&updated={ident}#v-{ident}")

    Handler.secret = secret
    Handler.bonus_users = frozenset(int(user_id) for user_id in bonus_users)
    Handler.volunteers_path = Path(volunteers_path)
    Handler.photos_dir = Path(photos_dir)
    return Handler


def make_server(secret, bonus_users, host="0.0.0.0", port=8000, volunteers_path="volunteers.csv", photos_dir="photos"):
    if not secret:
        raise ValueError("Для веб-сервера нужен непустой WEB_TOKEN (секрет подписи).")
    server = ThreadingHTTPServer((host, int(port)), make_handler(secret, bonus_users, volunteers_path, photos_dir))
    server.daemon_threads = True
    return server


def start_web_server(secret, bonus_users, port=8000, host="0.0.0.0", volunteers_path="volunteers.csv", photos_dir="photos"):
    """Поднять ThreadingHTTPServer в фоновом daemon-потоке; вернуть сервер для shutdown()."""
    server = make_server(secret, bonus_users, host, port, volunteers_path, photos_dir)
    thread = threading.Thread(target=server.serve_forever, name="webapp", daemon=True)
    thread.start()
    return server
