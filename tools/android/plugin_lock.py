"""The Tessera plugins built into the Android app: plugins.lock.json, written from the plugins index, and the ones of it a
build takes (docs/ANDROID.md, "Plugins"). Needs only Python and Tessera's own plugin_manifest.py (its manifest rules,
standalone by design), so the workflow that follows Tessera's releases writes the lock without ESPHome.

    python3 tools/android/plugin_lock.py      plugins.lock.json from the plugins index on its main, again
"""
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TREE = REPO / 'tessera' if (REPO / 'tessera' / 'packages' / 'core.yaml').is_file() else REPO
sys.path.insert(0, str(TREE / 'screen_manager' / 'app'))
import plugin_manifest  # noqa: E402

# Tessera's plugins index (its main is published with each Tessera release), the plugins of it the app builds in, and
# the ones to leave out until they build again (one id per line, # for a note).
PLUGINS_REPO = 'MaxGramser/tessera-plugins'
PLUGINS_LOCK = REPO / 'plugins.lock.json'
PLUGINS_EXCLUDE = REPO / 'plugins.exclude'
# The hardware of plugin_manifest.FEATURES the app gives a plugin: the tablet's speaker and its media player
# (components/android_audio).
APP_FEATURES = ('speaker', 'media_player')


def plugins_yaml(plugins):
    """The packages and external components of `plugins` (entries of plugins.lock.json), as Tessera writes a screen's
    plugins file (Plugins.sidecar): each pinned to its commit, fetched once."""
    packages, components = [], []
    for plugin in plugins:
        folder = '' if plugin['path'] in ('', '.') else plugin['path'].rstrip('/') + '/'
        packages += [f'  plugin_{plugin["id"]}:', f'    url: {plugin["repo"]}',
                     f'    ref: {plugin["sha"]}  # {plugin["id"]} {plugin["version"]}', '    refresh: never',
                     '    files:', f'      - path: {folder}plugin.yaml']
        components += ['  - source:', '      type: git', f'      url: {plugin["repo"]}', f'      ref: {plugin["sha"]}',
                       f'      path: {folder}components', '    refresh: never']
    return '\n'.join(packages), '\n'.join(components)


def blocked_release(entry, blocked):
    """Whether the index blocks the release of `entry` it offers, by Tessera's rule (Plugins.blocked_record): an item
    of the plugin naming its version or its commit."""
    release = entry.get('release') or {}
    return any(isinstance(item, dict) and item.get('plugin') == entry['id']
               and (release.get('version') in (item.get('versions') or []) or release.get('sha') == item.get('sha'))
               for item in blocked)


def plugin_unfit(entry, blocked):
    """Why a plugin of the index cannot be built into a tablet's APK, or None. The APK is one build for every tablet:
    no hardware but what the app has (APP_FEATURES), no board of its own, nothing to fill in when it is built, and the
    plugin API of this Tessera release (Tessera's own rule, plugin_manifest.api_fits)."""
    manifest = entry.get('manifest') or {}
    requires = manifest.get('requires') or {}
    if entry.get('status') != 'ok' or blocked_release(entry, blocked):
        return 'not offered by the index'
    if manifest.get('boards', 'any') != 'any':
        return 'made for certain boards'
    if manifest.get('provides'):
        return 'brings hardware of its own: ' + ', '.join(manifest['provides'])
    lacking = [name for name in requires.get('features') or [] if name not in APP_FEATURES]
    if lacking:
        return 'needs hardware the app does not have: ' + ', '.join(lacking)
    missing = [item['id'] for item in manifest.get('inputs') or [] if item.get('kind') != 'secret'
               and item.get('scope', 'screen') == 'screen' and item.get('default') in (None, '')]
    if missing:
        return 'needs a value when it is built: ' + ', '.join(missing)
    if not plugin_manifest.api_fits(manifest.get('api')):
        return f'written for plugin API {manifest.get("api")}, which this Tessera release does not offer'
    return None


def lock_plugins():
    """plugins.lock.json from the plugins index on its main, at its newest commit: the plugins that fit a tablet, each
    at the commit the index pins, and why each other one is left out."""
    url = f'https://github.com/{PLUGINS_REPO}.git'
    commit = subprocess.run(['git', 'ls-remote', url, 'refs/heads/main'], capture_output=True, text=True,
                            check=True).stdout.split()[0]
    with urllib.request.urlopen(f'https://raw.githubusercontent.com/{PLUGINS_REPO}/{commit}/index.json') as answer:
        index = json.load(answer)
    fits, left_out = {}, {}
    for entry in index['plugins']:
        reason = plugin_unfit(entry, index.get('blocked') or [])
        if reason:
            left_out[entry['id']] = reason
        else:
            fits[entry['id']] = entry
    # A plugin that needs another (requires.plugins) goes only together with it.
    changed = True
    while changed:
        changed = False
        for pid, entry in list(fits.items()):
            needed = [n for n in (entry['manifest'].get('requires') or {}).get('plugins') or [] if n not in fits]
            if needed:
                left_out[pid] = 'needs a plugin that is left out: ' + ', '.join(needed)
                del fits[pid]
                changed = True
    lock = {
        'source': f'https://github.com/{PLUGINS_REPO}', 'commit': commit, 'plugin_api': index.get('plugin_api'),
        'plugins': [{'id': e['id'], 'version': e['release']['version'], 'api': e['manifest'].get('api'),
                     'repo': e['repo'], 'path': e['path'], 'sha': e['release']['sha'], 'label': e.get('label')}
                    for e in sorted(fits.values(), key=lambda e: e['id'])],
        'left_out': dict(sorted(left_out.items())),
    }
    PLUGINS_LOCK.write_text(json.dumps(lock, indent=2) + '\n')
    print(f'{PLUGINS_LOCK.name}: {len(fits)} plugins from {PLUGINS_REPO} {commit[:12]}, {len(left_out)} left out')


def chosen_plugins(selection):
    """The plugins of plugins.lock.json to build in: all of them (but plugins.exclude), none, or the ids given."""
    if selection == 'none' or not PLUGINS_LOCK.is_file():
        return []
    lock = json.loads(PLUGINS_LOCK.read_text())
    excluded = set()
    if PLUGINS_EXCLUDE.is_file():
        excluded = {line.split('#')[0].strip() for line in PLUGINS_EXCLUDE.read_text().splitlines()} - {''}
    plugins = [p for p in lock['plugins'] if p['id'] not in excluded]
    unfit = [p['id'] for p in plugins if not plugin_manifest.api_fits(p['api'])]
    if unfit:
        raise SystemExit(f'{PLUGINS_LOCK.name} has plugins this Tessera release cannot build ({", ".join(unfit)}): '
                         'run --lock-plugins again')
    if selection != 'all':
        wanted = {pid.strip() for pid in selection.split(',')} - {''}
        unknown = wanted - {p['id'] for p in lock['plugins']}
        if unknown:
            raise SystemExit(f'--plugins: not in {PLUGINS_LOCK.name}: {", ".join(sorted(unknown))}')
        plugins = [p for p in plugins if p['id'] in wanted]
    return plugins



if __name__ == '__main__':
    lock_plugins()
