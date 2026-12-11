// Independent, dependency-free SuperGauge A2A 1.0 exchange client (Node 22+).
import { readFile } from 'node:fs/promises';

const URI = 'https://superqode.dev/extensions/supergauge/v1';
const [origin, recordPath, manifestPath] = process.argv.slice(2);
if (!origin || !recordPath) throw new Error('Usage: node supergauge-client.mjs ORIGIN RECORD.json [MANIFEST.json]');
const recordJson = await readFile(recordPath, 'utf8');
JSON.parse(recordJson);
const cardResponse = await fetch(new URL('/.well-known/agent-card.json', origin));
if (!cardResponse.ok) throw new Error('Agent Card discovery failed');
const card = await cardResponse.json();
if (!card.capabilities?.extensions?.some(ext => ext.uri === URI)) throw new Error('Profile not advertised');
const iface = card.supportedInterfaces.find(item => item.protocolVersion === '1.0' && item.protocolBinding === 'HTTP+JSON');
if (!iface) throw new Error('No A2A 1.0 HTTP+JSON interface');
const payload = { operation: 'exchange-record', recordJson };
if (manifestPath) payload.manifestJson = await readFile(manifestPath, 'utf8');
const response = await fetch(iface.url.replace(/\/$/, '') + '/message:send', {
  method: 'POST',
  headers: { 'Content-Type': 'application/a2a+json', 'A2A-Version': '1.0', 'A2A-Extensions': URI },
  body: JSON.stringify({
    message: { messageId: crypto.randomUUID(), role: 'ROLE_USER', extensions: [URI], parts: [{ data: payload }] },
    configuration: { acceptedOutputModes: ['application/json'] },
  }),
});
if (!response.ok) throw new Error('A2A request failed: ' + response.status);
if (!(response.headers.get('A2A-Extensions') || '').split(',').map(s => s.trim()).includes(URI)) throw new Error('Activation not confirmed');
const wire = await response.json();
const task = wire.task ?? wire.result?.task;
const artifact = task?.artifacts?.find(item => item.extensions?.includes(URI));
const result = artifact?.parts?.find(part => part.data)?.data;
if (!result || result.recordJson !== recordJson) throw new Error('Serialized record was not preserved');
if (result.authorizationGranted !== false || result.checks.signature !== 'notChecked' || result.checks.evidenceReplay !== 'notChecked') {
  throw new Error('Audit claimed unverified authority or evidence');
}
console.log(JSON.stringify({ highestLevelMet: result.highestLevelMet, checks: result.checks, profileFailures: result.profileFailures, bindingFailures: result.bindingFailures, recordPreserved: true }));
