"""The Android app's entry point returns the same answers as the HTTP API."""
import importlib.util
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'bridge', ROOT / 'android/app/src/main/python/bridge.py')
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def call(path, payload):
    return json.loads(bridge.handle(path, json.dumps(payload)))


def test_analyze_returns_a_recommendation():
    reply = call('/api/analyze', {'samples': 500})
    assert reply['ok']
    assert len(reply['data']['probs']) == 100
    assert reply['data']['rec']['mode'] == 'hunt'


def test_sink_converts_the_ships_squares():
    reply = call('/api/sink', {'size': 4, 'grid': [2, 2] + [0] * 14,
                               'fleet': [['Patrol', 2]], 'ship': 'Patrol', 'last': 1})
    assert reply['ok']
    assert reply['data']['converted'] == [0, 1]


def test_errors_are_reported_not_raised():
    assert call('/api/analyze', {'grid': [0]}) == {
        'ok': False, 'data': {'error': 'grid length does not match size'}}
    assert not call('/nope', {})['ok']
    assert not json.loads(bridge.handle('/api/analyze', 'not json'))['ok']


def test_saved_games_go_to_the_apps_folder(monkeypatch, tmp_path):
    monkeypatch.setenv('BATTLESHIP_GAME_HISTORY', 'replaced by start()')
    bridge.start(str(tmp_path))
    assert json.loads(bridge.handle('/api/games', '')) == {'ok': True, 'data': {'games': []}}
    saved = call('/api/games', {'grid': [1] + [0] * 99, 'opponent': 'Sam', 'outcome': 'lost'})
    assert saved['ok'] and (tmp_path / 'games.json').exists()
    game = json.loads(bridge.handle('/api/games/' + saved['data']['id'], ''))
    assert game['data']['opponent'] == 'Sam' and game['data']['grid'][0] == 1
    assert not json.loads(bridge.handle('/api/games/missing', ''))['ok']


def test_every_module_server_needs_is_bundled():
    gradle = (ROOT / 'android/app/build.gradle.kts').read_text(encoding='utf-8')
    pending, seen = ['server'], set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        assert f'"{name}.py"' in gradle
        source = (ROOT / f'{name}.py').read_text(encoding='utf-8')
        pending += [m for m in re.findall(r'^\s*(?:import|from) (\w+)', source, re.M)
                    if (ROOT / f'{m}.py').exists()]


def test_dashboard_uses_the_bridge_when_present():
    html = (ROOT / 'dashboard.html').read_text(encoding='utf-8')
    assert 'window.AndroidSolver.call(id, path' in html
    assert 'window.solverReply' in html
    assert html.count('fetch(') == 1          # everything else must go through send()


def test_only_the_beta_app_gets_the_blood_engine():
    gradle = (ROOT / 'android/app/build.gradle.kts').read_text(encoding='utf-8')
    html = (ROOT / 'dashboard.html').read_text(encoding='utf-8')
    prefix = re.search(r'line.startsWith\("([^"]+)"\)', gradle).group(1)
    lines = [line for line in html.splitlines() if line.startswith(prefix)]
    assert len(lines) == 1 and len(lines[0]) > 100_000 and lines[0].endswith('";')
    assert 'sourceSets.getByName("beta").assets.directories.add(betaAssets' in gradle
    for stable in ('debug', 'release'):
        assert f'sourceSets.getByName("{stable}").assets.directories.add(stableAssets' in gradle
