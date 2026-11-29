"""The tool layer: what the model is allowed to call.

Each tool has four parts:
- name + description: what the model reads to decide when to use it.
  The description is a prompt. Say when to use the tool, not only what it does.
- input_schema: JSON Schema for the arguments. The model must fill it in.
- permission + is_write: used by guardrails (filtering, approval) before the call.
- handler: plain Python that calls the platform API.

This one registry feeds both the in-process agent (agent.py) and the MCP
server (mcp_server.py). That is the point of MCP: define tools once, and any
MCP client (Claude Desktop, Claude Code, your own agent) can use them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .platform import READ, WRITE_CONFIG, WRITE_CONTENT, BO_PROPERTY_TYPES, Platform, User


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict
    permission: str
    is_write: bool
    handler: Callable[[Platform, User, dict], Any]

    def to_api(self) -> dict:
        """The shape the Claude Messages API expects in `tools=[...]`."""
        return {"name": self.name, "description": self.description, "input_schema": self.input_schema}


def _schema(properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties or {}, "required": required or [],
            "additionalProperties": False}


STR = {"type": "string"}

TOOLS: list[Tool] = [
    # --- reads -----------------------------------------------------------------
    Tool(
        name="list_info_models",
        description="List the info models (document types such as protocol or CSR) with their IDs. "
                    "Use this first when the user names an info model so you can find its ID.",
        input_schema=_schema(),
        permission=READ, is_write=False,
        handler=lambda p, u, a: p.list_info_models(u),
    ),
    Tool(
        name="get_info_model",
        description="Get one info model with all of its business object (BO) properties.",
        input_schema=_schema({"info_model_id": {**STR, "description": "For example IM-1"}},
                             ["info_model_id"]),
        permission=READ, is_write=False,
        handler=lambda p, u, a: p.get_info_model(u, **a),
    ),
    Tool(
        name="list_templates",
        description="List document templates and the info model each one is based on.",
        input_schema=_schema(),
        permission=READ, is_write=False,
        handler=lambda p, u, a: p.list_templates(u),
    ),
    Tool(
        name="list_folders",
        description="List folders in the document navigator with their IDs and paths.",
        input_schema=_schema(),
        permission=READ, is_write=False,
        handler=lambda p, u, a: p.list_folders(u),
    ),
    Tool(
        name="search_documents",
        description="Search documents in the navigator by text in the title or description, "
                    "optionally inside one folder. Leave both empty to list all documents.",
        input_schema=_schema({"query": {**STR, "description": "Text to match; empty matches all"},
                              "folder_id": {**STR, "description": "Optional folder ID, e.g. FLD-1"}}),
        permission=READ, is_write=False,
        handler=lambda p, u, a: p.search_documents(u, **a),
    ),
    Tool(
        name="list_libraries",
        description="List content libraries with their reusable components.",
        input_schema=_schema(),
        permission=READ, is_write=False,
        handler=lambda p, u, a: p.list_libraries(u),
    ),
    Tool(
        name="get_audit_settings",
        description="Get the platform audit trail settings.",
        input_schema=_schema(),
        permission=READ, is_write=False,
        handler=lambda p, u, a: p.get_audit_settings(u),
    ),
    Tool(
        name="list_connector_instances",
        description="List integration connector instances (e.g. Veeva Vault, SharePoint) with "
                    "their status and last error. Use this to diagnose sync problems.",
        input_schema=_schema(),
        permission=READ, is_write=False,
        handler=lambda p, u, a: p.list_connectors(u),
    ),
    # --- writes ----------------------------------------------------------------
    Tool(
        name="create_bo_property",
        description="Add a business object (BO) property to an info model. Changes the schema for "
                    "every document of that type, so confirm the info model ID first.",
        input_schema=_schema(
            {"info_model_id": STR,
             "name": {**STR, "description": "Display name, e.g. 'Sponsor Name'"},
             "data_type": {"type": "string", "enum": BO_PROPERTY_TYPES},
             "required": {"type": "boolean"},
             "picklist_values": {"type": "array", "items": STR,
                                 "description": "Only for data_type 'picklist'"}},
            ["info_model_id", "name", "data_type", "required"]),
        permission=WRITE_CONFIG, is_write=True,
        handler=lambda p, u, a: p.create_bo_property(u, **a),
    ),
    Tool(
        name="create_library",
        description="Create an empty content library. Returns its new ID.",
        input_schema=_schema({"name": STR, "description": STR}, ["name", "description"]),
        permission=WRITE_CONTENT, is_write=True,
        handler=lambda p, u, a: p.create_library(u, **a),
    ),
    Tool(
        name="add_component_to_library",
        description="Add a reusable text component to an existing library.",
        input_schema=_schema({"library_id": STR, "name": STR, "content": STR},
                             ["library_id", "name", "content"]),
        permission=WRITE_CONTENT, is_write=True,
        handler=lambda p, u, a: p.add_component(u, **a),
    ),
    Tool(
        name="create_document_from_template",
        description="Create a new draft document from a template inside a navigator folder.",
        input_schema=_schema({"template_id": STR, "folder_id": STR, "title": STR},
                             ["template_id", "folder_id", "title"]),
        permission=WRITE_CONTENT, is_write=True,
        handler=lambda p, u, a: p.create_document(u, **a),
    ),
    Tool(
        name="update_audit_settings",
        description="Change audit trail settings. Only change the fields the user asked for.",
        input_schema=_schema({"enabled": {"type": "boolean"},
                              "retention_days": {"type": "integer", "minimum": 365},
                              "log_reads": {"type": "boolean"}}),
        permission=WRITE_CONFIG, is_write=True,
        handler=lambda p, u, a: p.update_audit_settings(u, **a),
    ),
]

TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def tools_for(user: User) -> list[Tool]:
    """Least privilege: the model only sees tools this user may use.

    A viewer's agent never even learns that write tools exist. The platform
    still checks again on every call (defense in depth).
    """
    return [t for t in TOOLS if user.can(t.permission)]


_JSON_TYPES = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict}


def validate_args(tool: Tool, args: Any) -> list[str]:
    """Check model-supplied arguments against the schema. Returns a list of problems.

    The model usually gets this right, but "usually" is not enough before a write.
    (The API's `strict: true` option can also guarantee schema-valid inputs.)
    """
    if not isinstance(args, dict):
        return ["arguments must be a JSON object"]
    schema = tool.input_schema
    props = schema["properties"]
    problems = [f"missing required argument '{k}'" for k in schema["required"] if k not in args]
    for key, value in args.items():
        if key not in props:
            problems.append(f"unknown argument '{key}'")
            continue
        spec = props[key]
        expected = _JSON_TYPES[spec["type"]]
        # bool is a subclass of int in Python, so reject it explicitly for integers.
        if not isinstance(value, expected) or (expected is int and isinstance(value, bool)):
            problems.append(f"'{key}' must be of type {spec['type']}")
        elif "enum" in spec and value not in spec["enum"]:
            problems.append(f"'{key}' must be one of {spec['enum']}")
        elif "minimum" in spec and value < spec["minimum"]:
            problems.append(f"'{key}' must be >= {spec['minimum']}")
    return problems
