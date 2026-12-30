import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import playlist
from app.config import Settings
from app.errors import MESSAGES
from app.icy import extract_title
from app.main import create_app
from app.net import FetchError, check_url
from app.stream_info import describe

M3U = '#EXTM3U\n#EXTINF:-1 tvg-logo="http://x/a,b.png" group-title="Rock, Pop",Радио, первое\nhttp://10.0.0.1/a\n'
HEADERS = {"X-Tona": "1"}
LOCALES = Path(__file__).parents[2] / "frontend/src/locales"
PASSWORD = "first-password"
NEW_PASSWORD = "second-password"


def test_m3u_with_commas_and_cp1251():
    station = playlist.parse(playlist.decode(M3U.encode("cp1251")))[0]
    assert station == {"url": "http://10.0.0.1/a", "name": "Радио, первое",
                       "logo": "http://x/a,b.png", "group": "Rock, Pop"}


def test_pls_and_relative_urls():
    stations = playlist.parse("[playlist]\nFile1=/live\nTitle1=One", "http://h/list.pls")
    assert stations[0]["url"] == "http://h/live" and stations[0]["name"] == "One"


def test_icy_title():
    assert extract_title("StreamTitle='Артист - It's';\0\0".encode()) == "Артист - It's"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://127.0.0.1/", "http://169.254.169.254/"])
def test_forbidden_urls(url):
    with pytest.raises(FetchError):
        asyncio.run(check_url(url, allow_loopback=False))


def make(tmp_path):
    return TestClient(create_app(Settings(data_dir=tmp_path, static_dir=tmp_path / "no", admin_password=PASSWORD)))


def login(client, username="admin", password=PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password}, headers=HEADERS)


def sign_in(client):
    """First login of the administrator includes the forced password change."""
    if login(client).status_code == 200:
        body = {"current": PASSWORD, "new": NEW_PASSWORD}
        assert client.post("/api/auth/password", json=body, headers=HEADERS).status_code == 200
    else:
        assert login(client, password=NEW_PASSWORD).status_code == 200


def listing(client, **params):
    return client.get("/api/stations", params=params).json()


def test_library_lifecycle_and_persistence(tmp_path):
    with make(tmp_path) as client:
        sign_in(client)
        assert client.post("/api/sources", json={"type": "playlist", "content": M3U}).status_code == 403
        for body in ({"type": "playlist", "content": M3U}, {"type": "stream", "url": "http://10.0.0.2/live"}):
            assert client.post("/api/sources", json=body, headers=HEADERS).status_code == 201
    with make(tmp_path) as client:
        sign_in(client)
        sources = client.get("/api/library").json()["sources"]
        assert [s["type"] for s in sources] == ["playlist", "stream"]
        assert client.delete(f"/api/sources/{sources[0]['id']}", headers=HEADERS).status_code == 204
        assert len(client.get("/api/library").json()["sources"]) == 1


def test_playlist_duplicates_removed_by_url(tmp_path):
    content = "http://10.0.0.1/a\nHTTP://10.0.0.1:80/a#x\n#EXTINF:-1,Other name\nhttp://10.0.0.1/a\nhttp://10.0.0.1/A\n"
    with make(tmp_path) as client:
        sign_in(client)
        source = client.post("/api/sources", json={"type": "playlist", "content": content}, headers=HEADERS).json()
        assert [s["url"] for s in listing(client, source=source["id"])["items"]] == ["http://10.0.0.1/a", "http://10.0.0.1/A"]
        assert source["duplicates"] == 2


def test_folder_streams(tmp_path):
    with make(tmp_path) as client:
        sign_in(client)
        def post(**body):
            return client.post("/api/sources", json=body, headers=HEADERS)

        folder = post(type="folder", name="Джаз").json()["id"]
        assert post(type="folder", name="джаз").status_code == 409
        first = post(type="stream", url="http://10.0.0.2/live", folder=folder)
        assert first.status_code == 201 and first.json()["id"] == folder
        assert post(type="stream", url="http://10.0.0.2:80/live", folder=folder).status_code == 409
        station = listing(client, source=folder)["items"][0]["id"]
        assert client.delete(f"/api/sources/{folder}/stations/{station}", headers=HEADERS).status_code == 204
        assert client.get("/api/library").json()["sources"][0]["count"] == 0


def test_auth_is_required_and_password_must_change(tmp_path):
    with make(tmp_path) as client:
        assert client.get("/api/library").status_code == 401
        assert login(client, password="wrong-password").status_code == 401
        cookie = login(client).headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        assert client.get("/api/library").status_code == 403
        assert client.get("/docs").status_code == 404


