// Does what Proton VPN's extension does: closes everything off as it starts, then connects again if it was connected
// (its server's in chrome.storage.session), or lets go
const LEFT_OUT = ['api.test', 'localhost', '127.0.0.1', '127.0.0.0/8', '10.0.0.0/8', '[::1]', '<local>'];
const fixed = (scheme, host, port) => ({ mode: 'fixed_servers', rules: { singleProxy: { scheme, host, port }, bypassList: LEFT_OUT } });
self.log = [];
self.asked = 0;
const set = (value) => new Promise((done) => chrome.proxy.settings.set({ value, scope: 'regular' }, () => {
  const error = chrome.runtime.lastError?.message;
  chrome.proxy.settings.get({}, (now) => done({ error: error || null, control: now.levelOfControl }));
}));
self.firefox = Boolean(chrome.proxy.onRequest);
set(fixed('https', 'localhost', 9));
chrome.webRequest.onAuthRequired.addListener((details, answer) => {
  self.asked += 1;
  self.challenge = [details.isProxy, details.challenger.host];
  answer({ authCredentials: { username: 'me', password: self.wrong ? 'no' : 'open sesame' } });
}, { urls: ['<all_urls>'] }, ['asyncBlocking']);
chrome.proxy.onProxyError.addListener((event) => self.log.push(event.error));
chrome.proxy.settings.onChange.addListener((event) => self.log.push('changed: ' + event.levelOfControl));
const connect = async (server) => {
  await chrome.storage.session.set({ server });
  self.said = await set(fixed('https', server.host, server.port));
  if (self.said.error) await chrome.storage.session.remove('server');
  return self.said;
};
chrome.storage.session.get('server').then(({ server }) => (server ? connect(server) : chrome.proxy.settings.clear({})));
chrome.runtime.onMessage.addListener((message, _, answer) => {
  if (message.connect) connect(message.connect).then(answer); else chrome.proxy.settings.clear({}, () => answer('off'));
  return true;
});
