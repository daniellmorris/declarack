"""Read-only descriptor-relative file trees rooted by an adapter."""
import base64
import json
import os
from pathlib import PurePosixPath
import stat
import sys

MAX_FILE = 64 * 1024


def browse(root, path='', read=False, offset=0):
    if not isinstance(path, str) or len(path.encode()) > 2048 or '\x00' in path or '\\' in path or path.startswith('/') or '..' in path.split('/'):
        raise ValueError('Use a relative file path without parent references.')
    parts = [part for part in PurePosixPath(path).parts if part != '.']
    descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for index, part in enumerate(parts):
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            if index < len(parts)-1 or not read: flags |= os.O_DIRECTORY
            following = os.open(part, flags, dir_fd=descriptor)
            os.close(descriptor); descriptor = following
        info = os.fstat(descriptor)
        if read:
            if not stat.S_ISREG(info.st_mode): raise ValueError('Only regular files can be read; symlinks and devices are unavailable.')
            if info.st_size > MAX_FILE: raise ValueError('File preview/download is limited to 64 KiB.')
            with os.fdopen(os.dup(descriptor), 'rb') as source:
                data = source.read(MAX_FILE+1)
            if len(data) > MAX_FILE: raise ValueError('File exceeds the 64 KiB limit.')
            try: text = None if any(byte < 32 and byte not in (9,10,13) for byte in data) else data.decode('utf-8')
            except UnicodeError: text = None
            return {'path': path, 'name': parts[-1] if parts else '', 'size': len(data), 'text': text,
                    'base64': base64.b64encode(data).decode()}
        if type(offset) is not int or not 0 <= offset <= 5000: raise ValueError('Invalid directory offset.')
        entries = []
        with os.scandir(descriptor) as iterator:
            for entry in iterator:
                if len(entries) >= 5000: raise ValueError('Directory has more than 5000 entries; browse a smaller directory.')
                metadata = entry.stat(follow_symlinks=False)
                kind = 'directory' if stat.S_ISDIR(metadata.st_mode) else 'file' if stat.S_ISREG(metadata.st_mode) else 'symlink' if stat.S_ISLNK(metadata.st_mode) else 'special'
                entries.append({'name': entry.name, 'path': '/'.join([*parts,entry.name]), 'kind': kind,
                                'size': metadata.st_size, 'modified': metadata.st_mtime, 'mode': stat.filemode(metadata.st_mode)})
        entries.sort(key=lambda item: (item['kind'] != 'directory', item['name']))
        return {'capabilities': {'read_only': True, 'max_file_bytes': MAX_FILE, 'symlinks': False}, 'path': path, 'items': entries[offset:offset+200], 'total': len(entries),
                'previous_offset': max(0, offset-200),
                'offset': offset, 'next_offset': offset+200 if offset+200 < len(entries) else None}
    finally:
        os.close(descriptor)


def main():
    try:
        root, operation, path, offset = sys.argv[1:]
        if operation not in ('list', 'read'): raise ValueError('Unknown file operation.')
        result = {'result': browse(root, path, operation == 'read', int(offset))}
        if len(json.dumps(result, ensure_ascii=False).encode()) > 250 * 1024: raise ValueError('Directory result is too large.')
    except (ValueError, OSError) as error:
        result = {'error': str(error), 'status': 400}
    print('declarack-result:' + json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == '__main__': main()