def test_roles_and_blocking(tmp_path):
    with make(tmp_path) as client, make(tmp_path) as other:
        sign_in(client)
        body = {"username": "bob", "password": PASSWORD, "role": "listener"}
        bob = client.post("/api/users", json=body, headers=HEADERS).json()
        assert login(other, "bob").status_code == 200
        change = {"current": PASSWORD, "new": NEW_PASSWORD}
        assert other.post("/api/auth/password", json=change, headers=HEADERS).status_code == 200
        assert other.get("/api/library").json()["readOnly"] is True
        assert other.get("/api/users").status_code == 403
        folder = {"type": "folder", "name": "x"}
        assert other.post("/api/sources", json=folder, headers=HEADERS).status_code == 403
        assert client.post("/api/sources", json=folder).status_code == 403  # no CSRF header
        client.patch(f"/api/users/{bob['id']}", json={"active": False}, headers=HEADERS)
        assert other.get("/api/library").status_code == 401
        me = client.get("/api/auth/me").json()["id"]
        assert client.delete(f"/api/users/{me}", headers=HEADERS).status_code == 400


def test_login_rate_limit(tmp_path):
    with make(tmp_path) as client:
        codes = [login(client, password="wrong-password").status_code for _ in range(6)]
        assert codes == [401] * 5 + [429]


def test_favorites_follow_the_user(tmp_path):
    with make(tmp_path) as client, make(tmp_path) as phone:
        sign_in(client)
        body = {"type": "stream", "url": "http://10.0.0.2/live"}
        client.post("/api/sources", json=body, headers=HEADERS)
        station = listing(client)["items"][0]["id"]
        assert client.put(f"/api/favorites/{station}", headers=HEADERS).status_code == 204
        assert client.put("/api/favorites/unknown", headers=HEADERS).status_code == 404
        sign_in(phone)
        assert phone.get("/api/library").json()["favorites"] == [station]
        user = {"username": "bob", "password": PASSWORD, "role": "listener"}
        client.post("/api/users", json=user, headers=HEADERS)
        with make(tmp_path) as bob:
            login(bob, "bob")
            change = {"current": PASSWORD, "new": NEW_PASSWORD}
            bob.post("/api/auth/password", json=change, headers=HEADERS)
            assert bob.get("/api/library").json()["favorites"] == []
        assert phone.delete(f"/api/favorites/{station}", headers=HEADERS).status_code == 204
        assert client.get("/api/library").json()["favorites"] == []


def test_pages_search_and_groups(tmp_path):
    content = "".join(f'#EXTINF:-1 group-title="G{i % 2}",Station {i}\nhttp://10.0.0.1/{i}\n' for i in range(250))
    with make(tmp_path) as client:
        sign_in(client)
        client.post("/api/sources", json={"type": "playlist", "content": content}, headers=HEADERS)
        first = listing(client)
        assert (len(first["items"]), first["total"], first["groups"]) == (100, 250, ["G0", "G1"])
        assert len(listing(client, offset=200)["items"]) == 50
        assert listing(client, q="station 249")["total"] == 1
        assert listing(client, group="G1")["total"] == 125
        assert listing(client, favorites=True)["total"] == 0
        one = first["items"][3]["id"]
        assert client.get(f"/api/stations/{one}").json()["name"] == "Station 3"
        assert client.get("/api/stations", params={"limit": 100000}).status_code == 422


def test_errors_have_codes_and_every_language_is_complete(tmp_path):
    locales = {p.stem: json.loads(p.read_text("utf-8")) for p in LOCALES.glob("*.json")}
    assert set(locales) >= {"en", "fr", "de", "ru"}
    for name, messages in locales.items():
        assert messages.keys() == locales["en"].keys(), name
    for code, text in MESSAGES.items():
        assert locales["en"][f"error.{code}"] == text, code
    with make(tmp_path) as client:
        response = login(client, password="wrong-password")
        assert response.json() == {"detail": "Wrong username or password", "code": "bad_credentials", "params": {}}


def test_language_is_saved_in_the_account(tmp_path):
    with make(tmp_path) as client:
        sign_in(client)
        assert client.put("/api/auth/language", json={"language": "de"}, headers=HEADERS).status_code == 204
        assert client.get("/api/auth/me").json()["language"] == "de"
        assert client.put("/api/auth/language", json={"language": "<x>"}, headers=HEADERS).status_code == 422


def test_database_of_the_previous_name_is_kept(tmp_path):
    with make(tmp_path) as client:
        sign_in(client)
    (tmp_path / "tona.db").rename(tmp_path / "previous.db")
    with make(tmp_path) as client:
        assert login(client, password=NEW_PASSWORD).status_code == 200
    assert not (tmp_path / "previous.db").exists()


