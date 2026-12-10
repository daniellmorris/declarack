"""Stateless JSON Streamable HTTP transport, limited to reviewed configuration."""

import json

from flask import Blueprint, g, jsonify, request

from backend.api_support import ApiError, json_body
from backend.auth.http import same_origin
from backend.auth.mcp_tokens import Tokens
from backend.auth.policy import administrator
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.history import ConfigurationHistory
from backend.errors import ConfigError, OperationError
from backend.identity import current_actor
from backend.mcp.guidance import INSTRUCTIONS, guidance, read_resource, resources

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
DRAFT = {
    "revision": {"type": "string"},
    "path": {"type": "string"},
    "yaml": {"type": "string"},
    "existing": {"type": "boolean"},
}


def tool(name, description, scope, properties=None, required=None):
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties or {},
            "required": required or [],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": scope == "read" or name == "configuration_review",
            "destructiveHint": name in ("configuration_save", "configuration_activate"),
            "openWorldHint": name in ("configuration_save", "configuration_activate"),
        },
        "_scope": scope,
    }


TOOLS = [
    tool(
        "configuration_guidance",
        "Get authoring instructions, maintained references, examples and suggested next steps.",
        "read",
    ),
    tool(
        "configuration_read",
        "Read saved server configuration files and revisions. May expose inline secrets. Saved and active revisions can differ.",
        "read",
    ),
    tool(
        "configuration_review",
        "Validate a proposed file against the complete merge. Return source/effective diffs, warnings and a digest; no save or activation.",
        "configure",
        DRAFT,
        ["revision", "yaml"],
    ),
    tool(
        "configuration_save",
        "Save the exact reviewed file after the user approves its diff. Requires its revision and digest. Does not activate.",
        "configure",
        {**DRAFT, "digest": {"type": "string"}},
        ["revision", "yaml", "digest"],
    ),
    tool(
        "configuration_activate",
        "Activate saved configuration only after separate user approval. Requires the latest saved revision. Does not save a draft.",
        "activate",
        {"revision": {"type": "string"}},
        ["revision"],
    ),
]


