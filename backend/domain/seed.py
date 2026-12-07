"""Install Shuangbank glass panels and controlled transition data."""
import os
from random import Random


def seed(conn):
    probe_offset = float(os.environ.get("DEMO_OLD_PROBE_OFFSET_C", "0"))
    conn.execute(
        """
        INSERT INTO glass_spans(code,park,east_marker,west_marker) VALUES
          ('SB-PANE-1','霜岸园区教学步桥','ECH-1','WCH-1'),
          ('SB-PANE-2','霜岸园区中段试片','ECH-2','WCH-2') ON CONFLICT(code) DO NOTHING
        """
    )
    # Calibration evidence is immutable once recorded: a restart with a
    # different demo offset must not rewrite a retired probe's history.
    conn.execute(
        """
        INSERT INTO probes(ref,span,probe_version,calibration_offset_c) VALUES
          ('LEGACY-SB-PANE-1','SB-PANE-1','legacy-SB-PANE-1',%s),
          ('LEGACY-SB-PANE-2','SB-PANE-2','legacy-SB-PANE-2',%s) ON CONFLICT(ref) DO NOTHING
        """, (probe_offset, probe_offset),
    )
    rng = Random(8422)
    rows = []
    for section in ("SB-PANE-1", "SB-PANE-2"):
        for index in range(96):
            gap = rng.uniform(-3.3, 6.5)
            wind = rng.uniform(0, 5.5)
            prior = index % 2 == 0
            dew = rng.uniform(1, 13)
            air = dew + rng.uniform(.2, 5.5)
            wet = -.9 * gap - .17 * wind + (1.05 if prior else 0) + rng.uniform(-.65, .65) > 0
            rows.append((f"REF-{section}-{index:02}", section, f"legacy-{section}",
                         round(dew + gap, 2), round(air, 2),
                         round(dew, 2), round(wind, 2), prior, wet))
    with conn.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO dew_reference_windows(reference,span,probe_version,surface_c,ambient_c,dew_c,wind_mps,prior_wet,wet_next)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(reference) DO NOTHING
            """, rows,
        )
