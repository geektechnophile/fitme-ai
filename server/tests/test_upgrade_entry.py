from pathlib import Path


def test_upgrade_entry_has_avatar_and_wardrobe_and_avatar_is_first_field():
    html = (Path(__file__).resolve().parents[2] / 'avatar-ui/upgrade/index.html').read_text()
    assert 'id="open-avatar"' in html and 'id="open-wardrobe"' in html
    assert 'id="avatar-options" role="group" aria-label="Choose an avatar" hidden' in html
    assert html.index('id="wardrobe-avatar"') < html.index('id="outfit-search"')


def test_direct_and_locked_avatar_paths_are_wired():
    js = (Path(__file__).resolve().parents[2] / 'avatar-ui/upgrade/src/main.js').read_text()
    assert "fetch('/api/avatars')" in js
    assert 'avatarSelect.disabled=true' in js
    assert 'avatarSelect.disabled=cachedAvatars.length===0' in js
    assert 'if(avatar.job_id) await waitForJob(avatar.job_id)' in js


def test_upgrade_uses_touch_scroll_pickers_and_a_labeled_video_control():
    root = Path(__file__).resolve().parents[2] / 'avatar-ui/upgrade'
    html = (root / 'index.html').read_text()
    css = (root / 'src/style.css').read_text()
    js = (root / 'src/main.js').read_text()
    workflow = (root / 'src/garment-workflow.js').read_text()
    assert 'id="avatar-picker"' in html and 'id="outfit-picker"' in html
    assert 'id="preset-picker"' not in html
    for option in ('man', 'woman', 'boy', 'girl'):
        assert f'data-avatar="{option}.obj"' in html
    assert "document.querySelector('#avatar-picker').hidden=cachedAvatars.length===0" in js
    assert 'id="avatar-picker-message"' in html
    assert 'RAMP WALK VIDEO' in html and 'id="walk-video"' in html
    picker = (root / 'src/image-picker.js').read_text()
    assert "document.createElement('dialog')" in picker
    assert "range.type='range'" in picker
    assert "select.dispatchEvent(new Event('change'" in picker
    assert 'picker-popup-image' in css
    assert 'garmentPanel.style.top=' in js and 'lidY' in js
    assert "addEventListener('input',render)" in workflow
    assert 'encodeURIComponent(row.thumbnail)' in workflow
