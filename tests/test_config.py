"""Settings endpoint."""


def test_settings_are_saved_one_at_a_time(client):
    client.post('/api/config', json={'cycle_interval': 7200})
    client.post('/api/config', json={'shuffle': True})
    s = client.post('/api/config', json={
        'quiet_hours': {'enabled': True, 'start': '21:30', 'end': '06:00'}}).get_json()['settings']
    assert s['cycle_interval'] == 7200 and s['shuffle'] is True
    assert s['quiet_hours'] == {'enabled': True, 'start': '21:30', 'end': '06:00'}


def test_interval_is_clamped(client):
    assert client.post('/api/config', json={'cycle_interval': 5}).get_json()['settings']['cycle_interval'] == 60


def test_bad_settings_are_rejected(client):
    for bad in ({'cycle_interval': 'soon'}, {'photo_order': 'a.png'}, {'quiet_hours': {'start': '25:00', 'end': '07:00'}},
                {'quiet_hours': True}):
        assert client.post('/api/config', json=bad).status_code == 400, bad
    assert client.post('/api/config', data='x', content_type='text/plain').status_code == 400


def test_order_ignores_unknown_names(client, add):
    a, b = add('a.png').get_json()['name'], add('b.png').get_json()['name']
    resp = client.post('/api/config', json={'photo_order': [a, '../x.png', 3, b]})
    assert [p['name'] for p in resp.get_json()['photos']] == [a, b]
