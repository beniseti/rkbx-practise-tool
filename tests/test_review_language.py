"""La página de revisión local (del PC) sale en el idioma de la app (ui.language)."""

from rkbx_practice.review.server import PAGE_EN, page_html


def test_review_page_follows_app_language():
    es = page_html("es").decode()
    en = page_html("en").decode()
    assert '<html lang="es">' in es
    assert PAGE_EN.is_file()
    assert '<html lang="en">' in en and en != es
