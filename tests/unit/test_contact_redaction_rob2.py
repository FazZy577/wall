"""ROB-2: contact data is redacted from seller text before it is persisted or shown.

Every phone number and address here is synthetic.
"""

import pytest

from domain.contact_redaction import CONTACT_MARK, EMAIL_MARK, PHONE_MARK, redact_contact_data

pytestmark = pytest.mark.unit


def test_the_agreed_markers() -> None:
    assert (PHONE_MARK, EMAIL_MARK, CONTACT_MARK) == ("[TELEFONO]", "[EMAIL]", "[CONTACTO]")


@pytest.mark.parametrize(
    "phone",
    [
        "612345678",  # mobile, 9 digits together
        "712345678",
        "912345678",  # landline
        "812345678",
        "612 345 678",  # 3-3-3
        "612.345.678",
        "612-345-678",
        "612 34 56 78",  # 3-2-2-2
        "612.34.56.78",
        "91 123 45 67",  # 2-3-2-2 (landline)
        "+34 612345678",
        "+34612345678",
        "+34 612 345 678",
        "+34-612-345-678",
        "0034 612 345 678",
        "0034612345678",
    ],
)
def test_spanish_phone_numbers_are_redacted(phone: str) -> None:
    assert redact_contact_data(phone) == PHONE_MARK
    assert redact_contact_data(f"Llamar al {phone} por la tarde") == (
        f"Llamar al {PHONE_MARK} por la tarde"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tlf:612345678.", f"tlf:{PHONE_MARK}."),
        ("(612 345 678)", f"({PHONE_MARK})"),
        ("612345678/698765432", f"{PHONE_MARK}/{PHONE_MARK}"),
        ("Tel 612 345 678 o 698-765-432", f"Tel {PHONE_MARK} o {PHONE_MARK}"),
        ("\U0001f4de612345678", f"\U0001f4de{PHONE_MARK}"),
        ("whatsapp612345678", f"whatsapp{PHONE_MARK}"),
    ],
)
def test_phones_inside_text_and_punctuation(text: str, expected: str) -> None:
    assert redact_contact_data(text) == expected


@pytest.mark.parametrize(
    "email",
    ["vendedor@example.com", "juan.perez+venta@example.es", "a_b-c@mail.example.org"],
)
def test_e_mails_are_redacted(email: str) -> None:
    assert redact_contact_data(f"Escribe a {email}, gracias") == f"Escribe a {EMAIL_MARK}, gracias"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("IG @gamer_vendedor", f"IG {CONTACT_MARK}"),
        ("Mi insta: @juegos.retro", f"Mi insta: {CONTACT_MARK}"),
        ("wa.me/34612345678", CONTACT_MARK),
        ("https://wa.me/34612345678 escribe", f"{CONTACT_MARK} escribe"),
        ("telegram t.me/vendo_juegos", f"telegram {CONTACT_MARK}"),
        ("https://t.me/vendo_juegos.", f"{CONTACT_MARK}."),
    ],
)
def test_messaging_handles_and_links_are_redacted(text: str, expected: str) -> None:
    assert redact_contact_data(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "15€",
        "150 €",
        "99.99",
        "1.000 €",
        "2019",
        "Lote de 12 juegos",
        "lote 6 juegos 700 euros",
        "HAC-P-AAAAA",
        "CUSA-12345",
        "1234",
        "12345",
        "123456",
        "1000000042",  # a 10-digit listing id
        "8435407623456",  # EAN-13
        "612345678901",  # 12 digits: not a phone
        "512345678",  # Spanish numbers do not start with 5
        "60 70 80 90 10",  # a list of prices
        "Mario Kart 8 Deluxe PS4 PS5",
        "Juego @ 20€",
        "precio 20 € / 2 juegos",
        "[TELEFONO] [EMAIL] [CONTACTO]",
    ],
)
def test_prices_years_codes_and_short_numbers_are_kept(text: str) -> None:
    assert redact_contact_data(text) == text


def test_redaction_is_idempotent_and_keeps_the_rest() -> None:
    text = "Lote 12 juegos PS4 2019, 60€. Tel 612 345 678, mail a@example.com, IG @vende"
    once = redact_contact_data(text)
    assert once == (
        f"Lote 12 juegos PS4 2019, 60€. Tel {PHONE_MARK}, mail {EMAIL_MARK}, IG {CONTACT_MARK}"
    )
    assert redact_contact_data(once) == once


def test_only_text_is_accepted() -> None:
    with pytest.raises(TypeError):
        redact_contact_data(None)  # type: ignore[arg-type]
