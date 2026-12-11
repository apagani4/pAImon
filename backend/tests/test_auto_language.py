"""Detección local y adaptación web→API J, sin inferencia real."""
import pytest
from app.web.language import question_language
from test_web_demo import (client, configured, model, password_hash, sandbox,
                           authenticated, BODY, API_TOKEN)
from test_chat_rendering import run


@pytest.mark.parametrize("question,expected", [
    ("Què és un tallafocs?", "ca"), ("¿Qué es un cortafuegos?", "es"),
    ("Quins passos cal seguir davant una intrusió?", "ca"),
    ("Como funciona la seguridad de una red", "es"),
    ("RAID?", "ca"), ("", "ca"),
    ("Què és un tallafocs? Responde en castellano", "es"),
    ("¿Qué es un cortafuegos? Respon en català", "ca"),
    ("Responde en español", "es"), ("Answer in Catalan", "ca"),
])
def test_language_policy(question, expected):
    assert question_language(question) == expected


@pytest.mark.parametrize("question,expected", [
    ("Què és un tallafocs?", "ca"), ("¿Qué es un cortafuegos?", "es"),
    ("firewall", "ca"), ("firewall. Responde en castellano", "es"),
])
def test_web_without_language_reaches_trusted_context(client, model, question, expected):
    body = {k:v for k,v in BODY.items() if k != "language"}
    response = client.post("/demo/ask", json={**body, "question": question}, headers=authenticated(client))
    assert response.status_code == 200
    assert response.json()["language"] == expected
    assert model[0][0].filters.language == expected
    assert model[0][0].question == question


def test_private_api_still_requires_language_and_demo_legacy_preserved(client):
    headers = {"Authorization": "Bearer " + API_TOKEN}
    assert client.post("/internal/tutor/ask", json={k:v for k,v in BODY.items() if k != "language"},
                       headers=headers).status_code == 422
    result = client.post("/demo/ask", json={**BODY, "language":"es"}, headers=authenticated(client))
    assert result.status_code == 200 and result.json()["language"] == "es"


def test_profile_menu_keyboard():
    assert run(mode="menu") == dict(opened=True, arrowFocus=True, closed=True, restored=True)


def test_visual_structure_and_no_language_control(client):
    html = client.get("/demo").text
    css = client.get("/demo/assets/style.css").text
    js = client.get("/demo/assets/app.js").text
    assert 'id="language"' not in html and 'byId("language")' not in js
    assert 'id="profile-menu"' in html and 'role="menu"' in html
    assert "gradient" not in css and "glow" not in css
    assert "height:100dvh" in css and "238px minmax" in css
    assert "border-radius:0" not in css  # Sidebar has no radius at all.
    assert ".tutor .bubble{background" not in css


def test_mobile_drawer_escape_backdrop_and_focus():
    assert run(mode="drawer", mobile=True) == dict(shown=True, escaped=True, closed=True, focus=True)
