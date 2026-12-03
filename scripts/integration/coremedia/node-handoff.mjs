import assert from 'node:assert/strict';
import { readFile, writeFile, mkdir, chmod, rename } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { X509Certificate, createHash } from 'node:crypto';
const input = JSON.parse(await readFile(process.argv[2], 'utf8'));
const { root, output, origin } = input;
const labels = (await import(
    'data:text/javascript,' + encodeURIComponent(await readFile(
        resolve(root, 'controller/web/src/features/nodes/locales/en.ts'), 'utf8'
    ))
)).default.live;
const { chromium } = await import(pathToFileURL(resolve(root, '.local/browser-check/node_modules/playwright/index.mjs')).href);
const cert = new X509Certificate(await readFile(input.web_cert_file));
const spki = createHash('sha256').update(cert.publicKey.export({
    type: 'spki',
    format: 'der'
})).digest('base64');
let browser, context, page, observer, phase = 'launch', failure;
const checks = [], assets = [], pending = [], errors = [], secrets = [input.password], start = performance.now();
// Private browser/driver rendezvous, written atomically.
async function atomic(file, value) {
    await writeFile(file + '.tmp', JSON.stringify(value), { mode: 0o600 });
    await rename(file + '.tmp', file);
}
async function action(name, path) {
    const wait = page.waitForResponse(r => new URL(r.url()).pathname === path && r.request().method() === 'POST');
    await page.getByRole('button', {
        name,
        exact: true
    }).click();
    const r = await wait;
    assert.ok(r.ok(), `normal UI HTTP ${r.status()}`);
    return r.status() === 204 ? undefined : r.json();
}
const field = key => page.getByLabel(labels[key], { exact: true });
const button = key => page.getByRole('button', {
    name: labels[key],
    exact: true
});
// Ready requires current unexpired setup and visible ready help. Route access is separate.
async function waitReady(path) {
    const end = performance.now() + 65000;
    let latest;
    while (performance.now() < end) {
        const response = page.waitForResponse(r => new URL(r.url()).pathname === path + '/setup' && r.request().method() === 'GET');
        await button('refresh').click();
        const r = await response;
        assert.equal(r.status(), 200);
        latest = await r.json();
        const observed = latest.prepared?.preparation.observation;
        await atomic(resolve(output, 'ready-observation.json'), {
            state: latest.state,
            node_revision: latest.node_revision,
            current: observed?.current,
            observation_unexpired: Date.parse(observed?.expires_at) > Date.now(),
            plan_unexpired: Date.parse(latest.expires_at) > Date.now(),
            issue: latest.issue?.code
        });
        if (latest.state === 'ready' && observed?.current) {
            await page.getByText(labels.readyHelp, { exact: false }).waitFor();
            assert.ok(Date.parse(observed.expires_at) > Date.now());
            assert.ok(Date.parse(latest.expires_at) > Date.now());
            await atomic(resolve(output, 'ready-ui.json'), {
                ready_help_visible: true,
                status_heading_visible: await page.getByRole('heading', {
                    name: labels.status + ': ' + labels.states.ready,
                    exact: true
                }).isVisible(),
                route_entry_visible: await page.getByRole('link', {
                    name: labels.openRoute,
                    exact: true
                }).isVisible(),
                node_revision: latest.node_revision
            });
            return;
        }
        await page.waitForTimeout(2000);
    }
    throw new Error('original Node did not become current ready within bounded normal UI refresh');
}
try {
    await mkdir(resolve(output, 'downloads'), { mode: 0o700 });
    browser = await chromium.launch({
        headless: true,
        executablePath: resolve(root, '.local/browser-check/browsers/chromium_headless_shell-1194/chrome-linux/headless_shell'),
        downloadsPath: resolve(output, 'downloads'),
        args: ['--no-sandbox', `--ignore-certificate-errors-spki-list=${spki}`]
    });
    context = await browser.newContext({
        viewport: {
            width: 1280,
            height: 900
        },
        locale: 'en-US',
        timezoneId: 'Asia/Shanghai',
        acceptDownloads: true,
        permissions: ['clipboard-read', 'clipboard-write']
    });
    page = await context.newPage();
    page.setDefaultTimeout(30000);
    if (input.observe_mode) {
        const { observationCheck } = await import('./observe-check.mjs');
        observer = observationCheck({ page, labels, mode: input.observe_mode, atomic, output, resolve });
    }
    page.on('dialog', d => d.accept());
    page.on('pageerror', () => errors.push('pageerror'));
    page.on('response', r => {
        const path = new URL(r.url()).pathname;
        if (path.startsWith('/assets/'))
            pending.push((async () => assets.push({
                path,
                status: r.status(),
                sha256: createHash('sha256').update(await r.body()).digest('hex')
            }))().catch(() => {
            }));
    });
    // All business writes go through the ordinary HTTPS UI.
    phase = 'normal_HTTPS_UI_login';
    await page.goto(origin + '/');
    await page.locator('#live-account').fill('admin');
    await page.locator('#live-password').fill(input.password);
    await action('Sign in', '/api/v1/auth/login');
    await page.getByRole('heading', {
        name: 'Overview',
        exact: true
    }).waitFor();
    checks.push('frozen_Controller_normal_HTTPS_UI_login');
    if (input.resume_node) {
        phase = 'existing_installed_Node_normal_sidebar';
        await page.getByRole('link', {
            name: 'Nodes',
            exact: true
        }).first().click();
        await page.locator('a[href*="' + input.resume_node + '"]').click();
        await button('refresh').waitFor();
        if (observer) {
            await page.getByText(labels.readyHelp, { exact: false }).waitFor();
            await observer({
                nodeId: input.resume_node,
                plan: input.expected_plan,
                revision: input.expected_revision,
                click: () => button('observe').click(),
            });
        } else {
            await button('refresh').click();
            await waitReady('/api/v1/nodes/' + input.resume_node);
        }
        checks.push('same_original_Node_UI_current_ready_without_reapply_or_reinstall');
    }
    else {
        phase = 'new_node_UI_plan';
        await page.getByRole('link', {
            name: 'Nodes',
            exact: true
        }).first().click();
        await page.getByRole('link', {
            name: labels.add,
            exact: true
        }).click();
        await field('name').fill(input.node_name || 'Offline medium independent Node');
        await field('controlAddress').fill('127.0.0.1');
        await field('address').fill('127.0.0.1');
        const material = await action(labels.create, '/api/v1/nodes');
        secrets.push(material.token);
        const path = '/api/v1/nodes/' + material.node_id;
        await button('generate').waitFor();
        await field('system').selectOption(input.system || 'openrc');
        for (const [key, value] of Object.entries({
            listen: '127.0.0.1',
            advertised: '127.0.0.1',
            first: String(input.pool),
            last: String(input.pool + 3),
            requested: '0',
            destination: input.reality_destination,
            names: 'test.local',
            bootstrap: '127.0.0.1',
            resolvers: '127.0.0.1',
            canary: '127.0.0.1',
            canaryPort: String(input.canary_port)
        }))
            await field(key).fill(value);
        await page.getByLabel(new RegExp(labels.approveChoices)).check();
        const plan = await action(labels.generate, path + '/setup-plan');
        assert.deepEqual(plan.choices.allowed_next_nodes, []);
        const fingerprint = createHash('sha256').update(new X509Certificate(material.ca_pem).raw).digest('hex');
        assert.equal(fingerprint, material.ca_fingerprint);
        // Copy from the real clipboard and preserve the browser download bytes.
        phase = 'normal_UI_restricted_input_download';
        for (const [key, value] of Object.entries({
            controller: input.node_origin,
            trustKey: input.release_key_file,
            trustHash: input.key_sha256,
            installerHash: input.installer_sha256,
            caFile: '/secure/node-control-ca.pem',
            caFingerprint: fingerprint,
            apiEndpoint: new URL(origin).host,
            protectEndpoints: new URL(input.node_origin).host,
            inputFile: '/secure/node-setup.input'
        }))
            await field(key).fill(value);
        await field('approveTrust').check();
        const shown = await field('command').inputValue();
        await button('copyCommand').click();
        const copied = await page.evaluate(() => navigator.clipboard.readText());
        assert.equal(copied, shown);
        assert.ok(copied.includes(input.installer_sha256));
        assert.ok(!copied.includes(material.token));
        const commandFile = resolve(output, 'copied-command.txt');
        await writeFile(commandFile, copied, { mode: 0o600 });
        checks.push('actual_clipboard_equals_UI_command_with_independently_approved_paths_and_hashes');
        await field('approveInput').check();
        const waitDownload = page.waitForEvent('download');
        await button('downloadInput').click();
        const download = await waitDownload;
        const inputFile = resolve(output, 'node-setup.input');
        await download.saveAs(inputFile);
        await chmod(inputFile, 0o600);
        const raw = JSON.parse(await readFile(inputFile, 'utf8'));
        assert.deepEqual(raw.plan, plan);
        assert.equal(raw.enrollment_token, material.token);
        const caFile = resolve(output, 'node-control-ca.pem');
        await writeFile(caFile, material.ca_pem, { mode: 0o600 });
        await atomic(resolve(output, 'install-request.json'), {
            node_id: material.node_id,
            input_file: inputFile,
            command_file: commandFile,
            ca_file: caFile,
            ca_fingerprint: fingerprint
        });
        checks.push('new_identity_plan_and_restricted_input_generated_by_actual_UI');
        phase = input.media_both ? 'documented_media_svc_both_continuation' : 'exact_copied_command_in_media_node_directory';
        let installed;
        const deadline = performance.now() + 180000;
        while (performance.now() < deadline) {
            try {
                installed = JSON.parse(await readFile(resolve(output, 'install-result.json'), 'utf8'));
                break;
            }
            catch (e) {
                if (e.code !== 'ENOENT' && e.name !== 'SyntaxError')
                    throw e;
            }
            await page.waitForTimeout(200);
        }
        assert.equal(installed?.result, 'pass', 'formal installation handoff failed');
        checks.push(input.media_both ? 'formal_media_svc_both_continuation_exit0' : 'exact_page_command_installer_exit0');
        phase = 'explicit_UI_report_apply_current_observation';
        await button('refresh').click();
        await page.getByRole('heading', {
            name: labels.status + ': ' + labels.states.reported,
            exact: true
        }).waitFor();
        await field('approveReport').check();
        const applied = await action(labels.apply, path + '/setup-apply');
        assert.equal(applied.state, 'observing');
        if (observer) {
            await observer({
                nodeId: material.node_id,
                plan: plan.plan,
                revision: applied.node_revision,
                click: () => button('observe').click(),
            });
        } else {
            await button('observe').click();
            await waitReady(path);
        }
    }
    checks.push('explicit_UI_report_apply_current_ready');
    await page.screenshot({
        path: resolve(output, 'ready.png'),
        fullPage: true
    });
    assert.equal(errors.length, 0);
    await Promise.all(pending);
    if (input.candidate_assets) {
        assert.ok(assets.some(asset => /\/LiveNodeSetupPage-.*\.js$/.test(asset.path)));
        for (const asset of assets) {
            assert.equal(asset.status, 200);
            assert.equal(asset.sha256, input.candidate_assets[asset.path.slice(1)]);
        }
        checks.push('actual_HTTPS_assets_match_independently_verified_signed_candidate_inventory');
    }
}
catch (e) {
    failure = {
        first_step: phase,
        type: e.name
    };
    process.exitCode = 1;
    await writeFile(resolve(output, 'private-error.txt'), String(e.stack).replace(/https?:\/\/[^\s"'<>]+/g, '[URL redacted]'), { mode: 0o600 });
    if (page)
        await page.screenshot({
            path: resolve(output, 'first-failure.png'),
            fullPage: true
        }).catch(() => {
        });
}
// Keep credentials private and always release the browser.
finally {
    if (context)
        for (const cookie of await context.cookies())
            secrets.push(cookie.value);
    await Promise.all(pending);
    await writeFile(
        resolve(output, 'browser-secrets.json'),
        JSON.stringify({
            secrets_base64: secrets.filter(Boolean).map(x => Buffer.from(x).toString('base64'))
        }),
        { mode: 0o600 }
    );
    await atomic(resolve(output, 'result.json'), {
        result: failure ? 'fail' : 'pass',
        failure,
        checks,
        seconds: (performance.now() - start) / 1000,
        pageErrors: errors,
        servedAssets: assets
    });
    await browser?.close();
    console.log(JSON.stringify({
        result: failure ? 'fail' : 'pass',
        phase
    }));
}
