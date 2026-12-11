"""Ducta Architect designs ML pipelines: type, stages, split and hyperparameters."""

from __future__ import annotations

import shutil
from pathlib import Path

import ducta
import pytest
import yaml

from ducta_server.ai.agents.architect.blueprint import load_blueprint, stub_module
from ducta_server.ai.agents.architect.build import module_request, signature
from ducta_server.ai.agents.architect.design import check

SALES = (
    Path(ducta.__file__).parent / "console" / "skills" / "ducta" / "assets" / "examples" / "sales"
)

ML_BLUEPRINT = """\
name: churn_model
goal: Predict which customers stop ordering
datasets:
  gold.churn.features:
    description: One row per customer with order features and the churned label
    columns: {customer_id: string, orders: bigint, revenue: double, churned: int}
  gold.churn.model_metrics:
    description: The trained model's metrics
pipelines:
  ml.churn:
    description: Churn classifier
    type: ml
    model_version: "1.0.0"
    split: {method: stratified, stratify_col: churned, test_size: 0.2}
    hyperparams: {n_estimators: 200, max_depth: 6}
    nodes:
      churn_features:
        ml_stage: feature_engineering
        inputs: {orders: silver.sales.orders}
        outputs: [gold.churn.features]
        logic: orders and revenue per customer; churned is 1 without an order in 90 days
      train_churn:
        ml_stage: training
        hyperparams: {max_depth: 4}
        inputs: {features: gold.churn.features}
        outputs: [gold.churn.model_metrics]
        logic: gradient boosting on orders and revenue; must beat predicting the majority class
"""


@pytest.fixture
def sales(tmp_path):
    root = tmp_path / "sales"
    shutil.copytree(SALES, root)
    return root


def test_an_ml_blueprint_checks_and_renders_a_valid_ml_pipeline(sales):
    report = check(sales, ML_BLUEPRINT)
    assert report.ok, report.errors
    doc = yaml.safe_load(report.files["pipelines/ml.churn.yaml"])
    assert doc["type"] == "ml"
    assert doc["model_version"] == "1.0.0"
    assert doc["split"] == {"method": "stratified", "stratify_col": "churned", "test_size": 0.2}
    assert doc["hyperparams"] == {"n_estimators": 200, "max_depth": 6}
    train = doc["nodes"]["train_churn"]
    assert train["ml_stage"] == "training"
    assert train["hyperparams"] == {"max_depth": 4}
    assert doc["nodes"]["churn_features"]["ml_stage"] == "feature_engineering"


def test_training_functions_receive_ml_context(sales):
    bp, problems = load_blueprint(ML_BLUEPRINT)
    assert not problems and bp
    pipe = bp.pipelines["ml.churn"]
    stub = stub_module(pipe)
    assert "def train_churn(features, ml_context=None, **kwargs):" in stub
    assert "def churn_features(orders, **kwargs):" in stub
    assert (
        signature(pipe, pipe.nodes["train_churn"])
        == "def train_churn(features, ml_context=None, **kwargs)"
    )


def test_the_module_request_carries_the_ml_rules_and_the_declared_split(sales):
    from ducta_server.ai.context import build_context

    bp, _ = load_blueprint(ML_BLUEPRINT)
    assert bp
    pipe = bp.pipelines["ml.churn"]
    text = module_request(sales, bp, pipe, "pipelines/ml_churn.py", build_context(sales))
    assert "split_dataframe" in text
    assert "ML stage: training" in text
    assert "stratify_col" in text


def test_a_batch_blueprint_reads_as_before():
    bp, _ = load_blueprint(
        ML_BLUEPRINT.replace("    type: ml\n", "").replace("ml_stage: training", "ml_stage: ''")
    )
    assert bp
    assert "type" not in bp.to_dict()["pipelines"]["ml.churn"]


@pytest.mark.parametrize(
    "change, expected, message",
    [
        ("    type: ml\n", "    type: streaming\n", "type is one of batch, ml"),
        ("        ml_stage: training\n", "", "has a node with `ml_stage: training`"),
        ("        ml_stage: feature_engineering\n", "", "every code node has an ml_stage"),
        (
            "    split: {method: stratified, stratify_col: churned, test_size: 0.2}\n",
            "",
            "add `split:",
        ),
        ("method: stratified, stratify_col: churned", "method: stratified", "needs `stratify_col`"),
        ("method: stratified", "method: kfold", "split.method is one of"),
        ("test_size: 0.2", "test_size: 20", "test_size is a fraction"),
        ("    type: ml\n", "", "need `type: ml`"),
    ],
)
def test_broken_ml_blueprints_say_why(sales, change, expected, message):
    errors = check(sales, ML_BLUEPRINT.replace(change, expected, 1)).errors
    assert any(message in e for e in errors), errors
