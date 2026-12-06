"""Offline request/fixture adapter for the existing Shadow producer. No transport."""
from copy import deepcopy
import json
from forward_conviction_shadow_contract import (
    CONTRACT, LEGACY, INSTRUCTIONS, extension_schema, input_context, project, sha,
)

PREVIEW = "SHADOW_CONVICTION_REQUEST_PREVIEW_v1"


def prepare(producer, input_value, expected_sha, task_cfg):
    """Use the original producer payload builder; do not call its transport."""
    _, eligible, _ = input_context(input_value, expected_sha)
    if (task_cfg.get("model") != producer.MODEL_DEFAULT or task_cfg.get("reasoning_effort") != "high"
            or type(task_cfg.get("max_output_tokens")) is not int
            or not 1 <= task_cfg["max_output_tokens"] <= 4500):
        raise ValueError("PREVIEW_BUDGET")
    payload = producer.build_model_payload(input_value, model=task_cfg["model"],
                                           max_output_tokens=task_cfg["max_output_tokens"])
    fmt = payload["text"]["format"]
    fmt["schema"] = extension_schema(fmt["schema"])
    fmt["name"] = "shadow_forward_conviction_preview_v1"
    payload["instructions"] += "\n" + INSTRUCTIONS + "\nEligible family fields: " + json.dumps(eligible, sort_keys=True)
    body = {"contract": PREVIEW, "status": "OFFLINE_ONLY", "input_sha256": expected_sha,
            "payload": payload, "transport_allowed": False, "publication_allowed": False,
            "scientific_admission": False, "production_authority": False}
    return {**body, "preview_sha256": sha(body)}


def _check(schema, value):
    """Strict subset used by the original schema; unknown keywords fail closed."""
    allowed = {"type", "properties", "required", "additionalProperties", "items", "minItems", "maxItems",
               "enum", "const", "minimum", "maximum"}
    if set(schema) - allowed:
        raise ValueError("UNSUPPORTED_SCHEMA_KEYWORD")
    types = {"object": dict, "array": list, "string": str, "integer": int, "null": type(None)}
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if not any(type(value) is types[k] for k in kinds):
        raise ValueError("SCHEMA_TYPE")
    if "const" in schema and value != schema["const"] or "enum" in schema and value not in schema["enum"]:
        raise ValueError("SCHEMA_VALUE")
    if isinstance(value, dict):
        props = schema["properties"]
        if set(schema["required"]) - set(value) or schema.get("additionalProperties") is not False or set(value) - set(props):
            raise ValueError("SCHEMA_KEYS")
        for k, v in value.items():
            _check(props[k], v)
    elif isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            raise ValueError("SCHEMA_LENGTH")
        for v in value:
            _check(schema["items"], v)
    elif type(value) is int and not schema.get("minimum", value) <= value <= schema.get("maximum", value):
        raise ValueError("SCHEMA_RANGE")


def accept_fixture(producer, input_value, expected_sha, task_cfg, preview, output, bound_preview_sha):
    """Accept only a detached fixture; bind original request and full response schema."""
    if sha(preview) != sha(prepare(producer, input_value, expected_sha, task_cfg)) or bound_preview_sha != preview["preview_sha256"]:
        raise ValueError("PREVIEW_BINDING")
    _check(preview["payload"]["text"]["format"]["schema"], output)
    legacy = deepcopy(output)
    legacy.pop("forward_conviction")
    legacy["contract"] = LEGACY
    producer.validate_model_output(legacy)
    result = project(input_value, expected_sha, output)
    return {**result, "status": "OFFLINE_FIXTURE_ONLY", "preview_sha256": bound_preview_sha,
            "transport_allowed": False, "publication_allowed": False}
