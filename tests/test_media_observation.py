import pytest

from meocosub2.media_observation import (
    PAUSED,
    PLAYING,
    STOPPED,
    MediaSession,
    WindowIdentity,
    window_playing,
)

CHROME = "Harbour Lights - Episode 3 - Google Chrome"


def playing(caption, title, *, window="Chrome", app="Chrome", status=PLAYING, rate=1.0):
    return window_playing(WindowIdentity(window, caption), [MediaSession(app, title, status, rate)])


@pytest.mark.parametrize(
    "window,app,caption,title",
    [
        ("Chrome", "Chrome", CHROME, "Harbour Lights - Episode 3"),
        ("Chrome.UserData.Profile1", "Chrome", CHROME, "Harbour Lights - Episode 3"),
        ("Chrome", "Chrome", CHROME, "Episode 3"),
        ("Chrome", "Chrome", "(3) Rainfall - YouTube - Google Chrome", "Rainfall"),
        ("Chrome", "Chrome", "第1话 雨声-番剧-bilibili - Google Chrome", "第1话 雨声"),
        ("308046B0AF4A39CB", "308046B0AF4A39CB", "Rainfall — Mozilla Firefox", "Rainfall"),
        ("MSEdge", "MSEdge", "Rainfall - Profile 1 - Microsoft\u200b Edge", "Rainfall"),
    ],
)
def test_the_player_of_the_captured_window_reports_its_state(window, app, caption, title):
    assert playing(caption, title, window=window, app=app) is True
    assert playing(caption, title, window=window, app=app, status=PAUSED) is False
    assert playing(caption, title, window=window, app=app, status=STOPPED) is False


@pytest.mark.parametrize(
    "suffix",
    [
        " and 1 more page - Profile 1 - ",
        " 和另外 2 个页面 - 用户配置 1 - ",
        " 和其他 2 個頁面 - 設定檔 1 - ",
        " および他 2 ページ - プロファイル 1 - ",
        " 외 페이지 2개 - 프로필 1 - ",
        " und 2 weitere Seiten - Profil 1 – ",
        " et 2 page de plus - Profil\xa01 – ",
    ],
)
def test_edge_tab_count_is_not_part_of_the_page_title(suffix):
    caption = f"Rainfall{suffix}Microsoft\u200b Edge"
    assert playing(caption, "Rainfall", window="MSEdge.Default", app="MSEdge") is True
    assert playing(caption, "Rain", window="MSEdge.Default", app="MSEdge") is None


@pytest.mark.parametrize(
    "caption,title,app",
    [
        (CHROME, "Some Music Mix", "Chrome"),
        (CHROME, "Harbour", "Chrome"),
        ("Homeward - Google Chrome", "Home", "Chrome"),
        ("Rocky 2 - Google Chrome", "Rocky", "Chrome"),
        (CHROME, "A site is playing media", "Chrome"),
        (CHROME, "", "Chrome"),
        (CHROME, "Harbour Lights - Episode 3", "Spotify.exe"),
        (CHROME, "Harbour Lights - Episode 3", ""),
    ],
)
def test_another_tab_or_player_never_speaks_for_this_window(caption, title, app):
    assert playing(caption, title, app=app) is None


def test_a_stalled_or_changing_player_gives_no_verdict():
    assert playing(CHROME, "Episode 3", rate=0.0) is None
    assert playing(CHROME, "Episode 3", status=2) is None
    assert playing(CHROME, "Episode 3", rate=None) is True


def test_two_matching_players_that_disagree_give_no_verdict():
    window = WindowIdentity("Chrome", CHROME)
    first = MediaSession("Chrome", "Episode 3", PLAYING, 1.0)
    second = MediaSession("Chrome", "Harbour Lights - Episode 3", PAUSED, 0.0)
    assert window_playing(window, [first, second]) is None
    assert window_playing(window, [first, first]) is True
    assert window_playing(window, []) is None
