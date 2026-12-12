"""Generate the public API catalog and OpenAPI document from registered v1 routes.

Run with the backend development environment. --check never changes output files.
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.auth.store import COOKIE
from backend.server import app
from tools.api_reference_data import ACTIONS, ENDPOINTS

DESTINATION = ROOT / 'docs/site/api'
WRITES = {'POST', 'PUT', 'PATCH', 'DELETE'}
PUBLIC = {'authentication.session_info', 'authentication.login'}
ANONYMOUS_READS = {'configured_targets', 'checks_status', 'check_details', 'run_configured_operation'}
ERRORS = {
    '400': 'Invalid JSON, inputs or configuration.',
    '401': 'Missing, expired or revoked session.',
    '403': 'Missing action/CSRF header, cross-origin write, or insufficient permission.',
    '404': 'Unknown configured target, operation or resource; unavailable feature/provider.',
    '409': 'Stale revision/digest, unconfirmed action, state conflict or unsupported workflow.',
    '413': 'Request exceeds the application’s 1 MiB body limit.',
    '429': 'Login throttling.',
    '502': 'Upstream connection or execution failure.',
    '503': 'Authentication/storage unavailable, or active configuration must be reloaded.',
}


def access(endpoint):
    if endpoint in {'checks_status', 'check_details'}:
        return 'Administrator, or explicit anonymous check publication (filtered/redacted status and history only)'
    if endpoint == 'configured_targets':
        return 'Authenticated discovery filtered by grants, or explicitly enabled anonymous page/check metadata'
    if endpoint in PUBLIC:
        return 'Public session discovery/login'
    if endpoint in {'authentication.logout', 'authentication.role_catalog', 'configured_targets'}:
        return 'Authenticated; discovery is filtered by grants'
    if endpoint.startswith('authentication.'):
        return 'system.users.read for reads; system.users.manage for writes; delegation rules apply'
    if endpoint == 'run_configured_operation':
        return 'Configured target capability and operation grant; explicitly configured anonymous dashboard reads also allowed; some executors require Administrator'
    return 'Administrator (current HTTP authorization policy)'


def group(path):
    if '/auth/' in path or '/users' in path or path.endswith('/roles'):
        return 'Accounts and sessions'
    if '/settings' in path:
        return 'Configuration workflows'
    if '/notifications' in path:
        return 'Notifications'
    if '/checks' in path:
        return 'Checks'
    if '/runs' in path or '/bulk/' in path or '/batches/' in path:
        return 'Runs and multi-target execution'
    return 'Discovery and operations'


def body_schema(fields):
    if fields == '*':
        return {'type': 'object', 'additionalProperties': True,
                'description': 'Operation inputs directly at the JSON root, not inside inputs. Use the configured binding schema; exposed view/form calls publish input metadata through GET /api/v1/targets.'}
    schema = {'type': 'object', 'properties': {}, 'additionalProperties': True}
    required = []
    for field in fields.split(', ') if fields else []:
        name, kind = field.rstrip('!').split(':')
        schema['properties'][name] = {'type': kind}
        if kind == 'array':
            schema['properties'][name]['items'] = {'type': 'string'}
        if field.endswith('!'):
            required.append(name)
    if required:
        schema['required'] = required
    return schema


def documents():
    paths, rows, seen = {}, [], set()
    for rule in sorted(app.url_map.iter_rules(), key=lambda rule: rule.rule):
        if not rule.rule.startswith('/api/v1/'):
            continue
        if rule.endpoint not in ENDPOINTS:
            raise ValueError(f'Add API documentation for {rule.endpoint}: {rule.rule}')
        seen.add(rule.endpoint)
        title, fields, response = ENDPOINTS[rule.endpoint]
        path = re.sub(r'<(?:[^:>]+:)?([^>]+)>', r'{\1}', rule.rule)
        for method in sorted(rule.methods - {'HEAD', 'OPTIONS'}):
            parameters = []
            for name in sorted(rule.arguments):
                schema = {'type': 'string'}
                if name == 'action':
                    schema['enum'] = ACTIONS[rule.endpoint]
                parameters.append({'name': name, 'in': 'path', 'required': True, 'schema': schema})
            if rule.endpoint == 'configuration_editor.compare':
                parameters.append({'name': 'path', 'in': 'query', 'schema': {'type': 'string'}, 'description': 'Optional configuration document path.'})
            if rule.endpoint == 'configuration_editor.checks':
                parameters.append({'name': 'id', 'in': 'query', 'schema': {'type': 'string'}, 'description': 'Optional existing check ID to edit.'})
            if method in WRITES:
                parameters.append({'$ref': '#/components/parameters/Action'})
                if rule.endpoint not in PUBLIC:
                    parameters.append({'$ref': '#/components/parameters/' + ('OptionalCSRF' if rule.endpoint in ANONYMOUS_READS else 'CSRF')})
            success = '201' if rule.endpoint == 'authentication.create_user' else '200'
            result_schema = {'type': 'object', 'additionalProperties': True}
            if rule.endpoint == 'run_configured_operation':
                result_schema = {'type': 'object', 'required': ['result'], 'properties': {'result': {}}, 'additionalProperties': False}
            operation = {
                'operationId': rule.endpoint.replace('.', '_') + '_' + method.lower(),
                'tags': [group(path)], 'summary': title,
                'description': response + '\n\nAccess: ' + access(rule.endpoint) + '. Response fields may be provider- or configuration-dependent. See the API guide for review/save/activation and asynchronous run semantics.',
                'x-audience': 'ui-workflow' if '/settings' in path else 'automation',
                'security': [] if rule.endpoint in PUBLIC else ([{'Session': []}, {}] if rule.endpoint in ANONYMOUS_READS else [{'Session': []}]),
                'parameters': parameters,
                'responses': {
                    success: {'description': response, 'content': {'application/json': {'schema': result_schema}}},
                    **{status: {'$ref': '#/components/responses/Error' + status} for status in ERRORS},
                },
            }
            if method in WRITES:
                operation['requestBody'] = {'required': True, 'content': {'application/json': {'schema': body_schema(fields)}}}
            paths.setdefault(path, {})[method.lower()] = operation
            rows.append((group(path), method, path, title, fields if method in WRITES else '', response, access(rule.endpoint), ACTIONS.get(rule.endpoint)))
    if seen != ENDPOINTS.keys():
        raise ValueError(f'Documented endpoints no longer registered: {ENDPOINTS.keys() - seen}')
    specification = {
        'openapi': '3.1.0',
        'info': {'title': 'Declarack HTTP API', 'version': 'v1', 'description': 'Generated route inventory for the current implementation. Contracts are evolving; v1 is not a backwards-compatibility promise. Configuration-specific operation inputs/results are discovered from the running installation. UI configuration workflows are marked x-audience: ui-workflow. Error entries describe common possible failures, not guarantees that every endpoint emits every status.'},
        'servers': [{'url': '/', 'description': 'Your Declarack installation; use your own server origin when importing this specification.'}],
        'paths': paths,
        'components': {
            'responses': {
                'Error' + status: {'description': text, 'content': {'application/json': {'schema': {'$ref': '#/components/schemas/Error'}}}}
                for status, text in ERRORS.items()
            },
            'securitySchemes': {'Session': {'type': 'apiKey', 'in': 'cookie', 'name': COOKIE}},
            'parameters': {
                'Action': {'name': 'X-Declarack-Action', 'in': 'header', 'required': True, 'schema': {'type': 'string', 'enum': ['1']}, 'description': 'Required on every write, including login and read-only operation POSTs.'},
                'OptionalCSRF': {'name': 'X-Declarack-CSRF', 'in': 'header', 'required': False, 'schema': {'type': 'string'}, 'description': 'Required with a cookie session. Explicitly configured anonymous dashboard reads omit CSRF; anonymous writes remain forbidden.'},
                'CSRF': {'name': 'X-Declarack-CSRF', 'in': 'header', 'required': True, 'schema': {'type': 'string'}, 'description': 'csrf_token from the authenticated session snapshot, paired with the session cookie.'},
            },
            'schemas': {'Error': {'type': 'object', 'required': ['error'], 'properties': {'error': {'type': 'string'}}, 'additionalProperties': True}},
        },
    }
    markdown = ['# HTTP endpoint catalog', '',
                'Generated from the registered Flask v1 routes and maintained contract descriptions. Do not edit this file by hand.', '',
                '[Authentication, examples and workflow rules](../docs/API.md) · [Download OpenAPI 3.1 JSON](openapi.json)', '',
                'All URLs are relative to **your Declarack installation**, not this documentation website. These contracts are evolving. `!` marks a required request field; complex nested objects and operation-specific results remain configuration-dependent. GET/HEAD do not need action or CSRF headers. Every POST/PUT/PATCH/DELETE needs the action header; authenticated writes also need CSRF. See the guide for common errors.', '']
    for tag in sorted({row[0] for row in rows}):
        markdown.extend(['## ' + tag, ''])
        for _, method, path, title, fields, response, permission, actions in [row for row in rows if row[0] == tag]:
            markdown.extend([f'### {method} `{path}`', '', title + '.', '', '**Access:** ' + permission + '.', ''])
            if method in WRITES:
                description = 'Operation inputs directly at the JSON root; use configured binding inputs and exposed view/form metadata from `/api/v1/targets`.' if fields == '*' else '`' + fields + '`' if fields else '`{}` (empty object).'
                markdown.extend(['**JSON body:** ' + description, ''])
            if actions:
                markdown.extend(['**Action values:** ' + ', '.join('`' + action + '`' for action in actions) + '.', ''])
            markdown.extend(['**Response:** ' + response, ''])
    return specification, '\n'.join(markdown) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Fail if generated files differ; never write files.')
    args = parser.parse_args()
    specification, markdown = documents()
    outputs = {'openapi.json': json.dumps(specification, indent=2, ensure_ascii=False) + '\n', 'endpoints.md': markdown}
    for name, content in outputs.items():
        path = DESTINATION / name
        if args.check:
            if not path.is_file() or path.read_text() != content:
                raise SystemExit(f'API reference is stale: run python tools/api_reference.py ({name})')
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
    print(f'API reference verified: {len(specification["paths"])} paths, {sum(len(value) for value in specification["paths"].values())} operations.')


if __name__ == '__main__':
    main()
