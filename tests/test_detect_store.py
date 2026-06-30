from qualideid.config import Config
from qualideid.detect import detect, merge_spans
from qualideid.models import Action, EntityType, Span, Status
from qualideid.store import Store


def test_merge_spans_resolves_overlap():
    # An email (priority) and a stray person-like span overlapping it: email wins.
    spans = [
        Span(0, 20, EntityType.EMAIL, "a@b.example.com xx", "builtin"),
        Span(0, 5, EntityType.PERSON, "a@b.e", "gazetteer"),
    ]
    merged = merge_spans(spans)
    assert len(merged) == 1
    assert merged[0].type is EntityType.EMAIL


def test_detect_builtin_finds_core_types():
    text = "My name is John Smith, email john@example.com, phone 555-987-6543."
    types = {s.type for s in detect(text, Config())}
    assert EntityType.PERSON in types
    assert EntityType.EMAIL in types
    assert EntityType.PHONE in types


def test_store_consistency_same_entity(project_db):
    store = Store(project_db)
    cfg = Config()
    e1 = store.add_or_get_entity(EntityType.PERSON, "Sarah Johnson", cfg)
    e2 = store.add_or_get_entity(EntityType.PERSON, "sarah  johnson", cfg)  # different surface form
    assert e1.id == e2.id
    assert store.get_entity(e1.id).count == 2
    store.close()


def test_store_pseudonym_sequence_per_type(project_db):
    store = Store(project_db)
    cfg = Config()
    a = store.add_or_get_entity(EntityType.PERSON, "Alice", cfg)
    b = store.add_or_get_entity(EntityType.PERSON, "Bob", cfg)
    o = store.add_or_get_entity(EntityType.ORG, "Acme University", cfg)
    assert a.replacement == "P01"
    assert b.replacement == "P02"
    assert o.replacement == "ORG01"
    store.close()


def test_store_set_decision_and_merge(project_db):
    store = Store(project_db)
    cfg = Config()
    full = store.add_or_get_entity(EntityType.PERSON, "Sarah Johnson", cfg)
    short = store.add_or_get_entity(EntityType.PERSON, "Sarah", cfg)
    store.merge(full.id, short.id)
    merged = store.get_entity(short.id)
    assert merged.replacement == full.replacement
    assert merged.status is Status.APPROVED

    store.set_decision(full.id, action=Action.REDACT)
    assert store.get_entity(full.id).effective_replacement() == "[PERSON]"
    store.close()


def test_decision_map_excludes_keep_and_rejected(project_db):
    store = Store(project_db)
    cfg = Config()
    keep = store.add_or_get_entity(EntityType.PERSON, "Keep Me", cfg)
    store.set_decision(keep.id, action=Action.KEEP)
    rej = store.add_or_get_entity(EntityType.PERSON, "Reject Me", cfg)
    store.set_decision(rej.id, status=Status.REJECTED)
    active = store.add_or_get_entity(EntityType.PERSON, "Active One", cfg)
    ids = {e.id for e in store.decision_map()}
    assert active.id in ids
    assert keep.id not in ids
    assert rej.id not in ids
    store.close()
