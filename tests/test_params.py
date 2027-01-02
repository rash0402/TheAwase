"""パラメータの外部ファイル定義（YAML / JSON）と単位検査。"""

import json
from pathlib import Path

import pytest

from theawase.core.params import CoreParams, load_params, save_params

ROOT = Path(__file__).resolve().parents[1]


def test_default_yaml_matches_code_defaults():
    assert load_params(ROOT / "params" / "default.yaml") == CoreParams()


def test_model_document_json_loads_with_unit_check():
    """数理モデル文書 v0.1 の hooking_params.json がそのまま読める（単位も一致）。"""
    p = load_params(ROOT / "params" / "hooking_params_v0.1.json")
    assert p.suction.t_peak_gape == pytest.approx(0.034)
    assert p.tissue.v_sat == pytest.approx(0.05)
    assert p.line.sinker_mass == pytest.approx(1.5e-3)
    assert p.hook.barbless is True


def test_yaml_and_json_roundtrip(tmp_path):
    p = CoreParams().override({"suction": {"U_max": 1.3}, "rod": {"pivot": [0.1, 1.2]}})
    for name in ("a.yaml", "a.json"):
        save_params(p, tmp_path / name)
        assert load_params(tmp_path / name) == p


def test_partial_override_and_layering(tmp_path):
    (tmp_path / "base.yaml").write_text("rod:\n  f1: 2.0\n", encoding="utf-8")
    (tmp_path / "top.json").write_text(json.dumps({"rod": {"zeta": 0.1}}), encoding="utf-8")
    p = load_params(tmp_path / "base.yaml", tmp_path / "top.json")
    assert p.rod.f1 == 2.0 and p.rod.zeta == 0.1
    assert p.rod.length == CoreParams().rod.length  # 書いていない項目は既定値


def test_unit_mismatch_is_rejected(tmp_path):
    (tmp_path / "bad.yaml").write_text("suction:\n  U_max: {value: 100, unit: cm/s}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="単位"):
        load_params(tmp_path / "bad.yaml")


def test_unknown_key_is_rejected(tmp_path):
    (tmp_path / "typo.yaml").write_text("suction:\n  U_maxx: 1.0\n", encoding="utf-8")
    with pytest.raises(KeyError):
        load_params(tmp_path / "typo.yaml")


def test_type_errors_are_reported(tmp_path):
    (tmp_path / "t.yaml").write_text("rod:\n  f1: fast\n", encoding="utf-8")
    with pytest.raises(TypeError):
        load_params(tmp_path / "t.yaml")


@pytest.mark.parametrize("text, name", [
    ("sim:\n  dt_phys: 0.0\n", "sim.dt_phys"), ("line:\n  main_links: 0\n", "line.main_links"),
    ("fish:\n  mass: -1.0\n", "fish.mass"), ("suction:\n  gape_max: .nan\n", "suction.gape_max"),
])
def test_impossible_values_are_rejected_with_name(tmp_path, text, name):
    (tmp_path / "v.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=name):
        load_params(tmp_path / "v.yaml")


def test_exponent_without_decimal_point_is_a_number(tmp_path):
    (tmp_path / "e.yaml").write_text("sim:\n  dt_phys: 1e-3\n", encoding="utf-8")
    assert load_params(tmp_path / "e.yaml").sim.dt_phys == pytest.approx(1e-3)


def test_fish_size_scales_the_body_but_not_the_lip():
    """体長を変えると寸法は 1 乗、体重は 3 乗で変わり、口唇の強さとエサを挟むすき間は変わらない。基準の体長なら元のまま。"""
    p = CoreParams()
    assert p.for_length(p.fish.length) is p
    q = p.for_length(p.fish.length * 0.8)
    assert q.fish.mass == pytest.approx(p.fish.mass * 0.512)
    assert q.suction.gape_max == pytest.approx(p.suction.gape_max * 0.8)
    assert p.suction.U_max * 0.8 < q.suction.U_max < p.suction.U_max
    assert q.tissue == p.tissue and q.hold == p.hold
