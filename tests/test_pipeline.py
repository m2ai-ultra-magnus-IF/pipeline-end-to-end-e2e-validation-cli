"""Tests for pipeline management."""
from src.pipeline import PipelineConfig, StageConfig


def test_stage_config_defaults():
    stage = StageConfig(name="test", stage_type="http")
    assert stage.timeout == 60
    assert stage.poll_interval == 2
    assert stage.method == "GET"
