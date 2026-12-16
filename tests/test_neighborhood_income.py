import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

spec = importlib.util.spec_from_file_location(
    "nbhd", Path(__file__).resolve().parents[1] / "scripts" / "neighborhood_income.py")
nbhd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nbhd)


def _acs(rows, geo_cols):
    cols = ["NAME"] + nbhd.VARS + geo_cols
    return pd.DataFrame([[ "x"] + r for r in rows], columns=cols).astype(str)


def test_clean_flags_po_boxes_international_and_blank():
    d = nbhd.clean(pd.DataFrame({
        "student_id": ["a", "b", "c", "d", "e"],
        "street": [" 1 Main St ", "P.O. Box 12", "", "5 Rue X", ""],
        "city": ["Mount Vernon", "Gambier", "", "Paris", ""],
        "state": ["oh", "OH", "", "IDF", "OH"],
        "zip": ["43050-1234", "43022", "", "", "43050"],
    }))
    assert d["zip"].tolist() == ["43050", "43022", "", "", "43050"]
    assert d["state"].iloc[0] == "OH"
    assert d["po_box"].tolist() == [False, True, False, False, False]
    assert d["international"].tolist() == [False, False, False, True, False]
    assert d["blank"].tolist() == [False, False, True, False, False]
    assert d["geocodable"].tolist() == [True, False, False, False, False]


def test_geocoder_response_builds_12_char_block_group():
    text = ('"a","1 MAIN ST, MOUNT VERNON, OH, 43050","Match","Exact","x","-82,40","1","L","39","083","007100","1012"\n'
            '"b","2 ELM, X, OH, 43050","Match","Non_Exact","x","-82,40","1","L","39","083","007100","2003"\n'
            '"c","3 NOWHERE, X, OH, 43050","No_Match"\n')
    g = nbhd.parse_geocoder(text)
    assert g["block_group_geoid"].tolist()[:2] == ["390830071001", "390830071002"]
    assert g["geocode_match_type"].tolist() == ["Exact", "Non_Exact", "No_Match"]
    assert pd.isna(g["block_group_geoid"].iloc[2])


def test_fallback_order_sentinels_and_state_percentile():
    d = nbhd.clean(pd.DataFrame({
        "student_id": ["bg", "tract", "zip", "none", "intl"],
        "street": ["1 A", "2 B", "", "", "9 Z"], "city": ["X"] * 5,
        "state": ["OH", "OH", "OH", "OH", "ON"], "zip": ["43050", "43050", "43050", "99999", ""],
    }))
    geo = pd.DataFrame({"student_id": ["bg", "tract"], "geocode_match_type": ["Exact", "Exact"],
                        "block_group_geoid": ["390830071001", "390830071002"]})
    v = lambda inc: [inc, "100", "10", "100", "60", "100", "10", "5", "3", "2"]
    bg = _acs([v("50000") + ["39", "083", "007100", "1"],
               v("-666666666") + ["39", "083", "007100", "2"],      # sentinel -> falls back to tract
               v("90000") + ["39", "083", "007200", "1"]],
              ["state", "county", "tract", "block group"])
    tr = _acs([v("60000") + ["39", "083", "007100"]], ["state", "county", "tract"])
    zc = _acs([v("70000") + ["43050"]], ["zip code tabulation area"])
    out = nbhd.build(d, geo, {"block_group": bg, "tract": tr, "zcta": zc}).set_index("student_id")
    assert out["income_source"].to_dict() == {"bg": "block_group", "tract": "tract", "zip": "zcta",
                                              "none": "none", "intl": "none"}
    assert out.loc["bg", "nbhd_median_income"] == 50000
    assert out.loc["tract", "nbhd_median_income"] == 60000
    assert out.loc["zip", "nbhd_median_income"] == 70000
    assert np.isclose(out.loc["bg", "nbhd_log_income"], np.log(50000))
    assert out.loc["bg", "nbhd_poverty_rate"] == 0.1 and out.loc["bg", "nbhd_homeown_rate"] == 0.6
    assert out.loc["bg", "nbhd_bachelors_pct"] == 0.2
    # 50,000 is the lower of the two valid Ohio block groups (sentinel one is excluded)
    assert out.loc["bg", "nbhd_income_pctile_state"] == 0.5
    assert pd.isna(out.loc["none", "nbhd_median_income"])
    assert list(out.reset_index().columns) == ["student_id"] + nbhd.FEATURES


def test_parse_geocoder_mixed_rows():
    from scripts.neighborhood_income import parse_geocoder
    text = ('"S1","1 MAIN ST, TOWN, OH, 43050","No_Match"\n'
            '"S2","2 ELM ST, TOWN, OH, 43050","Match","Exact","2 ELM ST, TOWN, OH, 43050",'
            '"-82.48,40.39","123","L","39","083","007000","2012"\n'
            '"S3","3 OAK, TOWN, OH, 43050","Tie"\n')
    g = parse_geocoder(text).set_index("student_id")
    assert g.loc["S1", "geocode_match_type"] == "No_Match"
    assert g.loc["S2", "block_group_geoid"] == "390830070002"
    assert g.loc["S3", "geocode_match_type"] == "No_Match"
