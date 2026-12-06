from invoice_workspace.config import Settings
from invoice_workspace.grounding import explanation_issues


def test_model_search_requires_a_nonempty_typed_query():
    import pytest

    from invoice_workspace.workflow import Investigation

    with pytest.raises(ValueError, match="non-empty query"):
        Investigation(explanation="Search needed", tool="search_documents", query=" ")
    assert (
        Investigation(
            explanation="Search needed", tool="search_documents", query="PO-1"
        ).query
        == "PO-1"
    )


def test_provider_benchmark_does_not_pass_ungrounded_extraction():
    import runpy
    from pathlib import Path

    passes_contract = runpy.run_path(
        str(Path(__file__).parents[1] / "scripts" / "benchmark_models.py")
    )["passes_contract"]

    result = {
        "kind": "invoice",
        "number": "I-100",
        "supplier": "Example Supply",
        "order_number": "P-100",
        "currency": "USD",
        "total": "5000",
        "total_evidence": "total 5000.00",
        "lines": [
            {
                "quantity": "10",
                "unit_price": "500",
                "sku": "DESK",
                "page": 1,
                "evidence": "5000.00",
            }
        ],
    }
    assert not passes_contract("extraction", result)
    result["lines"][0]["evidence"] = "Office desk, quantity 10 each, unit price 500.00"
    assert passes_contract("extraction", result)


def test_missing_evidence_cannot_become_an_allegation():
    facts = {"billed": "5000", "recorded": "4000", "difference": "1000"}
    assert explanation_issues("This indicates potential overbilling or fraud.", facts)
    assert not explanation_issues("Missing evidence is not proof of fraud.", facts)
    assert explanation_issues("The unsupported amount is $9,999.", facts)
    assert not explanation_issues(
        "The current numerical difference is USD 1,000.", facts
    )
    assert explanation_issues("Both items have zero delivered units.", facts)
    assert explanation_issues("The items were delivered as 0.", facts)
    assert not explanation_issues(
        "The available records support zero units for those items.", facts
    )


def test_model_facts_distinguish_recorded_quantities_without_mutating_financial_result():
    from invoice_workspace.grounding import model_facts

    original = {
        "lines": [{"delivered": "0", "quantity": "10"}],
        "findings": [
            {"code": "undelivered", "category": "missing_supporting_evidence"}
        ],
    }
    view = model_facts(original)
    assert view["lines"][0]["recorded_delivery_quantity"] == "0"
    assert "delivered" not in view["lines"][0]
    assert "code" not in view["findings"][0]
    assert original["lines"][0]["delivered"] == "0"


def test_resources_are_configurable_for_larger_local_machines():
    settings = Settings(
        max_tokens=32768,
        max_context_characters=500000,
        inference_timeout=900,
        job_timeout=3600,
    )
    assert settings.max_tokens == 32768
    assert settings.max_context_characters == 500000


def test_constrained_schema_avoids_exponential_bounded_regex_expansion():
    import json

    from invoice_workspace.inference import structured_schema
    from invoice_workspace.models import Document

    schema = structured_schema(Document)
    text = json.dumps(schema)
    assert "maxLength" not in text and "maxItems" not in text
    assert schema["additionalProperties"] is False
    assert "total" in schema["required"]


def test_voice_rejects_malformed_audio_before_starting_a_model(tmp_path):
    import pytest

    from invoice_workspace.voice import transcribe

    with pytest.raises(ValueError, match="valid PCM WAV"):
        transcribe(b"not audio", str(tmp_path))


def test_stereo_pcm_is_downmixed_and_resampled_to_whisper_rate(tmp_path):
    import wave

    import numpy as np

    from invoice_workspace.voice import decode_pcm

    path = tmp_path / "voice.wav"
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(2)
        audio.setsampwidth(2)
        audio.setframerate(48000)
        samples = np.zeros((48000, 2), dtype="<i2")
        samples[:, 0] = 16384
        samples[:, 1] = -16384
        audio.writeframes(samples.tobytes())
    decoded = decode_pcm(path)
    assert decoded.shape == (16000,)
    assert decoded.dtype == np.float32
    assert np.max(np.abs(decoded)) == 0
