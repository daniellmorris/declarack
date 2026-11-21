"""Legacy URLs mapped onto the same services as configured operations."""

from flask import Blueprint, request

from backend.api_support import json_body


def legacy_routes(resources, stacks, jobs):
    app = Blueprint("docker_legacy", __name__)
    app.add_url_rule("/api/state", view_func=resources.state)
    app.add_url_rule("/api/networks", view_func=resources.networks)
    app.add_url_rule("/api/networks/<network_id>", view_func=resources.network_detail)
    app.add_url_rule("/api/<kind>/<item_id>/logs", view_func=resources.logs)
    app.add_url_rule("/api/stacks", view_func=stacks.stack_sources)

    @app.post("/api/<kind>/<item_id>/<action>")
    def update(kind, item_id, action):
        return resources.update(kind, item_id, action, json_body())

    @app.route("/api/resources/<kind>", methods=["GET", "POST"])
    def inventory(kind):
        return resources.resources(
            kind, json_body() if request.method == "POST" else None
        )

    @app.route("/api/resources/<kind>/<item_id>", methods=["GET", "DELETE"])
    def resource(kind, item_id):
        return resources.resource(kind, item_id, remove=request.method == "DELETE")

    @app.put("/api/stacks/<name>")
    def save_stack(name):
        return stacks.save_stack(name, json_body())

    @app.post("/api/stacks/<name>/<operation>")
    def stack_operation(name, operation):
        return stacks.stack_operation(name, operation, request.get_json(silent=True))

    @app.post("/api/node-jobs/<node_id>/<operation>")
    def node_job(node_id, operation):
        return jobs.node_job(node_id, operation, request.get_json(silent=True))

    return app
