from __future__ import annotations

import pytest

from plugins.testing import load_plugin_class, load_plugin_module

OokPlugin = load_plugin_class(__file__)
MODULE = load_plugin_module(__file__)


def _run(**inputs):
    return OokPlugin().execute(inputs)


def test_translation_table_matches_esolangs() -> None:
    program, meta = MODULE.ook_to_brainfuck(
        "Ook. Ook? Ook? Ook. Ook. Ook. Ook! Ook! Ook! Ook. Ook. Ook! Ook! Ook? Ook? Ook!"
    )
    assert program == "><+-.,[]"
    assert meta["style"] == "ook"


def test_runs_a_hand_written_program() -> None:
    # 72 = 8 x 9 : « H », puis +33 : « i ».
    bf = "++++++++[>+++++++++<-]>." + "+" * 33 + "."
    ook = MODULE.brainfuck_to_ook(bf)

    result = _run(text=ook)

    assert result["status"] == "ok"
    assert result["results"][0]["text_output"] == "Hi"


@pytest.mark.parametrize("style", ["ook", "short", "blub"])
def test_encode_then_decode_every_style(style: str) -> None:
    plain = "N 48 51.234 E 002 21.456"
    encoded = _run(text=plain, mode="encode", style=style)["results"][0]["text_output"]

    decoded = _run(text=encoded)

    assert decoded["results"][0]["text_output"] == plain
    assert decoded["results"][0]["parameters"]["style"] == style


def test_short_form_with_spaces_and_line_breaks() -> None:
    short = MODULE.brainfuck_to_ook("+" * 65 + ".", style="short")
    spaced = "\n".join(" ".join(short[i:i + 2] for i in range(j, min(j + 20, len(short)), 2)) for j in range(0, len(short), 20))

    assert _run(text=spaced)["results"][0]["text_output"] == "A"


def test_ook_question_question_is_a_no_op() -> None:
    program, meta = MODULE.ook_to_brainfuck("Ook? Ook? Ook. Ook. Ook! Ook.", strict=True)

    assert program == "+."
    assert meta["no_ops"] == 1


def test_brainfuck_output_format() -> None:
    result = _run(text="Ook. Ook. Ook! Ook.", output_format="brainfuck")

    assert result["results"][0]["text_output"] == "+."


def test_strict_mode_rejects_prose() -> None:
    assert _run(text="Bonjour. Ook. Ook. Ook! Ook.", strict="strict")["status"] == "error"
    assert _run(text="Ook. Ook. Ook! Ook.", strict="strict")["status"] == "ok"


def test_errors() -> None:
    assert _run(text="")["status"] == "error"
    assert _run(text="aucune ponctuation")["status"] == "error"
    assert _run(text="Ook! Ook?")["status"] == "error"  # boucle ouverte jamais fermée
