"""Configuration editor HTTP boundary; the host owns active configuration state."""
from flask import Blueprint, request

from backend.api_support import ApiError, json_body
from backend.configuration.connections import ConnectionEditor
from backend.configuration.editor import ConfigurationEditor, activation_preview
from backend.configuration.history import ConfigurationHistory
from backend.configuration.managed import local_settings


def editor_routes(get_settings, get_dashboard, lock, get_data):
    app=Blueprint('configuration_editor',__name__)
    def editor():
        settings,dashboard=get_settings(),get_dashboard()
        if settings is None or dashboard is None:raise ApiError('Configuration editing is unavailable.',404)
        return ConfigurationEditor(settings,dashboard,ConfigurationHistory(get_data()))

    @app.get("/api/v1/settings/activation-preview/<revision>")
    def preview_activation(revision):
        with lock:
            return activation_preview(editor().settings, revision)

    @app.get("/api/v1/settings/activation-preview/<revision>/diff")
    def activation_diff(revision):
        with lock:
            return activation_preview(editor().settings, revision, include_diff=True)

    @app.get("/api/v1/settings/connections/<target_id>")
    def target_connection(target_id):
        with lock:
            return ConnectionEditor(editor(), target_id).catalog()

    @app.post("/api/v1/settings/connections/<target_id>/review")
    def review_target_connection(target_id):
        with lock:
            return ConnectionEditor(editor(), target_id).draft(json_body())

    @app.post("/api/v1/settings/connections/<target_id>/test-draft")
    def test_target_connection_draft(target_id):
        from backend.ssh_transport import isolated_tunnels

        with lock:
            service = ConnectionEditor(editor(), target_id)
            candidate = service.candidate(service.draft(json_body())["review"])
        with isolated_tunnels():
            return candidate.probe(target_id)

    @app.post("/api/v1/settings/connections/<target_id>/test")
    def test_target_connection(target_id):
        from backend.ssh_transport import isolated_tunnels

        dashboard = get_dashboard()
        if dashboard is None:
            raise ApiError("Configuration is unavailable.", 404)
        with isolated_tunnels():
            return dashboard.probe(target_id)

    @app.get('/api/v1/settings/notification-setup')
    def notification_setup():
        from backend.configuration.notification_setup import NotificationSetup
        with lock:return NotificationSetup(editor()).catalog()

    @app.post('/api/v1/settings/notification-setup/<action>')
    def notification_setup_action(action):
        from backend.configuration.notification_setup import NotificationSetup
        from backend.configuration.notifications import NotificationEditor
        with lock:
            if action == 'form':return NotificationSetup(editor()).form(json_body())
            if action != 'review':raise ApiError('Unknown destination setup action.',404)
            body=json_body()
            result=NotificationEditor(editor()).draft(body)
            profile={**body['profile'],'url':body['profile']['url'] if 'file' in body['profile']['url'] else {'value':'[credential-bearing URL hidden]'}}
            return {**result,'changes':{'before':None,'after':{'id':body['id'],**profile},'warnings':['Credentials are saved in configuration history and exports. Use a mounted secret file to keep URL contents external. Saving does not activate the destination or route checks.']}}

    @app.get('/api/v1/settings/checks')
    def checks():
        from backend.configuration.checks import CheckEditor
        with lock:return CheckEditor(editor()).catalog(request.args.get('id'))

    @app.post('/api/v1/settings/checks/<action>')
    def check_form(action):
        from backend.configuration.checks import CheckEditor
        if action not in ('options','form','review','test'):raise ApiError('Unknown check setup action.',404)
        with lock:service=CheckEditor(editor())
        if action == 'test':return service.test(json_body())
        with lock:return {'options': service.options, 'form': service.form, 'review': service.draft}[action](json_body())

    @app.get('/api/v1/settings/role-templates')
    def role_templates():
        from backend.configuration.role_templates import RoleTemplateEditor
        with lock:return RoleTemplateEditor(editor()).catalog()

    @app.post('/api/v1/settings/role-templates/review')
    def role_template_review():
        from backend.configuration.role_templates import RoleTemplateEditor
        with lock:return RoleTemplateEditor(editor()).draft(json_body())

    @app.get('/api/v1/settings/notifications')
    def notifications():
        from backend.configuration.notifications import NotificationEditor
        with lock:return NotificationEditor(editor()).catalog()

    @app.post('/api/v1/settings/notifications/review')
    def notification_review():
        from backend.configuration.notifications import NotificationEditor
        with lock:return NotificationEditor(editor()).draft(json_body())

    @app.post('/api/v1/settings/notifications/routing/review')
    def notification_routing_review():
        from backend.configuration.notifications import NotificationEditor
        with lock:return NotificationEditor(editor()).routing(json_body())

    @app.post("/api/v1/settings/notifications/destination-routing/<action>")
    def notification_destination_routing(action):
        from backend.configuration.notifications import NotificationEditor

        if action not in ("review", "save"):
            raise ApiError("Unknown destination routing action.", 404)
        with lock:
            return NotificationEditor(editor()).destination_routing(json_body(), save=action == "save")

    @app.post('/api/v1/settings/notifications/templates/review')
    def notification_template_review():
        from backend.configuration.notifications import NotificationEditor
        with lock:return NotificationEditor(editor()).templates(json_body())

    @app.get('/api/v1/settings/credentials')
    def credentials():
        from backend.configuration.credentials import CredentialEditor
        with lock:return CredentialEditor(editor()).catalog()

    @app.post('/api/v1/settings/credentials/review')
    def credential_review():
        from backend.configuration.credentials import CredentialEditor
        with lock:return CredentialEditor(editor()).draft(json_body())

    @app.get('/api/v1/settings/environments')
    def environments():
        from backend.configuration.environments import EnvironmentEditor
        with lock:return EnvironmentEditor(editor()).catalog()

    @app.post('/api/v1/settings/environments/review')
    def environment_review():
        from backend.configuration.environments import EnvironmentEditor
        with lock:return EnvironmentEditor(editor()).draft(json_body())

    @app.post('/api/v1/settings/review')
    def review():
        with lock:return editor().review(json_body())

    @app.post('/api/v1/settings/changes/save')
    def save():
        with lock:return editor().save(json_body())

    @app.get('/api/v1/settings/history')
    def revisions():
        service=editor()
        local=local_settings(service.settings)
        return {'supported':local,'revisions':service.history.list(service.settings) if local else [],'limit':service.history.limit}

    @app.get('/api/v1/settings/history/<snapshot_id>/compare')
    def compare(snapshot_id):
        with lock:
            service=editor()
            if not local_settings(service.settings):raise ApiError('Local history is unavailable for this storage provider.',409)
            return service.history.compare(service.settings,snapshot_id,request.args.get('path'))

    @app.post('/api/v1/settings/history/<snapshot_id>/draft')
    def draft(snapshot_id):
        service=editor()
        if not local_settings(service.settings):raise ApiError('Local history is unavailable for this storage provider.',409)
        return service.history.draft(service.settings,snapshot_id,json_body().get('path'))
    return app
