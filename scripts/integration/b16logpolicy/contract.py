"""Normal authenticated contract operations; callers explicitly choose each write."""
import secrets
import time

SETTINGS = '/api/v1/settings/logs'


def key():
    return 'logqa_' + secrets.token_hex(16)


class PolicyAPI:
    def __init__(self, http, node_id):
        self.http = http
        self.node = '/api/v1/nodes/' + node_id + '/logs/policy'

    def settings(self):
        value = self.http.api('GET', SETTINGS)
        assert value['contract'] == 'meshstrata.log-policy.v1'
        return value

    def node_status(self):
        value = self.http.api('GET', self.node)
        assert value['contract'] == 'meshstrata.node.log-policy.v1'
        return value

    def refresh(self):
        return self.http.api('POST', self.node + '/refresh', dict(request_id=key()))

    def save(self, policy, revision=None, idempotency_key=None, status=(200,)):
        if revision is None:
            revision = self.settings()['revision']
        return self.http.api('PUT', SETTINGS, dict(expected_revision=revision,
            idempotency_key=idempotency_key or key(), policy=policy), status=status)

    def confirmed(self, wanted, effective=None, timeout=12):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = self.node_status()  # GET reads receipts only; never sends a refresh.
            actual = value.get('actual')
            if (value['state'] == 'confirmed' and actual and
                    actual['revision'] == wanted['revision'] and actual['policy'] == wanted['policy']):
                if effective is None or actual['effective_level'] == effective:
                    return value
            time.sleep(0.15)
        raise AssertionError('bounded wait for actual Agent policy confirmation expired')
