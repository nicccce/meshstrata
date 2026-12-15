#!/usr/bin/env python3
"""Exercise route adoption with two local VLESS nodes and a fixed product build."""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import traceback


ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('route_adoption_journey', ROOT / 'scripts/integration/i04journey/local.py')
journey = importlib.util.module_from_spec(spec)
spec.loader.exec_module(journey)
lib = journey.lib


def publish_revision(run, route):
    current = run.http.api('GET', '/api/v1/routes/' + route['id'])
    body = {
        'expected_revision': current['pin']['revision'],
        'idempotency_key': lib.ident('edit'),
        'name': current['name'] + ' updated',
        'hops': current['hops'],
        'egress': current['egress'],
        'egress_is_default': current['egress_is_default'],
        'business_udp': current['business_udp'],
    }
    draft = run.http.api('PATCH', '/api/v1/routes/' + route['id'], body)['pin']
    validate = {'expected_revision': draft['revision'], 'idempotency_key': lib.ident('validate'), 'pin': draft}
    def reviewed():
        review = run.http.api('POST', '/api/v1/routes/' + route['id'] + '/validate', dict(validate, idempotency_key=lib.ident('validate')))
        if not review['blocking']:
            return review
        assert all(issue['path'] == '/egress/evidence' and issue['code'] in ('NOT_FOUND', 'TASK_EXPIRED')
                   for issue in review['blocking']), 'updated route validation blocked'
        return None

    lib.wait_for(reviewed, 45)
    publish = dict(validate, idempotency_key=lib.ident('publish'), deadline=lib.stamp(180))
    task = run.http.api('POST', '/api/v1/routes/' + route['id'] + '/publish', publish)
    run.wait_task(task['task_id'])
    def latest_published():
        published = run.http.api('GET', '/api/v1/routes/' + route['id'])['published']
        return published if published and published['revision'] > route['revision'] else None

    latest = lib.wait_for(latest_published)
    return latest


