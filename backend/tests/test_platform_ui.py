"""Interacciones JS reales en DOM sintético; no validación visual de navegador."""
import pytest
from test_chat_rendering import run, result


def test_sidebar_teachers_new_chat_profile_and_settings():
    output = run(mode="navigation")
    assert output["closed"] == "closed" and output["expanded"] == "true"
    assert output["after"] == output["before"] + 1  # Conserva el contenido anterior.
    assert output["name"] == "Synthetic Student"
    assert [teacher["disabled"] for teacher in output["teachers"]] == [False, True, True]
    assert "Seguretat Informàtica" in output["teachers"][0]["text"]
    assert all("Pròximament" in teacher["text"] for teacher in output["teachers"][1:])
    assert output["dialogHidden"] and output["settingsActive"]


@pytest.mark.parametrize("ra", ["RA1", "RA2", "RA3", "RA4"])
@pytest.mark.parametrize("language", ["ca", "es"])
def test_send_keeps_contract_and_recovers_controls(ra, language):
    import json
    response = result(ra=ra, language=language)
    question = "Què és un tallafocs?" if language == "ca" else "¿Qué es un cortafuegos?"
    output = run(mode="ask", question=question, ra=ra, result=response)
    posts = [request for request in output["requests"] if request["url"] == "/demo/ask"]
    assert len(posts) == 1
    assert json.loads(posts[0]["options"]["body"]) == {
        "question": question, "course_code": "IC10", "module_code": "0226",
        "ra": ra}
    assert posts[0]["options"]["headers"]["X-CSRF-Token"] == "synthetic"
    assert not output["disabled"] and "Resposta" in output["text"]
