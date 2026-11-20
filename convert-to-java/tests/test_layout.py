"""core_layout: byte layouts of records and unit storage from the model's types (offsets, lengths, overlays)."""
import pytest

import helpers  # noqa: F401  (puts scripts/ on the path)

import core_common as common
import core_layout as L
from phase4 import CARDDEMO

needs_carddemo = pytest.mark.skipif(not CARDDEMO.is_dir(), reason="no CardDemo export")


def test_byte_length_from_the_type():
    assert L.byte_length({"t": "text", "length": 7}) == 7
    assert L.byte_length({"t": "decimal", "precision": 11, "storage": "zoned"}) == 11
    assert L.byte_length({"t": "decimal", "precision": 12, "storage": "packed"}) == 7
    assert L.byte_length({"t": "decimal", "precision": 4, "storage": "packed"}) == 3
    assert L.byte_length({"t": "decimal", "precision": 12, "storage": "binary"}) == 8
    assert L.byte_length({"t": "int", "bits": 16}) == 2
    assert L.byte_length({"t": "unknown"}) is None


def test_group_offsets_are_relative_to_the_group():
    f = {"name": "G", "id": "u#G", "offset": 10, "length": 5, "type": {"t": "record", "fields": [
        {"name": "A", "id": "u#A", "offset": 10, "length": 2, "type": {"t": "text", "length": 2, "source_type": "X"}},
        {"name": "B", "id": "u#B", "offset": 12, "length": 3, "type": {"t": "text", "length": 3, "source_type": "X"}}]}}
    n = L.node(f)
    assert (n.kind, n.length) == ("group", 5)
    assert [(c.name, c.offset, c.length) for c in n.children] == [("A", 0, 2), ("B", 2, 3)]


def test_array_elements_accumulate_their_fields():
    el = {"t": "record", "fields": [
        {"name": "X", "id": "u#X", "length": 12, "type": {"t": "decimal", "precision": 12, "storage": "zoned", "source_type": "S"}},
        {"name": "Y", "id": "u#Y", "length": 7, "type": {"t": "decimal", "precision": 12, "storage": "packed", "source_type": "S"}}]}
    n = L.node({"name": "ARR", "id": "u#ARR", "offset": 11, "length": 95, "type": {"t": "array", "count": 5, "of": el}})
    assert (n.kind, n.count, n.element.length) == ("array", 5, 19)
    assert [(c.name, c.offset) for c in n.element.children] == [("X", 0), ("Y", 12)]


def test_top_level_overlay_shares_its_base_and_sizes_the_slot():
    fields = [{"name": "BIN", "id": "u#BIN", "type": {"t": "int", "bits": 16, "source_type": "S"}},
              {"name": "ALPHA", "id": "u#ALPHA", "overlays": "u#BIN", "offset": 0, "length": 2,
               "type": {"t": "record", "fields": [
                   {"name": "A1", "id": "u#A1", "offset": 0, "length": 1, "type": {"t": "text", "length": 1, "source_type": "X"}},
                   {"name": "A2", "id": "u#A2", "offset": 1, "length": 1, "type": {"t": "text", "length": 1, "source_type": "X"}}]}}]
    slots = L.storage(fields)
    assert [(s.base.name, s.length, [o.name for o in s.overlays]) for s in slots] == [("BIN", 2, ["ALPHA"])]


def test_layout_is_known_only_when_every_item_has_a_length():
    assert L.has_layout([{"name": "A", "type": {"t": "text", "length": 3, "source_type": "X"}}])
    assert not L.has_layout([{"name": "A", "type": {"t": "collection", "of": {"t": "text"}}}])


def test_language_of_units_and_types():
    assert L.language_of({"language": "cobol"}) == "cobol"
    assert L.language_of({"lang_kind": "cobol.record"}) == "cobol"
    assert L.language_of({}) is None


@needs_carddemo
def test_every_carddemo_record_in_the_phase4_scope_has_a_layout():
    import phase4
    m = common.load_model(str(CARDDEMO))
    ids = phase4.scope(m)
    missing = [i for i in ids if (i in m.types and not L.has_layout(m.types[i]["fields"]))
               or (i in m.units and m.units[i].get("fields") and not L.has_layout(m.units[i]["fields"]))]
    assert missing == []
