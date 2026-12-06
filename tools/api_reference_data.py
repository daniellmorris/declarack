"""Maintained HTTP descriptions; paths and methods come from the Flask application.

Bodies list accepted fields, not an exhaustive nested configuration schema.
Operation-specific contracts remain supplied by the running installation.
"""

# endpoint: (summary, request fields, response description)
ENDPOINTS = {
    'authentication.session_info': ('Discover the current session', '', 'authenticated, demo; authenticated sessions also include user, csrf_token, capabilities and authorization_revision.'),
    'authentication.login': ('Sign in and set the session cookie', 'username:string!, password:string!', 'Authenticated session snapshot plus a Set-Cookie header. No API key or Basic Auth flow.'),
    'authentication.logout': ('Revoke this session', '', 'ok: true; clears the session cookie.'),
    'authentication.role_catalog': ('List assignable roles and permitted operations', '', 'roles, can_manage and per-target catalog; filtered to caller grants.'),
    'authentication.users': ('List local accounts', '', 'users, current_user_id and can_manage; each account includes manageable.'),
    'authentication.account_activity': ('Read account activity', '', 'events array.'),
    'authentication.create_user': ('Create a local account', 'username:string!, password:string!, roles:array', 'user object. Omitted roles default to Administrator; specify roles explicitly. Delegation restrictions apply; HTTP 201.'),
    'authentication.update_user': ('Change an account or its assignments', 'password:string, disabled:boolean, roles:array', 'user object. Account changes may revoke sessions; last-administrator and delegation rules apply.'),
    'authentication.revoke_user': ('Revoke an account’s sessions', '', 'ok: true. Delegation and self-management restrictions apply.'),
    'configured_targets': ('Discover permitted targets and UI definitions', '', 'Targets, their enabled views/pages and operation input schemas; environments, global pages, batches and installation capabilities. Filtered to the caller.'),
    'dashboard_settings': ('Read or save system configuration', 'yaml:string!, revision:string!', 'GET returns the saved configuration snapshot including revision and source metadata. PUT saves supported edits; saving and activation are separate.'),
    'configuration_editor.role_templates': ('List adapter role templates', '', 'Roles, templates, eligible targets, files, revision and editability.'),
    'configuration_editor.role_template_review': ('Prepare a role-template draft', 'revision:string!, template:string!, id:string!, label:string!, targets:array!, path:string', 'draft and review objects; save draft fields plus review.digest through changes/save. Does not assign users or activate grants.'),
    'configuration_editor.credentials': ('List credential profile editing metadata', '', 'Credential profiles, references, revision, ownership and editability. Administrator-only configuration material.'),
    'configuration_editor.credential_review': ('Prepare a credential-profile draft', 'revision:string!, id:string!, create:boolean, remove:boolean, profile:object, path:string', 'draft and review objects; save draft fields plus review.digest through changes/save. Referenced profiles cannot be removed.'),
    'configuration_editor.environments': ('List environment editing metadata', '', 'Environments, targets, pages, batches, files, revision and editability.'),
    'configuration_editor.environment_review': ('Prepare an environment draft', 'revision:string!, id:string!, create:boolean, environment:object!, path:string', 'draft and review objects; save draft fields plus review.digest through changes/save. Does not activate navigation changes.'),
    'configuration_editor.review': ('Validate and review a configuration draft', 'revision:string!, yaml:string!, path:string, existing:boolean', 'valid, digest, revision, path, existing, source_diff, effective_diff, sections, warnings and merged_yaml. No save or activation.'),
    'configuration_editor.save': ('Save the exact reviewed draft', 'revision:string!, yaml:string!, digest:string!, path:string, existing:boolean', 'Saved configuration snapshot and message. Recomputes the review and rejects a stale digest; does not activate the revision.'),
    'configuration_editor.revisions': ('List configuration history', '', 'supported, revisions and limit; provider support varies.'),
    'configuration_editor.compare': ('Compare a history snapshot with current configuration', '', 'Source/effective differences and restoration metadata; optional path query selects a file.'),
    'configuration_editor.draft': ('Restore history into an editable draft', 'path:string', 'Draft YAML and current revision for review. Does not save or activate.'),
    'reload_settings': ('Activate saved configuration', 'revision:string!', 'ok, revision and message. Local file/folder-backed workflow; authentication changes require restart.'),
    'import_configuration': ('Review or activate an explicit source import', 'revision:string!, digest:string', 'review returns source_revision, digest and warnings. activate requires the reviewed digest and imports source documents into the database.'),
    'export_configuration': ('Export saved configuration documents', '', 'files array of path/yaml pairs and revision; not a database or credentials-file backup.'),
    'publish_configuration': ('Publish saved configuration to its source', 'revision:string!', 'Provider-specific publication result. Publication is not activation; source capabilities vary.'),
    'integration_catalog': ('List configuration setup presets', '', 'Integration templates and editable destination metadata.'),
    'setup_integration': ('Preview, test or save an integration', 'revision:string!, template:string!, values:object!, environment:string, digest:string, path:string', 'preview returns yaml, path, digest, target_id and revision; test returns ok/message; save requires digest and creates configuration documents without activating them.'),
    'validate_new_configuration_file': ('Validate a new or existing folder document', 'revision:string!, path:string!, yaml:string!, existing:boolean', 'ok: true. Requires folder-backed configuration; validates the effective merge.'),
    'create_configuration_file': ('Create a configuration document', 'revision:string!, path:string!, yaml:string!', 'Updated saved snapshot. Requires folder-backed configuration; no activation.'),
    'update_configuration_file': ('Update a configuration document', 'revision:string!, path:string!, yaml:string!', 'Updated saved snapshot. Requires folder-backed configuration; no activation.'),
    'bulk_action': ('Preview or run a configured bulk action', 'operation:string!, keys:array!, inputs:object, confirmed:boolean, digest:string', 'preview returns digest, eligible, selected and confirmation; run requires confirmed=true and matching digest, then returns run_id/status.'),
    'list_operation_runs': ('List durable operation runs', '', 'runs array. Includes status, steps, recovery, metadata and bounded results.'),
    'operation_run': ('Read an operation run', '', 'One run record. Poll until completed, failed or interrupted; a successful HTTP read does not mean the run succeeded.'),
    'run_batch': ('Run an operation across selected targets', 'targets:array, inputs:object, confirmed:boolean', 'results, passed and failed. Each target has its own outcome; confirmed=true is required when configured.'),
    'notification_preview': ('Preview a notification message without sending', 'check:string, state:string, defaults:object, template:object', 'Rendered title and body with sample variables. Does not enqueue delivery, mutate check state or read provider credentials.'),
    'configuration_editor.notification_template_review': ('Prepare notification template defaults or a check override', 'revision:string!, check:string, template:object!, base_url:string, path:string', 'draft and review objects. Omit check for installation defaults. Save with the review digest and activate separately.'),
    'notification_status': ('Read notification delivery status', '', 'Active destination labels and enabled flags, plus the latest 100 deliveries. Excludes destination URLs and mounted secret paths.'),
    'notification_test': ('Queue a test notification', '', 'id and message for a queued test to an enabled active destination; delivery is asynchronous and retried independently of checks.'),
    'configuration_editor.notifications': ('Read notification destination configuration', '', 'Saved destination profiles, source owners, configuration revision and check routing. Inline URLs may contain secrets; Administrator only.'),
    'configuration_editor.notification_review': ('Prepare a notification destination draft', 'revision:string!, id:string!, create:boolean, remove:boolean, profile:object, path:string', 'draft and review objects; save draft fields plus review.digest through changes/save, then activate separately. Referenced destinations cannot be removed.'),
    'configuration_editor.notification_routing_review': ('Prepare check notification routing', 'revision:string!, check:string!, notify:array!', 'draft and review objects for one check notification list. Review/save/activation follow the normal configuration workflow.'),
    'checks_status': ('Read scheduled check status', '', 'checks status collection, including persisted observations.'),
    'check_details': ('Read a check and its history', '', 'Check status with history; see the checks guide for scheduling and retention.'),
    'check_action': ('Run, pause or resume a scheduled check', '', 'Updated check status. A failed check can be returned in an HTTP 200 response.'),
    'validate_settings': ('Validate a configuration document', 'yaml:string!', 'ok: true; no save or activation.'),
    'test_settings': ('Test configured connections from a draft', 'yaml:string!, target:string', 'Without target: ok, passed, failed and results with per-target ok/message. With target: that target’s probe response. Does not save or activate.'),
    'run_configured_operation': ('Execute a named operation on a target', '*', 'result envelope containing the operation-defined JSON value. Long-running plans may return result.run_id and result.status.'),
}

ACTIONS = {
    'import_configuration': ['review', 'activate'],
    'setup_integration': ['preview', 'test', 'save'],
    'bulk_action': ['preview', 'run'],
    'check_action': ['run', 'pause', 'resume'],
}
