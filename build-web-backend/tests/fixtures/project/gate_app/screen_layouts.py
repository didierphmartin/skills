"""The BMS maps of the application: (map, mapset) -> MapLayout (fictional: a length, an attribute and the data per
field, the output record over the input one)."""
from __future__ import annotations

from gate_app.runtime.cobol.cics import MapField, MapLayout

LAYOUTS: dict[tuple[str, str], MapLayout] = {
    ('GTSIGNM', 'GTSET'): MapLayout('GTSIGNM', 'GTSET', input_record_length=61, output_record_length=61, fields=(
        MapField('USERID', length_at=0, attr_at=2, data_at=3, length=4, out_at=3, color_at=None),
        MapField('PASSWD', length_at=7, attr_at=9, data_at=10, length=8, out_at=10, color_at=None),
        MapField('GTMSG', length_at=18, attr_at=20, data_at=21, length=40, out_at=21, color_at=None),
    )),
    ('GTUSERM', 'GTSET'): MapLayout('GTUSERM', 'GTSET', input_record_length=64, output_record_length=64, fields=(
        MapField('GTLIMIT', length_at=0, attr_at=2, data_at=3, length=4, out_at=3, color_at=None),
        MapField('GTNOTE', length_at=7, attr_at=9, data_at=10, length=6, out_at=10, color_at=None),
        MapField('GTROLE', length_at=16, attr_at=18, data_at=19, length=2, out_at=19, color_at=None),
        MapField('GTMSG', length_at=21, attr_at=23, data_at=24, length=40, out_at=24, color_at=None),
    )),
}