def install_mcp(
    app, get_accounts, get_dashboard, get_settings, get_data, lock, activate, is_demo
):
    routes = Blueprint("mcp", __name__)

    def tokens():
        if is_demo():
            raise ApiError("MCP connections are unavailable in demo mode.", 409)
        return Tokens(get_accounts())

    @routes.get("/api/v1/settings/mcp")
    def settings():
        if is_demo():
            return {
                "available": False,
                "tokens": [],
                "message": "The browser demo cannot accept external MCP connections.",
            }
        return {
            "available": True,
            "endpoint": "/mcp",
            "transport": "Streamable HTTP",
            "authentication": "Bearer token",
            "tokens": tokens().list(g.principal),
        }

    @routes.post("/api/v1/settings/mcp/tokens")
    def create_token():
        return tokens().create(g.principal, json_body()), 201

    @routes.delete("/api/v1/settings/mcp/tokens/<identifier>")
    def revoke_token(identifier):
        tokens().revoke(g.principal, identifier)
        return {"ok": True}

    def authenticate():
        same_origin()
        auth = request.headers.get("Authorization", "")
        principal, user, scopes = tokens().authenticate(
            auth[7:] if auth.lower().startswith("bearer ") else None
        )
        # Reject stale active policy just as the browser's authorization boundary does.
        get_dashboard()
        g.mcp_principal = principal
        g.mcp_scopes = scopes
        g.actor_token = current_actor.set(
            {**{k: user[k] for k in ("id", "username", "role")}, "transport": "mcp"}
        )

    def require(scope):
        user = get_accounts().current(g.mcp_principal)
        if scope not in g.mcp_scopes or not administrator(user):
            raise OperationError(
                "This MCP token does not grant " + scope + " access.", 403
            )

    def dispatch(method, params):
        if method == "initialize":
            return {
                "protocolVersion": params.get("protocolVersion")
                if params.get("protocolVersion") in VERSIONS
                else VERSIONS[0],
                "serverInfo": {"name": "Declarack", "version": "1.0"},
                "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                "instructions": INSTRUCTIONS,
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {
                "tools": [
                    {k: v for k, v in item.items() if k != "_scope"}
                    for item in TOOLS
                    if item["_scope"] in g.mcp_scopes
                ]
            }
        if method == "resources/list":
            require("read")
            return {"resources": resources()}
        if method == "resources/templates/list":
            return {"resourceTemplates": []}
        if method == "resources/read":
            require("read")
            text, mime = read_resource(params.get("uri"))
            return {
                "contents": [{"uri": params["uri"], "mimeType": mime, "text": text}]
            }
        if method == "prompts/list":
            return {
                "prompts": [
                    {
                        "name": "setup",
                        "description": "Guide setup or suggest the next useful configuration change.",
                    }
                ]
            }
        if method == "prompts/get":
            require("read")
            if params.get("name") != "setup":
                raise OperationError("Unknown prompt.")
            return {
                "description": "Configure Declarack with AI",
                "messages": [
                    {
                        "role": "user",
                        "content": {
                            "type": "text",
                            "text": INSTRUCTIONS
                            + "\nStart by reading configuration_guidance and configuration_read; help me choose a useful next step.",
                        },
                    }
                ],
            }
        if method != "tools/call":
            return None
        definition = next((t for t in TOOLS if t["name"] == params.get("name")), None)
        if not definition:
            raise OperationError("Unknown configuration tool.")
        try:
            require(definition["_scope"])
            arguments = params.get("arguments", {})
            schema = definition["inputSchema"]
            if (
                not isinstance(arguments, dict)
                or set(arguments) - set(schema["properties"])
                or set(schema["required"]) - set(arguments)
            ):
                raise OperationError("Provide the declared tool arguments only.")
            for key, value in arguments.items():
                expected = (
                    bool if schema["properties"][key]["type"] == "boolean" else str
                )
                if type(value) is not expected:
                    raise OperationError("Invalid argument type: " + key)
            with lock:
                require(definition["_scope"])
                settings, dashboard = get_settings(), get_dashboard()
                if settings is None or dashboard is None:
                    raise OperationError("Configuration is unavailable.", 409)
                name = definition["name"]
                if name == "configuration_guidance":
                    result = guidance(dashboard)
                elif name == "configuration_read":
                    current = settings.read()
                    result = {
                        k: current[k]
                        for k in (
                            "files",
                            "yaml",
                            "revision",
                            "active_revision",
                            "pending_activation",
                            "directory",
                            "editable",
                            "writable",
                            "creatable",
                            "provider",
                        )
                        if k in current
                    }
                elif name == "configuration_activate":
                    result = activate(arguments)
                else:
                    editor = ConfigurationEditor(
                        settings, dashboard, ConfigurationHistory(get_data())
                    )
                    result = (
                        editor.review(arguments)
                        if name == "configuration_review"
                        else editor.save(arguments)
                    )
            return {
                "content": [{"type": "text", "text": json.dumps(result)}],
                "structuredContent": result,
                "isError": False,
            }
        except (OperationError, ApiError, ConfigError) as error:
            return {"content": [{"type": "text", "text": str(error)}], "isError": True}

    @routes.route("/mcp", methods=["POST", "GET", "DELETE"])
    def endpoint():
        try:
            authenticate()
        except (OperationError, ApiError) as error:
            response = jsonify(error=str(error))
            response.status_code = error.status
            if error.status == 401:
                response.headers["WWW-Authenticate"] = 'Bearer realm="Declarack MCP"'
            return response
        if request.method != "POST":
            return "", 405, {"Allow": "POST"}
        if request.headers.get("MCP-Protocol-Version", "2025-03-26") not in VERSIONS:
            return jsonify(error="Unsupported MCP protocol version."), 400
        if not request.is_json:
            return jsonify(error="Use application/json."), 415
        accept = request.headers.get("Accept", "")
        if "application/json" not in accept or "text/event-stream" not in accept:
            return jsonify(error="Accept application/json and text/event-stream."), 406
        body = request.get_json(silent=True)
        if (
            not isinstance(body, dict)
            or body.get("jsonrpc") != "2.0"
            or not isinstance(body.get("method"), str)
            or not isinstance(body.get("params", {}), dict)
            or ("id" in body and (type(body["id"]) not in (str, int)))
        ):
            return jsonify(
                jsonrpc="2.0",
                id=None,
                error={"code": -32600, "message": "Invalid JSON-RPC request."},
            ), 400
        if "id" not in body:
            if body["method"] not in (
                "notifications/initialized",
                "notifications/cancelled",
            ):
                return "", 400
            return "", 202
        try:
            result = dispatch(body["method"], body.get("params", {}))
            if result is None:
                return jsonify(
                    jsonrpc="2.0",
                    id=body["id"],
                    error={"code": -32601, "message": "Method not found."},
                )
            return jsonify(jsonrpc="2.0", id=body["id"], result=result)
        except (OperationError, ApiError, ConfigError) as error:
            return jsonify(
                jsonrpc="2.0",
                id=body["id"],
                error={"code": -32602, "message": str(error)},
            )

    app.register_blueprint(routes)
