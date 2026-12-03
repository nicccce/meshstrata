import assert from 'node:assert/strict';

// Observe responses are recorded without URLs, response bodies, identities or credentials.
// In controlled mode only the explicit BUSY and two pending setup responses are synthetic.
export function observationCheck({ page, labels, mode, atomic, output, resolve }) {
    assert.ok(['real', 'controlled-busy'].includes(mode));
    const requests = [];
    const reads = [];
    const admissions = [];
    const pending = [];
    const failures = [];
    let watching = false;
    let path;
    let controlledReads = 0;
    let controlledPosts = 0;

    page.on('request', request => {
        requests.push({
            method: request.method(),
            path: new URL(request.url()).pathname,
            afterObserve: watching,
        });
    });
    page.on('response', response => {
        if (!watching) return;
        const pathname = new URL(response.url()).pathname;
        const method = response.request().method();
        if (pathname === path + '/observe' && method === 'POST') {
            pending.push((async () => {
                const body = response.status() === 409 ? await response.json() : undefined;
                admissions.push({ status: response.status(), code: body?.error?.code });
            })().catch(error => failures.push(error.name)));
        }
        if (pathname === path + '/setup' && method === 'GET') {
            pending.push((async () => {
                assert.equal(response.status(), 200);
                reads.push(await response.json());
            })().catch(error => failures.push(error.name)));
        }
    });

    return async function run({ nodeId, plan, revision, click }) {
        path = '/api/v1/nodes/' + nodeId;
        const nodeURL = page.url();
        if (mode === 'controlled-busy') {
            // No Observe request reaches the backend in this explicitly synthetic branch.
            await page.route('**' + path + '/observe', async route => {
                assert.equal(route.request().method(), 'POST');
                controlledPosts++;
                await route.fulfill({
                    status: 409,
                    contentType: 'application/json',
                    body: JSON.stringify({ error: { code: 'OBSERVATION_BUSY' } }),
                });
            });
            await page.route('**' + path + '/setup', async route => {
                assert.equal(route.request().method(), 'GET');
                const response = await route.fetch();
                const body = await response.json();
                if (++controlledReads <= 2) {
                    // Preserve real identity/revision/plan; hold only readiness pending.
                    await route.fulfill({
                        response,
                        json: { ...body, state: 'observing', prepared: null, observed_at: null },
                    });
                } else {
                    await route.fulfill({ response });
                }
            });
        }

        watching = true;
        await click(); // Exactly one user click. The harness never retries this write.
        const minimumReads = mode === 'controlled-busy' ? 3 : 1;
        const deadline = Date.now() + 70000;
        let ready;
        let lastProgress;
        while (Date.now() < deadline) {
            await Promise.all(pending);
            const latestRead = reads.at(-1);
            const progress = {
                mode, admissions, automaticSetupReads: reads.length,
                state: latestRead?.state, nodeRevision: latestRead?.node_revision,
                current: latestRead?.prepared?.preparation.observation?.current,
                sameOriginalNode: latestRead?.node_id === nodeId,
                sameOriginalPlan: latestRead?.plan?.id === plan.id
                    && latestRead?.plan?.revision === plan.revision
                    && latestRead?.plan?.digest === plan.digest,
                observePosts: requests.filter(r => r.path === path + '/observe' && r.afterObserve).length,
                responseErrorTypes: failures,
            };
            const encoded = JSON.stringify(progress);
            if (encoded !== lastProgress) {
                await atomic(resolve(output, 'automatic-observation-progress.json'), progress);
                lastProgress = encoded;
            }
            assert.deepEqual(failures, []);
            if (admissions.length) {
                assert.ok(admissions[0].status === 202 || (
                    admissions[0].status === 409 && admissions[0].code === 'OBSERVATION_BUSY'
                ), 'Observe admission was neither accepted nor BUSY');
            }
            for (const value of reads) {
                assert.equal(value.node_id, nodeId);
                assert.equal(value.node_revision, revision);
                assert.deepEqual(value.plan, plan);
            }
            const latest = reads.at(-1);
            const observation = latest?.prepared?.preparation.observation;
            if (reads.length >= minimumReads && latest?.state === 'ready' && observation?.current) {
                assert.ok(Date.parse(latest.expires_at) > Date.now());
                assert.ok(Date.parse(observation.expires_at) > Date.now());
                assert.equal(observation.revision, revision);
                assert.equal(latest.prepared.preparation.node_id, nodeId);
                assert.equal(latest.prepared.hop.node_id, nodeId);
                assert.equal(latest.prepared.hop.node_revision, revision);
                ready = latest;
                break;
            }
            await page.waitForTimeout(100); // No request or UI action is sent by this wait.
        }
        assert.ok(ready, 'same-page automatic polling did not reach real current ready');
        await page.getByText(labels.readyHelp, { exact: false }).waitFor();
        await page.getByRole('button', { name: labels.stop, exact: true }).waitFor({ state: 'hidden' });
        assert.equal(page.url(), nodeURL);
        assert.equal(requests.filter(r => r.path === path + '/observe' && r.afterObserve).length, 1);
        assert.equal(requests.filter(r => r.path === path + '/setup-apply' && r.afterObserve).length, 0);
        assert.equal(requests.filter(r => r.path === path && r.afterObserve).length, 0);
        assert.equal(admissions.length, 1);
        const applies = requests.filter(r => r.path === path + '/setup-apply' && r.method === 'POST');
        assert.equal(applies.length, mode === 'real' ? 1 : 0);
        if (mode === 'controlled-busy') {
            assert.equal(controlledPosts, 1);
            assert.ok(controlledReads >= 3);
            assert.equal(admissions[0].status, 409);
            assert.equal(admissions[0].code, 'OBSERVATION_BUSY');
        } else {
            assert.ok([202, 409].includes(admissions[0].status));
            if (admissions[0].status === 409) assert.equal(admissions[0].code, 'OBSERVATION_BUSY');
        }
        const evidence = {
            mode,
            backendBusyObserved: mode === 'real' && admissions[0].code === 'OBSERVATION_BUSY',
            controlledBusyResponse: mode === 'controlled-busy',
            controlledPendingSetupReads: mode === 'controlled-busy' ? 2 : 0,
            observePosts: 1,
            observeAdmission: admissions[0],
            automaticSetupReads: reads.length,
            applyPostsAfterObserve: 0,
            applyPostsTotalInThisBrowser: applies.length,
            nodeDetailReadsAfterObserve: 0,
            samePage: true,
            sameOriginalNode: true,
            sameAppliedRevision: revision,
            sameOriginalPlan: true,
            currentReadyFromRealBackend: true,
            readyHelpVisible: true,
            routeEntryVisible: await page.getByRole('link', { name: labels.openRoute, exact: true }).isVisible(),
        };
        await atomic(resolve(output, 'automatic-observation.json'), evidence);
        return evidence;
    };
}
