"""Static dashboard smoke checks. Browser behavior requires a browser-based suite."""
from pathlib import Path

import pytest

HTML = (Path(__file__).resolve().parents[1] / 'dashboard.html').read_text(encoding='utf-8')


@pytest.mark.parametrize('element_id', [
    'board', 'parity', 'notouch', 'samples', 'rec-miss', 'rec-hit', 'rerun',
    'cmd', 'cmd-go', 'newgame', 'fleet', 'fleet-apply', 'undo', 'showpct',
])
def test_dashboard_exposes_required_controls(element_id):
    assert f'id="{element_id}"' in HTML


def test_dashboard_persists_state_and_calls_real_api():
    assert 'localStorage.setItem' in HTML
    assert 'localStorage.getItem' in HTML
    assert 'fetch(path' in HTML
    assert '/api/analyze' in HTML
    assert '/api/sink' in HTML
    assert 'function undo()' in HTML
    assert 'function runCommands()' in HTML


def test_settings_and_saved_games_live_in_their_own_sidebars():
    def section(tag, marker):
        start = HTML.index(marker)
        return HTML[start:HTML.index(f'</{tag}>', start)]

    settings = section('aside', 'id="settings-bar"')
    opponent = section('aside', 'id="opponent-bar"')
    game = section('main', '<main')
    for control in ('samples', 'size', 'parity', 'notouch', 'showpct', 'strategy',
                    'fleet-edit', 'fleet-apply', 'rerun'):
        assert f'id="{control}"' in settings
    for control in ('opponent', 'game-outcome', 'save-game', 'saved-games', 'load-game'):
        assert f'id="{control}"' in opponent
    for control in ('board', 'rec-name', 'rec-miss', 'rec-hit', 'cmd', 'fleet'):
        assert f'id="{control}"' in game


def test_dashboard_works_offline():
    # The Android app has no internet permission.
    assert 'https://fonts' not in HTML
    assert '<link' not in HTML and ' src="http' not in HTML


def test_dashboard_strategy_selector_defaults_to_baseline():
    import re
    import strategies as S
    assert 'id="strategy"' in HTML and 'strategy: $("strategy").value' in HTML
    select = HTML[HTML.index('<select id="strategy">'):]
    select = select[:select.index('</select>')]
    values = re.findall(r'<option value="([^"]+)"( selected)?', select)
    assert values[0] == ("control", " selected")
    assert sum(1 for _, sel in values if sel) == 1
    assert any(value == "bayesian" for value, _ in values)
    for value, _ in values:
        # Bayesian is an opt-in API route handled by server.analyze(), not an
        # entry in the frozen strategies.REGISTRY.
        if value != "bayesian":
            S.make(value)


def test_dashboard_bayesian_option_is_routed_by_server(monkeypatch, tmp_path):
    import server

    # A zero-history profile must work and must not read the user's actual
    # locally saved games during a test.
    monkeypatch.setenv("BATTLESHIP_GAME_HISTORY", str(tmp_path / "games.json"))
    result = server.analyze({
        "strategy": "bayesian", "opponent": "Contract test opponent",
        "size": 4, "fleet": [["Patrol", 2]], "samples": 200,
    })
    assert result["strategy"] == "bayesian"
    assert result["opponent_profile"]["games"] == 0
    assert result["rec"]["best"] is not None
