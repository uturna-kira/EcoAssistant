import hashlib
import hmac
import html
import http.client
import threading
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

import volunteers as vol
import webapp


SECRET = "test-secret-123"
BONUS_ID = 770001
OTHER_ID = 770002
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def request(port, method, path, body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    connection.request(method, path, body=body, headers=headers or {})
    response = connection.getresponse()
    data = response.read()
    result = response.status, {key.lower(): value for key, value in response.getheaders()}, data
    connection.close()
    return result


def multipart(fields, file=None, boundary="----EcoAssistantTestBoundary"):
    chunks = []
    for name, value in fields.items():
        chunks.append(
            (f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n').encode("utf-8")
        )
    if file:
        filename, content_type, data = file
        chunks.append(
            (f'--{boundary}\r\nContent-Disposition: form-data; name="photo_file"; '
             f'filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n').encode("utf-8")
        )
        chunks.append(data + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


@pytest.fixture
def site(tmp_path):
    volunteers_path = tmp_path / "volunteers.csv"
    photos_dir = tmp_path / "photos"
    photos_dir.mkdir()
    (photos_dir / "ivan.png").write_bytes(PNG)
    vol.add_volunteer({
        "фамилия": "Иванов", "имя": "Иван", "телефон": "+7 999 123-45-67",
        "карта_ВВ": "1234 5678", "vk": "https://vk.com/id321", "роль": "волонтёр",
        "др": "01.02.1990", "фото": "ivan.png",
    }, path=volunteers_path)
    server = webapp.make_server(
        SECRET, [BONUS_ID], host="127.0.0.1", port=0,
        volunteers_path=volunteers_path, photos_dir=photos_dir,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield {
        "port": server.server_address[1], "volunteers": volunteers_path, "photos": photos_dir,
        "query": webapp.user_query(BONUS_ID, SECRET),
        "sig": webapp.sign_user(BONUS_ID, SECRET),
    }
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def test_signature_is_hmac_sha256_prefix():
    expected = hmac.new(SECRET.encode("utf-8"), str(BONUS_ID).encode("utf-8"), hashlib.sha256).hexdigest()[:16]
    assert webapp.sign_user(BONUS_ID, SECRET) == expected
    assert len(expected) == 16
    assert webapp.user_query(BONUS_ID, SECRET) == f"u={BONUS_ID}&sig={expected}"
    assert webapp.verify_user_signature(str(BONUS_ID), expected, SECRET)
    assert not webapp.verify_user_signature(str(BONUS_ID), expected, "other-secret")
    assert not webapp.verify_user_signature(str(BONUS_ID), expected + "0", SECRET)
    assert not webapp.verify_user_signature(str(OTHER_ID), expected, SECRET)


def test_pages_and_photos_require_valid_signed_bonus_user(site):
    paths = ("/action", "/volunteers", "/photos/ivan.png", "/unknown")
    other_sig = webapp.sign_user(OTHER_ID, SECRET)
    for path in paths:
        variants = (
            path,
            f"{path}?token={SECRET}",
            f"{path}?token={site['query']}",
            f"{path}?u={BONUS_ID}",
            f"{path}?u={BONUS_ID}&sig=wrong",
            f"{path}?u={OTHER_ID}&sig={other_sig}",
            f"{path}?u={BONUS_ID}&sig={other_sig}",
            f"{path}?u=0{BONUS_ID}&sig={webapp.sign_user('0' + str(BONUS_ID), SECRET)}",
        )
        for variant in variants:
            status, _, _ = request(site["port"], "GET", variant)
            assert status == 403, variant


def test_action_page_has_required_layout_and_controls(site):
    status, headers, data = request(site["port"], "GET", "/action?" + site["query"])
    assert status == 200
    text = data.decode("utf-8")
    unescaped = html.unescape(text)
    assert "text/html" in headers["content-type"] and "charset=utf-8" in headers["content-type"]
    assert 'name="viewport"' in text and "width=device-width" in text
    assert text.count("<main>") == 1
    assert text.count("<html") == 1 and text.count("</html>") == 1
    assert text.count("<footer>") == 1 and text.count('id="recycling-egg"') == 1
    assert "token=" not in text and "data-token" not in text
    # Первый столбец — крупный чекбокс, затем фото, ФИО, телефон, карта ВВ.
    assert text.index('class="pick-head"') < text.index(">Фото</th>") < text.index(">ФИО</th>")
    assert text.index(">ФИО</th>") < text.index(">Телефон</th>") < text.index(">Карта ВВ</th>")
    assert 'type="checkbox" class="pick"' in text
    assert "width:44px;height:44px;min-width:44px;min-height:44px" in text
    assert f'/photos/ivan.png?{site["query"]}' in unescaped
    assert 'id="search"' in text and "Поиск по имени" in text
    assert ">Сбросить</button>" in text
    assert ">Выгрузить выбранных</button>" in text
    assert 'name="photo_file"' in text and 'enctype="multipart/form-data"' in text
    for field in ("фамилия", "имя", "телефон", "карта_ВВ", "vk", "роль", "др", "photo"):
        assert f'name="{field}"' in text
    # Экспорт без фото, с нужными колонками, собирается на клиенте.
    assert "['ФИО', 'телефон', 'карта ВВ', 'роль']" in text
    assert "row.hidden = !!(query" in text and "querySelectorAll('input.pick:checked')" in text
    # Ссылки навигации/формы — персональные, с u и sig, а не со старым token.
    assert f'/action?{site["query"]}' in unescaped
    assert f'/volunteers?{site["query"]}' in unescaped
    assert f'?{site["query"]}' in html.unescape(text)
    # Пасхалка и отсутствие внешних библиотек.
    assert 'id="version-egg"' in text and "v2.0" in text
    assert 'id="recycling-egg"' in text and 'class="eco-leaf"' in text and "<animateMotion" in text
    assert "clicks >= 3" in text
    assert "<script src=" not in text and "<link rel=\"stylesheet\"" not in text


def test_volunteers_page_shows_all_fields_and_vk_link(site):
    status, _, data = request(site["port"], "GET", "/volunteers?" + site["query"])
    assert status == 200
    text = data.decode("utf-8")
    for expected in ("Иванов Иван", "+7 999 123-45-67", "1234 5678", "волонтёр", "01.02", "Заменить фото", "№"):
        assert expected in text
    assert text.count("<html") == 1 and text.count("<footer>") == 1
    assert "token=" not in text
    assert 'href="https://vk.com/id321"' in text and 'rel="noopener noreferrer"' in text
    assert f'/photos/ivan.png?{site["query"]}' in html.unescape(text)
    assert ">Фото</th>" in text and ">ВК</th>" in text and ">Дата рождения</th>" in text


def test_post_adds_volunteer_with_uploaded_photo(site):
    fields = {
        "фамилия": "Петров", "имя": "Пётр", "телефон": "+7 900 000-00-00",
        "карта_ВВ": "9999 8888", "vk": "id999", "роль": "координатор", "др": "02.03.1991", "photo": "",
    }
    body, content_type = multipart(fields, ("new.png", "image/png", PNG))
    path = "/action?" + site["query"]
    status, headers, _ = request(site["port"], "POST", path, body=body, headers={"Content-Type": content_type})
    assert status == 303
    location = headers["location"]
    assert location.startswith("/action?")
    query = parse_qs(urlsplit(location).query)
    assert query["added"] == ["Петров Пётр"]
    assert query["u"] == [str(BONUS_ID)] and query["sig"] == [site["sig"]]
    assert "token" not in query

    status, _, data = request(site["port"], "GET", location)
    assert status == 200
    assert "Волонтёр добавлен: Петров Пётр" in data.decode("utf-8")
    rows = vol.read_volunteers(site["volunteers"])
    assert len(rows) == 2
    added = rows[1]
    assert (added["id"], added["фамилия"], added["имя"], added["роль"], added["др"]) == (
        "2", "Петров", "Пётр", "координатор", "02.03",
    )
    assert added["фото"].endswith(".png") and (site["photos"] / added["фото"]).read_bytes() == PNG
    assert added["фото"] != "ivan.png"


def test_duplicate_post_returns_400_without_adding_or_leaking_photo(site):
    fields = {
        "фамилия": "Иванов", "имя": "Иван", "телефон": "+7 000 000-00-00",
        "карта_ВВ": "0000 0000", "vk": "", "роль": "дубль", "др": "05.05.1985",
    }
    body, content_type = multipart(fields, ("duplicate.png", "image/png", PNG))
    before = sorted(item.name for item in site["photos"].iterdir())
    status, _, data = request(
        site["port"], "POST", "/action?" + site["query"],
        body=body, headers={"Content-Type": content_type},
    )
    assert status == 400
    text = data.decode("utf-8")
    assert text.count("<html") == 1 and text.count("<footer>") == 1
    assert "Дубль не добавлен" in text and "фамилия+имя" in text
    assert 'role="alert"' in text and 'value="дубль"' in text
    assert len(vol.read_volunteers(site["volunteers"])) == 1
    assert sorted(item.name for item in site["photos"].iterdir()) == before


def test_post_can_reference_existing_photo_name_and_rejects_traversal(site):
    fields = {
        "фамилия": "Сидоров", "имя": "Сидор", "телефон": "+7 901 000-00-00",
        "карта_ВВ": "7777 6666", "vk": "", "роль": "волонтёр", "др": "", "photo": "ivan.png",
    }
    body = urlencode(fields).encode("utf-8")
    status, headers, _ = request(
        site["port"], "POST", "/action?" + site["query"],
        body=body, headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 303
    added = vol.read_volunteers(site["volunteers"])[-1]
    assert added["фото"] == "ivan.png"

    bad_fields = dict(fields, фамилия="Взлом", имя="Файл", photo="../volunteers.csv")
    body2, content_type2 = multipart(bad_fields)
    status, _, data = request(
        site["port"], "POST", "/action?" + site["query"],
        body=body2, headers={"Content-Type": content_type2},
    )
    assert status == 400 and "Фото не найдено" in data.decode("utf-8")
    assert len(vol.read_volunteers(site["volunteers"])) == 2

    status, _, _ = request(site["port"], "GET", "/photos/..%2Fvolunteers.csv?" + site["query"])
    assert status == 404


def test_bad_signature_for_post_is_forbidden_and_oversized_body_is_413(site):
    fields = {"фамилия": "Петров", "имя": "Пётр"}
    body = urlencode(fields).encode("utf-8")
    for path in ("/action", "/action?token=" + SECRET, f"/action?u={BONUS_ID}&sig=bad"):
        status, _, _ = request(
            site["port"], "POST", path, body=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        assert status == 403

    # Заявляем слишком большой Content-Length, не отправляя мегабайты:
    # сервер обязан отказать по заголовку, не читая тело.
    status, _, _ = request(
        site["port"], "POST", "/action?" + site["query"],
        body=b"",
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Content-Length": str(webapp.MAX_BODY_BYTES + 1),
        },
    )
    assert status == 413
    assert len(vol.read_volunteers(site["volunteers"])) == 1


def test_upload_to_existing_volunteer(site):
    vol.add_volunteer({"фамилия": "Лес", "имя": "Анна", "др": "04.05"}, path=site["volunteers"])
    before = vol.read_volunteers(site["volunteers"])
    for ident in ("2", "1"):
        body, content_type = multipart({"id": ident}, ("фото.png", "image/png", PNG))
        status, headers, _ = request(site["port"], "POST", "/volunteers/photo?" + site["query"],
                                     body, {"Content-Type": content_type})
        assert status == 303
        assert headers["location"].endswith("#v-" + ident)
        after = vol.read_volunteers(site["volunteers"])
        name = after[int(ident)-1]["фото"]
        assert name and name != "ivan.png"
        before[int(ident)-1]["фото"] = name
        assert after == before
        assert (site["photos"] / name).read_bytes() == PNG
        page = request(site["port"], "GET", headers["location"].split("#")[0])[2].decode()
        assert "Фото сохранено" in page and 'class="vv"' in page and "01.02.1990" not in page
        assert request(site["port"], "GET", "/photos/" + webapp.quote(name) + "?" + site["query"])[2] == PNG


def test_photo_failure_preserves_files_and_data(site):
    original = site["volunteers"].read_bytes()
    for ident, data in (("99", PNG), ("1", b"broken"), ("1", b"")):
        body, content_type = multipart({"id": ident}, ("image.png", "image/png", data))
        status, _, _ = request(site["port"], "POST", "/volunteers/photo?" + site["query"],
                               body, {"Content-Type": content_type})
        assert status == 400
        assert site["volunteers"].read_bytes() == original
        assert [p.name for p in site["photos"].iterdir()] == ["ivan.png"]


def test_selection_order_groups_families_and_keeps_directory(site):
    import json
    import re
    from urllib.parse import urlencode

    path = site["volunteers"]
    for surname, name in [("Петрова", "Оля"), ("Смирнов", "Лев"), ("Петров", "Пётр")]:
        vol.add_volunteer({"фамилия": surname, "имя": name}, path)
    original = path.read_bytes()
    stats = path.with_suffix(".selection.json")
    stats.write_text('{"priority":["3"],"counts":{}}', encoding="utf8")

    def page(route):
        status, _, content = request(site["port"], "GET", route + "?" + site["query"])
        assert status == 200
        return content.decode()

    def export(ids):
        return request(site["port"], "POST", "/action/selection?" + site["query"],
                       body=urlencode({"ids": ids}), headers={"Content-Type": "application/x-www-form-urlencoded"})[0]

    action = page("/action")
    assert 'data-stats="/action/selection?' in action
    assert re.findall(r'data-id="(\d+)"', action) == ["3", "1", "2", "4"]
    assert export("4,4,3") == 200
    assert json.loads(stats.read_text())["counts"] == {"4": 1, "3": 1}
    assert export("4") == 200
    assert re.findall(r'data-id="(\d+)"', page("/action")) == ["4", "2", "3", "1"]
    assert re.findall(r'<tr id="v-(\d+)"', page("/volunteers")) == ["1", "2", "3", "4"]
    assert path.read_bytes() == original
    saved = stats.read_bytes()
    assert export("1,999") == 400
    assert export("") == 400
    assert stats.read_bytes() == saved


def test_selection_sort_and_storage_error(site):
    import selection
    from urllib.parse import urlencode

    path = site["volunteers"]
    rows = [{"id": str(i), "фамилия": name} for i, name in enumerate(
        ["Страховская", "Фёдоров", "СТРАХОВСКИЙ", "Федорова", "Смирнова"])]
    assert [v["id"] for v in selection.action_order(rows, path)] == ["0", "2", "1", "3", "4"]
    stats = path.with_suffix(".selection.json")
    stats.write_text("invalid", encoding="utf8")
    assert request(site["port"], "GET", "/action?" + site["query"])[0] == 200
    status, _, _ = request(site["port"], "POST", "/action/selection?" + site["query"],
                           body=urlencode({"ids": "1"}), headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert status == 500
    assert stats.read_text() == "invalid"
