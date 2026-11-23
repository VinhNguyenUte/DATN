from typing import Any

from pydantic import BaseModel


def tool_spec(name: str, description: str, args_model: type[BaseModel]) -> dict[str, Any]:
    """Tool theo định dạng OpenAI; JSON Schema sinh từ chính model Pydantic dùng để validate -> 1 nguồn sự thật."""
    return {"type": "function", "function": {"name": name, "description": description, "parameters": json_schema(args_model)}}


def json_schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:  # inline $ref: tương thích rộng hơn giữa các nhà cung cấp
                return walk(defs[node["$ref"].rsplit("/", 1)[-1]])
            return {k: walk(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    out = walk(schema)
    out.setdefault("type", "object")
    out.setdefault("properties", {})
    return out
