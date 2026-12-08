"""Web en dos idiomas (español e inglés): rutas /en/…, selector, detección y traducciones completas."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from rkbx_cloud import i18n  # noqa: E402
from rkbx_cloud.app import WEB, create_app  # noqa: E402
from rkbx_cloud.settings import Settings  # noqa: E402

REVIEW = Path(__file__).resolve().parents[1] / "src" / "rkbx_practice" / "review"


@pytest.fixture
def client(tmp_path):
    s = Settings(base_url="http://testserver", secret_key="k" * 32,
                 database_url=f"sqlite:///{tmp_path / 'db.sqlite'}", local_storage_dir=str(tmp_path / "files"),
                 cleanup_interval_h=0)
    return TestClient(create_app(s), follow_redirects=False)


def test_urls():
    assert i18n.url("/", "en") == "/en/"
    assert i18n.url("/entrar?registro=1", "en") == "/en/login?registro=1"
    assert i18n.url("/r/", "en") == "/en/r/"
    assert i18n.url("/cuenta", "es") == "/cuenta"
    assert i18n.es_url("/en/account") == "/cuenta" and i18n.es_url("/en/") == "/"
    assert i18n.es_url("/en/demo/") == "/demo/"
    assert i18n.from_accept_language("de-DE,de;q=0.9,en;q=0.8,es;q=0.5") == "en"
    assert i18n.from_accept_language("fr") is None
    assert i18n.safe_next("//evil.com") == "/" and i18n.safe_next("/en/") == "/en/"


def test_english_pages(client):
    r = client.get("/en/")
    assert r.status_code == 200 and '<html lang="en">' in r.text
    assert r.headers["content-language"] == "en"
    assert 'href="/en/login"' in r.text and 'href="/entrar"' not in r.text
    assert 'hreflang="es"' in r.text and 'hreflang="en"' in r.text
    for path in ("/en/login", "/en/terms", "/en/privacy"):
        r = client.get(path)
        assert r.status_code == 200 and '<html lang="en">' in r.text, path
    assert client.get("/en/account").headers["location"] == "/en/login"
    assert client.get("/en/entrar").headers["location"] == "/en/login"       # una sola dirección
    assert client.get("/en").headers["location"] == "/en/"
    es = client.get("/", headers={"accept-language": "es-ES"})
    assert es.status_code == 200 and '<html lang="es">' in es.text


def test_first_visit_follows_browser_and_selector_wins(client):
    assert client.get("/", headers={"accept-language": "en-US,en"}).headers["location"] == "/en/"
    assert client.get("/", headers={"accept-language": "en", "user-agent": "Googlebot/2.1"}).status_code == 200
    r = client.get("/lang/es?next=/")
    assert r.status_code == 303 and r.headers["location"] == "/" and "lang=es" in r.headers["set-cookie"]
    assert client.get("/", headers={"accept-language": "en"}).status_code == 200   # eligió español
    client.get("/lang/en?next=/en/terms")
    assert client.get("/terminos").headers["location"] == "/en/terms"
    assert client.get("/lang/en?next=https://evil.com").headers["location"] == "/"


def test_api_errors_translated(client):
    body = {"email": "x", "password": "123456789012"}
    assert client.post("/api/v1/auth/register", json=body).json()["error"] == "Correo no válido"
    r = client.post("/api/v1/auth/register", json=body, headers={"x-lang": "en"})
    assert r.json()["error"] == "Invalid email address"
    r = client.post("/api/v1/auth/register", json={"email": "a@b.cd", "password": "1"},
                    headers={"accept-language": "en-GB"})
    assert r.json()["error"].startswith("The password must be at least ")
    assert client.get("/api/v1/me", headers={"x-lang": "en"}).json()["error"] == "Please sign in"


def test_share_gone_page_in_english(client):
    r = client.get("/en/s/nope/")
    assert r.status_code == 404 and '<html lang="en">' in r.text
    assert "no longer available" in r.text


def test_server_messages_have_translations():
    import ast
    root = Path(__file__).resolve().parents[1] / "cloud" / "rkbx_cloud"
    missing = []
    for f in ("app.py", "service.py"):
        tree = ast.parse((root / f).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) in ("ServiceError", "err", "tr") \
                    and node.args:
                msg = node.args[1] if getattr(node.func, "id", None) in ("ServiceError", "err") else node.args[0]
                if isinstance(msg, ast.Constant) and isinstance(msg.value, str) and msg.value not in i18n.EN:
                    missing.append(msg.value)
    assert not missing, missing
    for es, en in i18n.EN.items():
        assert set(re.findall(r"{(\w+)}", es)) == set(re.findall(r"{(\w+)}", en)), es


# ------------------------------------------------------------ parejas de traducción de las páginas
PAGES = [(WEB / f"{n}.html", WEB / "i18n" / f"{n}.en.json") for n in ("landing", "entrar", "account", "gone", "admin")] + \
        [(REVIEW / "review.html", REVIEW / "review.en.json")]

# Palabras que delatan texto en español sin traducir (en el texto visible y en las cadenas del JS)
SPANISH = re.compile(r"[áéíóúñ¿¡]|\b(?:de|la|el|los|las|que|para|con|una|sesión|sesiones|tema|temas|"
                     r"cuenta|entrar|borrar|guardar|subir|todavía|ningún|ninguna|enlace)\b", re.I)
ALLOWED = {"Rekordbox", "Camelot"}


@pytest.mark.parametrize("page,pairs", PAGES, ids=lambda p: p.name)
def test_page_pairs_apply(page, pairs):
    assert pairs.is_file(), f"Falta {pairs}"
    data = json.loads(pairs.read_text(encoding="utf-8"))
    html = page.read_text(encoding="utf-8")
    unused = [k for k in data if not k.startswith("//") and k not in html]
    assert not unused, f"Parejas que ya no están en {page.name}: {unused[:10]}"


def _visible_text(html: str) -> list[str]:
    """Texto visible, atributos de texto y cadenas de JavaScript (para buscar español)."""
    out = []
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", html, flags=re.S)
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S)
    out += [t.strip() for t in re.split(r"<[^>]+>", body) if t.strip()]
    out += re.findall(r'(?:title|aria-label|placeholder|alt|content)="([^"]+)"', body)
    for js in scripts:
        js = re.sub(r"^\s*//.*$", "", js, flags=re.M)
        js = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
        # cadenas de una línea ("…", '…', `…`); una «cadena» con varias líneas es código entre comillas
        out += [m[1] for m in re.findall(r'(["\'`])((?:\\.|(?!\1)[^\n])*?)\1', js)]
    return out


@pytest.mark.parametrize("page,pairs", PAGES, ids=lambda p: p.name)
def test_page_has_no_spanish_left(page, pairs):
    html = i18n.translate_html(page.read_text(encoding="utf-8"), i18n.load_pairs(pairs), "en")
    left = [t for t in _visible_text(html)
            if SPANISH.search(re.sub(r"\$\{[^}]*\}", "", t)) and t not in ALLOWED]   # sin el código de ${…}
    assert not left, f"Texto en español sin traducir en {page.name}: {left[:15]}"


@pytest.mark.parametrize("name", ["terms", "privacy"])
def test_legal_pages_in_english(name):
    en = WEB / f"{name}.en.html"
    assert en.is_file()
    html = en.read_text(encoding="utf-8")
    assert '<html lang="en">' in html and "{{LANGS}}" in html and "{{BRAND}}" in html
