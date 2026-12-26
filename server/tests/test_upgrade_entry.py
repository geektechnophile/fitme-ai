from pathlib import Path


def test_upgrade_entry_has_avatar_and_wardrobe_and_avatar_is_first_field():
    html = (Path(__file__).resolve().parents[2] / 'client/upgrade/index.html').read_text()
    assert 'id="open-avatar"' in html and 'id="open-wardrobe"' in html
    assert 'id="avatar-options" role="group" aria-label="Choose an avatar" hidden' in html
    assert html.index('id="wardrobe-avatar"') < html.index('id="outfit-search"')


def test_direct_and_locked_avatar_paths_are_wired():
    js = (Path(__file__).resolve().parents[2] / 'client/upgrade/src/main.js').read_text()
    assert "fetch('/api/avatars')" in js
    assert 'avatarSelect.disabled=true' in js
    assert 'avatarSelect.disabled=false' in js
    assert 'if(avatar.job_id) await waitForJob(avatar.job_id)' in js
