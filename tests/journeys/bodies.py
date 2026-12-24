"""A request that the description of the application accepts, so that what answers is the permission check and not the check of the form."""
import hashlib
import re

ID, OTHER_ID = "01a2a680-ce3c-76f2-b3a5-9ded9bdf1bbf", "01a2a681-1e02-75f6-8b1a-849dbc26a957"
SAMPLES = (ID, "a" * 64, "abc", "2027-01-05", "08:00", "2026-1", "2026-2027", "1", "A1", "a-b", "a.b", "12345678", "HK1", "a" * 40)
FORMATS = {"uuid": ID, "date-time": "2027-01-05T08:00:00+07:00", "date": "2027-01-05", "time": "08:00:00"}
# Forms with a rule between their fields, which a description does not say.
RULED = {
    "/v1/knowledge/platform/schedules": {"expires_at": "2027-01-06T08:00:00+07:00", "expected_original_sha256": "a" * 64},
    "/v1/knowledge/platform/intakes/{intake_id}/metadata": {"metadata": {
        "title": "Quy chế", "owner_unit": "Phòng Đào tạo", "canonical_uri": "urn:example:1", "programs": ["ALL"], "audiences": ["STUDENT"]}},
    "/v1/knowledge/platform/corrections/{correction_id}/reviews": {"verdict": "REJECTED"},
    "/v1/knowledge/platform/edition-relations/decisions": {"relation_id": ID, "to_edition": OTHER_ID, "witness": {
        "artifact_id": ID, "artifact_sha256": "a" * 64, "locator": {"page": 1}, "verbatim": "Điều 1", "text_sha256": hashlib.sha256("Điều 1".encode()).hexdigest()}},
}


def text(schema):
    if schema.get("format") in FORMATS:
        return FORMATS[schema["format"]]
    least, most = schema.get("minLength", 0), schema.get("maxLength", 10**6)
    if pattern := schema.get("pattern"):
        return next(sample for sample in SAMPLES if re.search(pattern, sample) and least <= len(sample) <= most)
    return "a" * min(max(least, 10), most)


def example(schema, shared):
    """One value of a JSON schema: required fields only, the first choice of a list."""
    if "$ref" in schema:
        return example(shared[schema["$ref"].rsplit("/", 1)[1]], shared)
    if "const" in schema or "enum" in schema:
        return schema.get("const", schema.get("enum", [None])[0])
    for either in ("anyOf", "oneOf", "allOf"):
        if either in schema:
            return example(next(choice for choice in schema[either] if choice.get("type") != "null"), shared)
    kind = schema.get("type")
    if kind == "object":
        return {name: example(schema["properties"][name], shared) for name in schema.get("required", [])}
    if kind == "array":
        return [example(schema.get("items", {}), shared) for _ in range(schema.get("minItems", 0))]
    if kind in ("integer", "number"):
        return max(schema.get("minimum", 1), schema.get("exclusiveMinimum", 0) + 1)
    return {"boolean": True, "string": text(schema)}.get(kind, "a")


def fitting(document, path, method):
    """(address, keyword arguments of the request) for one operation of the description."""
    operation, shared = document["paths"][path][method], document["components"]["schemas"]
    address, request = path, {"params": {}, "headers": {"Idempotency-Key": "a" * 16}}
    for parameter in operation.get("parameters", []):
        value = str(example(parameter["schema"], shared))
        if parameter["in"] == "path":
            address = address.replace("{" + parameter["name"] + "}", value)
        elif parameter.get("required"):
            request["params" if parameter["in"] == "query" else "headers"][parameter["name"]] = value
    content = operation.get("requestBody", {}).get("content", {})
    if "application/json" in content:
        request["json"] = example(content["application/json"]["schema"], shared)
        if path in RULED:
            request["json"] |= RULED[path]
    elif "multipart/form-data" in content:
        form = content["multipart/form-data"]["schema"]
        form = shared[form["$ref"].rsplit("/", 1)[1]] if "$ref" in form else form
        fields = {name: form["properties"][name] for name in form.get("required", [])}
        files = {name for name, field in fields.items() if field.get("format") == "binary" or "contentMediaType" in field}
        request["files"] = {name: ("a.pdf", b"%PDF-1.4", "application/pdf") for name in files}
        request["data"] = {name: str(example(field, shared)) for name, field in fields.items() if name not in files}
    return address, request
