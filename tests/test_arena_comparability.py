"""Gate 3 — fair model comparison (reviewer finding P0-3)."""

import numpy as np
import pandas as pd
import pytest

from augur import catalog
from augur.arena.backtest import run_arena
from augur.data.fred import DataStore


@pytest.fixture(scope="module")
def raw(tmp_path_factory):
    st = DataStore(tmp_path_factory.mktemp("c"), mode="demo")
    return {k: st.load(k) for k in catalog.CATALOG if catalog.get(k).source == "fred"}


@pytest.fixture(scope="module")
def res_auto(raw):
    return run_arena(raw, "CPI inflation", 12, "auto")


def test_ranked_models_share_identical_origins_targets_and_horizon(res_auto):
    fc = res_auto.forecasts
    ranked = set(res_auto.summary["key"])
    common = fc[fc["origin"].isin(res_auto.h2h_origins) & fc["model"].isin(ranked)]
    sets = common.groupby("model")["origin"].apply(lambda s: tuple(sorted(s)))
    assert sets.nunique() == 1, "ranked models were scored on different origins"
    actual = common.pivot(index="origin", columns="model", values="actual")
    assert np.allclose(actual.sub(actual.iloc[:, 0], axis=0).to_numpy(), 0), "targets differ across models"
    assert (res_auto.summary["n"] == len(res_auto.h2h_origins)).all()
    assert res_auto.h == 12


def test_regression_v020_mixed_sample_ranking_is_now_excluded(raw):
    """v0.2.0 ranked 'Policy stance & curve' (starts 1992) against models scored from 1985."""
    r = run_arena(raw, "CPI inflation", 12, "1985-01-01")
    assert "Policy stance & curve" in set(r.excluded["model"])
    assert "rates" not in set(r.summary["key"])
    assert r.summary["n"].nunique() == 1


def test_auto_window_ranks_every_available_model(res_auto):
    assert res_auto.excluded.empty
    assert {"naive", "m2", "rates"} <= set(res_auto.summary["key"])


def test_individual_table_is_separate_and_labeled(res_auto):
    assert "RMSE vs naive (own sample)" in res_auto.individual.columns
    assert "rank" not in res_auto.individual.columns


def test_ensemble_only_uses_common_sample(res_auto):
    ens = res_auto.forecasts[res_auto.forecasts["model"] == "ensemble"]
    assert set(ens["origin"]) == set(res_auto.h2h_origins)


def test_multiple_comparison_adjustment_present(res_auto):
    s = res_auto.summary.set_index("key")
    theory = s.drop(index="naive")
    assert (theory["DM p (Holm)"] >= theory["DM p vs naive"] - 1e-12).all()


def test_regimes_and_rolling_use_common_sample(res_auto):
    assert res_auto.regimes["n months"].max() <= len(res_auto.h2h_origins)
    assert res_auto.rolling.index.min() >= res_auto.h2h_origins.min() + pd.DateOffset(months=12)
