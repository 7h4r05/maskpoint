import enum
import warnings
from collections import OrderedDict, defaultdict, deque, namedtuple
from dataclasses import dataclass
from typing import NamedTuple

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command, Interrupt, Send
from pydantic import BaseModel

from maskpoint import Detector, MaskpointWarning, Redactor, StreamRedactor
from maskpoint.detectors import Literal, Nip, Pesel

# Synthetic numbers with valid checksums.
PESEL = "44051401359"
NIP = "5260001246"
REGON = "123456785"
IBAN = "PL61109010140000071219812874"
CARD = "4111111111111111"
R = Redactor()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (f"PESEL {PESEL}.", "PESEL [PESEL]."),
        ("440514-01359", "[PESEL]"),
        ("44051401358", "44051401358"),  # wrong checksum
        (f"1{PESEL}", f"1{PESEL}"),  # part of a longer number
        ("NIP 526-000-12-46", "NIP [NIP]"),
        ("526-000-12-46", "[NIP]"),
        ("PL5260001246", "[NIP]"),
        ("NIP firmy to 5260001246", "NIP firmy to [NIP]"),
        ('{"nip": "5260001246"}', '{"nip": "[NIP]"}'),
        (f"tel {NIP}", f"tel {NIP}"),  # no evidence that it is a NIP
        (f"REGON: {REGON}", "REGON: [REGON]"),
        (f"tel {REGON}", f"tel {REGON}"),
        (IBAN, "[IBAN]"),
        ("61 1090 1014 0000 0712 1981 2874", "[IBAN]"),
        ("jan.kowalski+x@poczta.example.co.uk, ok", "[EMAIL], ok"),
        ("4111 1111 1111 1111", "[CARD]"),
        (f"{CARD} 123", "[CARD] 123"),  # a CVV after the number
        ("4111-1111-1111-1111 5 szt.", "[CARD] 5 szt."),
        ("3782 822463 10005", "[CARD]"),
        (f"{PESEL} 2 szt.", "[PESEL] 2 szt."),
        (f"NIP {NIP} 1", "NIP [NIP] 1"),
        (f"{IBAN} 1", "[IBAN] 1"),
        (f"{PESEL} i {PESEL}", "[PESEL] i [PESEL]"),
        ("", ""),
    ],
)
def test_text(text, expected):
    assert R.redact_text(text) == expected


def test_overlapping_matches_leave_no_remainder():
    r = Redactor([Literal("abcdef", "A"), Literal("defghi", "B")])
    assert r.redact_text("xabcdefghiy") == "x[A]y"


def test_custom_detector_and_placeholder():
    r = Redactor([Detector("CASE", r"SPR-[0-9]{4}", 8)], placeholder="<{name}>")
    assert r.redact_text("spr-1234") == "<CASE>"
    with pytest.raises(ValueError, match="empty string"):
        Detector("BAD", "a*", 5)
    with pytest.raises(ValueError, match="At least one"):
        Redactor([])


class Person(BaseModel):
    nip: str
    note: str = ""


@dataclass(frozen=True, slots=True)
class Row:
    text: str


class Pair(NamedTuple):
    a: str
    b: int


class Color(enum.StrEnum):
    RED = "red"


def test_nested_objects_are_masked_and_inputs_untouched():
    data = {
        "list": [PESEL, (PESEL,), {PESEL}, deque([PESEL], 3)],
        "model": Person(nip=NIP, note=PESEL),
        "row": Row(PESEL),
        "pair": Pair(PESEL, 1),
        "color": Color.RED,
        "od": OrderedDict(a=PESEL),
        "dd": defaultdict(list, a=[PESEL]),
        "send": Send("node", {"x": PESEL}),
        "command": Command(update={"x": PESEL}, resume=PESEL),
        "interrupt": Interrupt(value=PESEL, id="i"),
        "error": ValueError(f"bad {PESEL}"),
    }
    before = repr(data)
    out = R.redact(data)
    assert PESEL not in repr(out)
    assert NIP not in repr(out)
    assert repr(data) == before
    assert isinstance(out["model"], Person)
    assert isinstance(out["pair"], Pair)
    assert out["dd"].default_factory is list
    assert out["list"][3].maxlen == 3
    assert out["send"].node == "node"
    assert out["color"] is Color.RED