def test_opening_the_app_renews_the_session(tmp_path):
    with make(tmp_path) as client:
        sign_in(client)
        db = client.app.state.db
        db.conn.execute("UPDATE sessions SET expires = expires - 1000000")
        before = db.conn.execute("SELECT max(expires) FROM sessions").fetchone()[0]
        response = client.get("/api/auth/me")
        assert "max-age=2592000" in response.headers["set-cookie"].lower()
        assert db.conn.execute("SELECT max(expires) FROM sessions").fetchone()[0] > before


def test_sharing_favorites(tmp_path):
    def new_user(admin, name):
        body = {"username": name, "password": PASSWORD, "role": "listener"}
        return admin.post("/api/users", json=body, headers=HEADERS).json()["id"]

    def enter(client, name):
        login(client, name)
        change = {"current": PASSWORD, "new": NEW_PASSWORD}
        client.post("/api/auth/password", json=change, headers=HEADERS)

    with make(tmp_path) as admin:
        sign_in(admin)
        admin.post("/api/sources", json={"type": "stream", "url": "http://10.0.0.2/a"}, headers=HEADERS)
        station = listing(admin)["items"][0]["id"]
        admin.put(f"/api/favorites/{station}", headers=HEADERS)
        owner = admin.get("/api/auth/me").json()["id"]
        bob_id = new_user(admin, "bob")
        new_user(admin, "eve")
        bob, eve = TestClient(admin.app), TestClient(admin.app)
        enter(bob, "bob")
        enter(eve, "eve")
        assert bob.get("/api/library").json()["shared"] == []
        assert bob.get("/api/stations", params={"favorites_of": owner}).status_code == 403

        share = {"everyone": False, "users": [bob_id, 9999, owner]}
        assert admin.put("/api/shares", json=share, headers=HEADERS).status_code == 204
        assert admin.get("/api/shares").json() == {"everyone": False, "users": [bob_id]}
        assert bob.get("/api/library").json()["shared"][0]["count"] == 1
        assert listing(bob, favorites_of=owner)["total"] == 1
        assert eve.get("/api/stations", params={"favorites_of": owner}).status_code == 403
        assert bob.post(f"/api/favorites/copy/{owner}", headers=HEADERS).status_code == 204
        assert bob.get("/api/library").json()["favorites"] == [station]
        assert bob.get("/api/library").json()["shared"] == []  # added, so no longer listed
        assert eve.get("/api/library").json()["shared"] == []
        # Revoking and sharing again brings the entry back.
        admin.put("/api/shares", json={"everyone": False, "users": []}, headers=HEADERS)
        admin.put("/api/shares", json=share, headers=HEADERS)
        assert len(bob.get("/api/library").json()["shared"]) == 1

        admin.put("/api/shares", json={"everyone": True, "users": []}, headers=HEADERS)
        assert listing(eve, favorites_of=owner)["total"] == 1
        admin.put("/api/shares", json={"everyone": False, "users": []}, headers=HEADERS)
        assert bob.get("/api/library").json()["shared"] == []
        assert bob.get("/api/library").json()["favorites"] == [station]  # the copy stays
        assert bob.delete("/api/favorites", headers=HEADERS).status_code == 204
        assert bob.get("/api/library").json()["favorites"] == []
        assert admin.get("/api/library").json()["favorites"] == [station]  # only one's own


def test_stream_details_from_headers():
    info = describe([
        (b"Content-Type", b"audio/mpeg"), (b"icy-name", "Радио".encode("cp1251")),
        (b"ice-audio-info", b"ice-samplerate=44100;ice-bitrate=192;ice-channels=2"),
    ])
    assert (info["bitrate"], info["sampleRate"], info["channels"], info["name"]) == ("192", "44100", "2", "Радио")
    assert describe([(b"icy-br", b"128,128")])["bitrate"] == "128"


def test_listeners_do_not_get_playlist_links(tmp_path):
    with make(tmp_path) as admin:
        sign_in(admin)
        source = admin.app.state.store.add("playlist", "p", "http://10.0.0.9/list.m3u?token=secret", [])
        source["error"] = {"code": "host_not_found", "params": {"host": "internal.lan"}}
        body = {"username": "bob", "password": PASSWORD, "role": "listener"}
        admin.post("/api/users", json=body, headers=HEADERS)
        bob = TestClient(admin.app)
        login(bob, "bob")
        change = {"current": PASSWORD, "new": NEW_PASSWORD}
        bob.post("/api/auth/password", json=change, headers=HEADERS)
        text = bob.get("/api/library").text
        assert "secret" not in text and "internal.lan" not in text
        assert "secret" in admin.get("/api/library").text
