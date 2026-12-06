"""Configuration editor HTTP boundary; the host owns active configuration state."""
from flask import Blueprint, request

from backend.api_support import ApiError, json_body
from backend.configuration.editor import ConfigurationEditor
from backend.configuration.history import ConfigurationHistory
from backend.configuration.managed import local_settings


def editor_routes(get_settings, get_dashboard, lock, get_data):
    app=Blueprint('configuration_editor',__name__)
    def editor():
        settings,dashboard=get_settings(),get_dashboard()
        if settings is None or dashboard is None:raise ApiError('Configuration editing is unavailable.',404)
        return ConfigurationEditor(settings,dashboard,ConfigurationHistory(get_data()))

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
