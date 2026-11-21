"""Docker identifier constraints used by Docker and Swarm executors."""
import re

DOCKER_ID = re.compile(r'[a-z0-9]{12,64}')
VOLUME_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{1,127}')
def constrained(field, pattern):
    return field.get('type') == 'string' and field.get('pattern') == pattern.pattern