def test_unchanged_objects_are_returned_as_is():
    data = {"a": ["x", Person(nip="-")], "n": 1}
    assert R.redact(data) is data


def test_dict_keys_are_masked_without_losing_entries():
    r = Redactor([Detector("N", "[0-9]", 1)])
    assert r.redact({"1": "a", "2": "b"}) == {"[N]": "a", "[N]#2": "b"}


def test_key_gives_context_for_nip_and_regon():
    assert R.redact({"company_nip": NIP, "regon": REGON, "phone": REGON}) == {
        "company_nip": "[NIP]",
        "regon": "[REGON]",
        "phone": REGON,
    }


def test_messages_keep_their_ids():
    call = {"name": "find", "args": {"pesel": PESEL}, "id": PESEL, "type": "tool_call"}
    out = R.redact(
        [
            HumanMessage(PESEL, id="1"),
            AIMessage("", tool_calls=[call]),
            ToolMessage([{"type": "text", "text": PESEL}], tool_call_id=PESEL),
        ]
    )
    assert out[0].content == "[PESEL]"
    assert out[1].tool_calls[0]["args"] == {"pesel": "[PESEL]"}
    assert out[1].tool_calls[0]["id"] == out[2].tool_call_id == PESEL
    assert out[2].content[0]["text"] == "[PESEL]"


def test_unknown_objects_warn_once():
    class Opaque:
        pass

    r = Redactor()
    with pytest.warns(MaskpointWarning, match="Opaque"):
        r.redact(Opaque())
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        r.redact(Opaque())


def test_namedtuple_factory():
    point = namedtuple("point", "a")
    assert R.redact(point(PESEL)) == point("[PESEL]")


SAMPLE = (
    f"Klient {PESEL}, NIP: 526-000-12-46, REGON {REGON}. Mail jan@poczta.example.co.uk "
    f"i konto 61 1090 1014 0000 0712 1981 2874 oraz {CARD}, tel 600 700 800. Koniec."
)


@pytest.mark.parametrize("size", [1, 2, 3, 5, 7, 11, 50])
def test_stream_equals_batch_for_every_piece_size(size):
    s = StreamRedactor(R)
    out = "".join(s.feed(SAMPLE[i : i + size]) for i in range(0, len(SAMPLE), size)) + s.flush()
    assert out == R.redact_text(SAMPLE)
    assert PESEL not in out


token = st.sampled_from(
    [PESEL, NIP, REGON, IBAN, CARD, "NIP ", "nip", "REGON:", "PL", "PL ", "a@b.co", "@", ".uk",
     ".", "-", " ", "\n", "0", "61", "1", "x", "ż", "Zażółć ", "526-000-12-46", "440514 01359"]
)  # fmt: skip


@settings(max_examples=1500, deadline=None)
@given(st.lists(token, max_size=12).map("".join), st.data())
def test_stream_equals_batch(text, data):
    s = StreamRedactor(R)
    out, at = "", 0
    while at < len(text):
        n = data.draw(st.integers(1, 9))
        out += s.feed(text[at : at + n])
        at += n
    assert out + s.flush() == R.redact_text(text)


def test_stream_releases_ordinary_text_quickly():
    s = StreamRedactor(R)
    assert s.feed("Dzień dobry, w czym ") == "Dzień dobry, w czym "
    assert s.feed("mogę pomóc? ") == "mogę pomóc? "


def test_stream_never_shows_a_partial_value():
    s = StreamRedactor(Redactor([Pesel(), Nip()]))
    assert s.feed("Nr 440514") == "Nr "
    assert s.feed("01359") == ""
    assert s.feed(" ok") == "[PESEL] ok"


def test_stream_keeps_the_keyword_with_the_number():
    # Found by hypothesis: the digits could also have started a card number.
    s = StreamRedactor(R)
    assert s.feed("nip5260") + s.feed("001246 ") + s.flush() == "nip[NIP] "
