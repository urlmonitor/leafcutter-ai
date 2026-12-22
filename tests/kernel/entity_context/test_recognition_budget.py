"""Independent contract for an explicit bounded recognition deadline correction."""
import itertools
import json
from pathlib import Path
from unittest.mock import patch
import pytest
from pydantic import ValidationError
from kernel.config import KernelConfig,load_kernel_config,kernel_config_schema
from kernel.entity_context import recognize_entities
from tests.kernel.entity_context.support import config_for,task_for

ROOT=Path(__file__).resolve().parents[3]


def test_default_recognition_budget_is_explicit_thirty_seconds():
    # covers: DK-300b-3
    # angle: criterion
    assert load_kernel_config(env={}).entity_context.max_seconds == 30.0


@pytest.mark.parametrize('seconds',[2.0,10.0,30.0])
def test_supported_recognition_deadline_is_validated_normally(seconds):
    # covers: DK-300b-3
    # angle: boundary
    raw=load_kernel_config(env={}).model_dump(mode='json')
    raw['entity_context']['max_seconds']=seconds
    assert KernelConfig.model_validate(raw).entity_context.max_seconds == seconds


@pytest.mark.parametrize('seconds',[0.0,-1.0,30.000001])
def test_recognition_budget_remains_finitely_bounded(seconds):
    # covers: DK-300b-3
    # angle: failure
    raw=load_kernel_config(env={}).model_dump(mode='json')
    raw['entity_context']['max_seconds']=seconds
    with pytest.raises(ValidationError):
        KernelConfig.model_validate(raw)


def test_committed_recognition_bound_matches_model():
    # covers: DK-300b-3
    # angle: seam
    committed=json.loads((ROOT/'config/kernel_config.schema.json').read_text(encoding='utf-8'))
    generated=kernel_config_schema()
    assert committed==generated
    assert generated['$defs']['EntityContextConfig']['properties']['max_seconds']['maximum']==30


@pytest.mark.parametrize('seconds',[2.0,10.0])
def test_explicit_short_limit_still_refuses_without_index_work(tmp_path,seconds):
    # covers: DK-300b-3-i
    # angle: discrimination
    raw=config_for().model_dump(mode='json')
    raw['entity_context']['max_seconds']=seconds
    config=KernelConfig.model_validate(raw)
    with patch('time.monotonic',side_effect=itertools.chain([0.0],itertools.repeat(seconds+0.1))), patch('kernel.entity_context.read_index',side_effect=AssertionError('expired run may not start index work')):
        result=recognize_entities(task_for(tmp_path,'Explain EC-1100a-1-i.'),config)
    assert result.status=='partial'
    assert not result.entities
    assert result.budgets.lookups==0
    assert result.budgets.elapsed_ms>=seconds*1000
    assert any('deadline' in note for note in result.limitations)
