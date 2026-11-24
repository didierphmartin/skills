"""The BMS maps of the application: (map, mapset) -> MapLayout (fictional: a length, an attribute and the data per
field, the output record over the input one)."""
from __future__ import annotations

from keep_app.runtime.cobol.cics import MapField, MapLayout

LAYOUTS: dict[tuple[str, str], MapLayout] = {
    ('KPMAP', 'KPSET'): MapLayout('KPMAP', 'KPSET', input_record_length=71, output_record_length=71, fields=(
        MapField('ACCTID', length_at=0, attr_at=2, data_at=3, length=4, out_at=3, color_at=None),
        MapField('NAME', length_at=7, attr_at=9, data_at=10, length=10, out_at=10, color_at=None),
        MapField('BAL', length_at=20, attr_at=22, data_at=23, length=5, out_at=23, color_at=None),
        MapField('MSG', length_at=28, attr_at=30, data_at=31, length=40, out_at=31, color_at=None),
    )),
    ('KPMAP2', 'KPSET'): MapLayout('KPMAP2', 'KPSET', input_record_length=61, output_record_length=61, fields=(
        MapField('APPL', length_at=0, attr_at=2, data_at=3, length=8, out_at=3, color_at=None),
        MapField('CNT', length_at=11, attr_at=13, data_at=14, length=4, out_at=14, color_at=None),
        MapField('MSG', length_at=18, attr_at=20, data_at=21, length=40, out_at=21, color_at=None),
    )),
}
