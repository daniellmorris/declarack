"""Docker-specific exec command construction."""
def exec_command(socket_path, values):
    command = ['docker', '--host', 'unix://' + socket_path, 'exec', '-it']
    if values.get('user'): command += ['--user', values['user']]
    return [*command, values['id'], values['shell']]
