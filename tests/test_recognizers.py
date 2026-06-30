from qualideid.models import EntityType
from qualideid.recognizers import _luhn_ok, _valid_ip, find_spans


def _types(text):
    return {(s.type, s.text) for s in find_spans(text)}


def test_email_phone_detected():
    pairs = _types("Reach me at jane.doe@example.org or 555-123-4567.")
    assert (EntityType.EMAIL, "jane.doe@example.org") in pairs
    assert any(t is EntityType.PHONE for t, _ in pairs)


def test_ssn_and_credit_card():
    spans = find_spans("SSN 123-45-6789 card 4111 1111 1111 1111 end")
    types = {s.type for s in spans}
    assert EntityType.SSN in types
    assert EntityType.CREDIT_CARD in types  # 4111... passes Luhn


def test_invalid_credit_card_rejected():
    # A number that fails the Luhn check must not be flagged as a card.
    spans = find_spans("number 1234 5678 9012 3456 here")
    assert not any(s.type is EntityType.CREDIT_CARD for s in spans)


def test_ip_validation():
    assert _valid_ip("192.168.0.1")
    assert not _valid_ip("999.1.1.1")


def test_luhn():
    assert _luhn_ok("4111111111111111")
    assert not _luhn_ok("4111111111111112")


def test_person_title_and_intro_and_gazetteer():
    pairs = _types("Dr. Alice Brown spoke. My name is Michael. Later John Smith arrived.")
    persons = {text for t, text in pairs if t is EntityType.PERSON}
    assert "Alice Brown" in persons
    assert "Michael" in persons
    assert "John Smith" in persons


def test_tokenizer_strips_trailing_period():
    spans = find_spans("My name is Sarah Johnson. Next sentence.")
    persons = [s.text for s in spans if s.type is EntityType.PERSON]
    assert "Sarah Johnson" in persons
    assert "Sarah Johnson." not in persons


def test_org_and_location():
    spans = find_spans("She works at Springfield University. He lives in Madrid. 123 Main Street.")
    types = {(s.type, s.text) for s in spans}
    assert (EntityType.ORG, "Springfield University") in types
    assert any(t is EntityType.LOCATION for t, _ in types)


def test_speaker_role_vs_name():
    spans = find_spans("INTERVIEWER: hello\nMichael: hi there\n")
    by_text = {s.text: s.type for s in spans}
    assert by_text.get("INTERVIEWER") is EntityType.SPEAKER
    # A given name used as a speaker label becomes a PERSON for pseudonymization.
    assert by_text.get("Michael") is EntityType.PERSON