def execute(run, use_browser=False):
    run.start_controller()
    run.fixture()
    run.proxies = {}
    exit_node = run.setup_node(0, [])
    ingress = run.setup_node(1, [exit_node['id']])
    for node in (exit_node, ingress):
        preparation = run.ready(node['id'])['prepared']['preparation']
        node['dns'] = preparation['dns']
        node['sockets'] = preparation['sockets']
        # Match the existing browser journey. The dial IP stays on the test
        # host, while the published client endpoint uses its controlled name.
        node['endpoints'] = [dict(node['hop']['endpoint'], host='test.local')]
    route = run.route([ingress, exit_node])
    profile = run.profile()
    subscription, url, old_config = run.subscribe(route, profile)
    other, other_url, other_config = run.subscribe(route, profile)
    old_client, old_request = run.client(old_config)
    other_client, other_request = run.client(other_config)
    old_request()
    other_request()
    anonymous = lib.HTTP(run.origin, run.root / 'browser-tls/ca.pem')
    def download():
        return anonymous.raw('GET', url.removeprefix(run.origin), authenticated=False)[0]

    old_bytes = download()
    latest = publish_revision(run, route)
    assert download() == old_bytes, 'publication changed old subscription before explicit adoption'

    # Disconnect only the Agent. Its managed data plane remains running while
    # the candidate waits for the normal control channel to recover.
    ingress['process'].stop()
    current = run.http.api('GET', '/api/v1/subscriptions/' + subscription['id'])
    path = '/api/v1/subscriptions/' + subscription['id'] + '/route-adoptions'
    if use_browser:
        lib.write(run.root / 'browser-input.json', dict(root=str(ROOT), output=str(run.root), origin=run.origin,
            subscription_id=subscription['id'], password=run.password, url=url,
            latest=latest, old_sha256=hashlib.sha256(old_bytes).hexdigest()))
        environment = dict(os.environ, LD_LIBRARY_PATH=str(ROOT / '.local/browser-check/libs/usr/lib/x86_64-linux-gnu'),
                           FONTCONFIG_FILE=str(ROOT / '.local/browser-check/fonts.conf'))
        run.browser = subprocess.Popen(['node', str(Path(__file__).with_name('browser.mjs')),
                                        str(run.root / 'browser-input.json')], env=environment,
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        def browser_pending():
            if run.browser.poll() is not None:
                raise RuntimeError('browser exited before pending assertion')
            return (run.root / 'browser-pending.json').exists()
        lib.wait_for(browser_pending, 100)
        request = json.loads((run.root / 'browser-request.json').read_text())
        assert request['expected_revision'] == current['revision'] and request['route'] == latest
        accepted = run.http.api('GET', '/api/v1/subscriptions/' + subscription['id'])
    else:
        request = {'expected_revision': current['revision'], 'idempotency_key': lib.ident('adoption'), 'route': latest}
        accepted = run.http.api('POST', path, request)
    adoption = accepted['route_adoption']
    assert adoption['state'] == 'pending', 'candidate did not remain pending while Agent was offline'
    assert adoption['confirmed_available'], 'old confirmed configuration became unavailable'
    assert download() == old_bytes, 'pending adoption changed downloaded configuration'
    old_request()
    other_request()
    run.record('pending_keeps_old_download_and_both_transfers')

    run.cp.stop()
    run.cp = run.launch(run.controller, run.ccfg, 'controller-restart')
    lib.wait_for(lambda: run.http.api('GET', '/readyz'))
    run.login()
    pending = run.http.api('GET', '/api/v1/subscriptions/' + subscription['id'])
    assert pending['route_adoption']['state'] == 'pending'
    assert download() == old_bytes
    replay = run.http.api('POST', path, request)
    assert replay['route_adoption']['revision'] == adoption['revision']
    if adoption['task_id'] is not None:
        assert replay['route_adoption']['task_id'] == adoption['task_id']
    ingress['process'] = run.launch(run.agent, ingress['path'], 'ingress-restart')
    if use_browser:
        lib.write(run.root / 'browser-resume.json', {})

    def confirmed():
        state = run.http.api('GET', '/api/v1/subscriptions/' + subscription['id'])
        assert state['route_adoption']['state'] != 'failed', 'candidate failed'
        return state if state['route_adoption']['state'] == 'confirmed' else None

    result = lib.wait_for(confirmed, 90)
    assert result['route_adoption']['route'] == latest
    assert run.copy(subscription['id']) == url, 'subscription URL changed'
    updated = download()
    assert updated != old_bytes, 'confirmed adoption retained old configuration'
    if use_browser:
        assert run.browser.wait(timeout=140) == 0, 'browser confirmation failed'
        browser_result = json.loads((run.root / 'browser-result.json').read_text())
        assert browser_result['result'] == 'pass'
        assert json.loads((run.root / 'browser-updated.json').read_text())['sha256'] == hashlib.sha256(updated).hexdigest()
        for check in browser_result['checks']:
            run.record(check)
    new_config = json.loads(updated)
    new_client, new_request = run.client(new_config)
    new_request()
    other_request()
    lib.wait_for(lambda: run.denied(old_request), 90)
    assert run.copy(other['id']) == other_url
    run.record('confirmed_url_updated_old_credential_revoked_shared_subscription_live')

    other = run.http.api('GET', '/api/v1/subscriptions/' + other['id'])
    run.http.api('DELETE', '/api/v1/subscriptions/' + other['id'], {
        'expected_revision': other['revision'], 'idempotency_key': lib.ident('delete'),
    })
    anonymous.raw('GET', other_url.removeprefix(run.origin), status=(404,), authenticated=False)
    lib.wait_for(lambda: run.denied(other_request), 90)
    new_request()
    run.record('other_subscription_revocation_preserves_adopted_transfer')

    expiring, expiring_url, expiring_config = run.subscribe(latest, profile, expiry=60)
    expiring_client, expiring_request = run.client(expiring_config)
    expires = datetime.datetime.fromisoformat(expiring['expires_at'].replace('Z', '+00:00'))
    remaining = (expires - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
    if remaining > 0:
        time.sleep(remaining)
    lib.wait_for(lambda: run.denied(expiring_request), 15)
    anonymous.raw('GET', expiring_url.removeprefix(run.origin), status=(404,), authenticated=False)
    new_request()
    run.record('expiration_rejects_expired_transfer_preserves_adopted_transfer')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--private-root', type=Path, required=True)
    parser.add_argument('--controller', type=Path, required=True)
    parser.add_argument('--agent', type=Path, required=True)
    parser.add_argument('--mihomo', type=Path, required=True)
    parser.add_argument('--browser', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    args.private_root.mkdir(mode=0o700, parents=False, exist_ok=False)
    root = args.private_root.resolve()
    run = journey.Journey(root, args.controller.resolve(), args.agent.resolve(), args.mihomo.resolve())
    assert hashlib.sha256(run.mihomo.read_bytes()).hexdigest() == lib.LOCKED_SHA
    target = lib.http.server.ThreadingHTTPServer(('127.0.0.1', 0), lib.Target)
    echo = lib.TCP(('127.0.0.1', 0), lib.Echo)
    run.target = target
    run.echo = '127.0.0.1:%d' % echo.server_address[1]
    for server in (target, echo):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    outcome = 'fail'
    failure = None
    try:
        execute(run, args.browser)
        outcome = 'pass'
    except Exception as exc:
        lib.write(root / 'private-error.txt', traceback.format_exc())
        failure = {'type': type(exc).__name__, 'checks_completed': len(run.evidence)}
    finally:
        browser = getattr(run, 'browser', None)
        if browser and browser.poll() is None:
            browser.terminate()
            try:
                browser.wait(timeout=10)
            except subprocess.TimeoutExpired:
                browser.kill()
                browser.wait(timeout=5)
        run.close()
        cleanup = all(process.p.poll() is not None for process in run.processes)
        scan = run.scan()
        if not cleanup or scan['findings']:
            outcome = 'fail'
        result = {
            'result': outcome,
            'failure': failure,
            'checks': run.evidence,
            'owned_processes_stopped': cleanup,
            'log_scan': scan,
            'binary_sha256': {name: hashlib.sha256(getattr(run, name).read_bytes()).hexdigest() for name in ('controller', 'agent', 'mihomo')},
        }
        lib.write(root / 'result.json', result)
        for server in (target, echo, getattr(run, 'reality', None)):
            if server:
                server.shutdown()
                server.server_close()
    return 0 if outcome == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
