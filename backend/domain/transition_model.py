"""Fit a calibrated logistic one-window transition conditioned on previous wet state."""
from hashlib import sha256
import json

from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from core.errors import DomainError


def archive(conn, span_code, probe_version=None):
    if probe_version is None:
        return conn.execute(
            "SELECT * FROM dew_reference_windows WHERE span=%s ORDER BY reference LIMIT 600", (span_code,),
        ).fetchall()
    return conn.execute(
        "SELECT * FROM dew_reference_windows WHERE span=%s AND probe_version=%s "
        "ORDER BY reference LIMIT 600", (span_code, probe_version),
    ).fetchall()


def add_sample(conn, span_code, item, probe_version):
    return conn.execute(
        """
        INSERT INTO dew_reference_windows(reference,span,probe_version,surface_c,ambient_c,dew_c,wind_mps,prior_wet,wet_next)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *
        """, (item.reference, span_code, probe_version, item.surface_c, item.ambient_c, item.dew_c,
              item.wind_mps, item.prior_wet, item.wet_next),
    ).fetchone()


def digest(rows):
    return sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()


def feature(item):
    return [float(item["surface_c"] - item["dew_c"]), float(item["ambient_c"] - item["dew_c"]),
            float(item["wind_mps"]), int(item["prior_wet"])]


def fit(rows, current):
    targets = [int(row["wet_next"]) for row in rows]
    if min(targets.count(0), targets.count(1)) < 12 or len({row["prior_wet"] for row in rows}) < 2:
        raise DomainError(
            409,
            "This probe version requires twelve outcomes of each type and both prior states; "
            "a probe change cannot reuse another probe's archive",
        )
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=84))
    model.fit([feature(row) for row in rows], targets)
    risk = float(model.predict_proba([feature(current)])[0, 1])
    versions = sorted({row["probe_version"] for row in rows})
    return {
        "method": "conditional_logistic_transition", "wet_probability": round(risk, 6),
        "sample_count": len(rows), "archive_sha256": digest(rows),
        "probe_version": versions[0] if len(versions) == 1 else None,
        "archive_versions": versions,
        "scaled_coefficients": model[-1].coef_[0].round(6).tolist(),
        "finding": "monitor" if risk < .45 else "hold",
    }
