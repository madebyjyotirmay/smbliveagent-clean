import {AudioCapture} from './audio-capture.js';
import {AudioPlayback} from './audio-playback.js';
const panel = document.createElement('section');
panel.id = 'liveVoicePanel'; panel.hidden = true;
panel.className = 'live-panel voice-split'; panel.setAttribute('aria-label', 'Voice growth assistant');
panel.innerHTML = `<div class="voice-panel-heading"><strong>Growth Officer</strong><button id="liveHide" class="secondary" aria-label="Hide voice controls">×</button></div><p class="voice-privacy">Hindi · English · Hinglish. Audio processed by Google. Avoid customer names and phone numbers.</p>
<div class="live-controls"><button id="liveMute" disabled>Mute microphone</button><button id="liveStop" disabled>End session</button></div>
<p id="liveStatus" role="status">Voice is off. Dashboard controls are available.</p>
<div id="liveTranscript" role="log" aria-label="Conversation transcript"></div>
<div id="liveProposal" hidden><p id="liveReadback"></p><button id="liveConfirm">Confirm this exact action</button><button id="liveCancel">Cancel action</button></div>`;
const bubble = document.createElement('button');
bubble.id = 'liveStart'; bubble.type = 'button'; bubble.className = 'voice-bubble';
bubble.setAttribute('aria-label','Start voice'); bubble.title = 'Start voice';
bubble.setAttribute('aria-controls',panel.id); bubble.setAttribute('aria-expanded','false');
bubble.dataset.state = 'idle';
bubble.innerHTML = `<svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/></svg><span class="voice-bubble-dot" aria-hidden="true"></span>`;
document.body.append(panel,bubble);
const el = id => document.getElementById(id);
const capture = new AudioCapture(), playback = new AudioPlayback();
let socket, actionId = sessionStorage.getItem('pendingLiveAction'), starting = false, muted = false, stopping = false, readbackTimer;
const status = text => { el('liveStatus').textContent = text; };
function showPanel(open) {
  panel.hidden = !open;
  document.body.classList.toggle('voice-panel-open',open);
  bubble.setAttribute('aria-expanded',String(open));
  const label = socket || starting ? `${open ? 'Hide' : 'Show'} voice controls` : 'Start voice';
  bubble.setAttribute('aria-label',label); bubble.title = label;
}
function voiceState(value) {
  bubble.dataset.state = muted && socket ? 'muted' : value;
  const active = Boolean(socket || starting);
  bubble.setAttribute('aria-label',active ? `${panel.hidden ? 'Show' : 'Hide'} voice controls (${bubble.dataset.state})` : 'Start voice');
  bubble.title = active ? `Voice ${bubble.dataset.state} · ${panel.hidden ? 'Show' : 'Hide'} controls` : 'Start voice';
}
el('liveHide').onclick = () => { showPanel(false); bubble.focus(); };
panel.addEventListener('keydown', event => { if (event.key === 'Escape') { showPanel(false); bubble.focus(); } });
const wsURL = path => `${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}${path}`;
async function post(path) {
  const response = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'},body:'{}'});
  const result = await response.json(); if (!response.ok) throw new Error(result.error || 'Request failed'); return result;
}
async function stop(message = 'Voice ended. Dashboard controls are available.') {
  if (stopping) return; stopping = true;
  clearTimeout(readbackTimer);
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({type:'session.stop'}));
  socket?.close(); socket = null;
  await Promise.all([capture.stop(), playback.stop()]);
  el('liveStop').disabled = true; el('liveMute').disabled = true;
  starting = false; stopping = false; voiceState('idle'); status(message);
}
el('liveStart').onclick = async () => {
  if (starting || socket) { showPanel(panel.hidden); return; }
  showPanel(true); starting = true; voiceState('connecting');
  try {
    const session = await post('/api/live/sessions');
    if (!session.enabled) throw new Error('Voice is disabled on this server. Enable Live in the backend configuration.');
    await playback.start();
    await capture.start(frame => { if (socket?.readyState === WebSocket.OPEN && socket.bufferedAmount < 64000) socket.send(frame); });
    muted = false; capture.mute(false); el('liveMute').textContent = 'Mute microphone';
    socket = new WebSocket(wsURL('/ws/live')); socket.binaryType = 'arraybuffer';
    el('liveStop').disabled = false;
    status('Connecting to the Growth Officer…');
    socket.onmessage = ({data}) => {
      if (data instanceof ArrayBuffer) { playback.push(data); voiceState('speaking'); return; }
      const event = JSON.parse(data), p = event.payload || {};
      if (event.type === 'context.changed') {
        actionId = null; sessionStorage.removeItem('pendingLiveAction');
        el('liveProposal').hidden = true;
        window.dispatchEvent(new Event('dashboard-committed'));
        status(`Analysis complete. Using run #${p.run_id}.`);
      }
      if (event.type === 'session.ready') { status('Listening. You can interrupt at any time.'); voiceState('listening'); el('liveMute').disabled = false; }
      if (event.type === 'session.error') { showPanel(true); stop(p.message); }
      if (event.type === 'session.closed') stop();
      if (event.type === 'audio.interrupted') { playback.clear(); voiceState('listening'); clearTimeout(readbackTimer); el('liveConfirm').disabled = true; status('Interrupted. Review the latest action before confirming.'); }
      if (event.type === 'transcript.partial') {
        const line = document.createElement('p'); line.textContent = `${p.speaker}: ${p.text}`; el('liveTranscript').append(line);
        while (el('liveTranscript').children.length > 60) el('liveTranscript').firstChild.remove();
        el('liveTranscript').scrollTop = el('liveTranscript').scrollHeight;
      }
      if (event.type === 'transcript.final') {
        clearTimeout(readbackTimer);
        readbackTimer = setTimeout(() => { if (socket?.readyState === WebSocket.OPEN) { socket.send(JSON.stringify({type:'readback.completed'})); voiceState('listening'); } }, Math.max(0, (playback.next - (playback.context?.currentTime || 0)) * 1000) + 100);
      }
      if (event.type === 'action.proposed') {
        showPanel(true);
        actionId = p.action_id; sessionStorage.setItem('pendingLiveAction',actionId); el('liveReadback').textContent = p.summary; el('liveProposal').hidden = false; el('liveConfirm').disabled = false;
      }
      if (event.type === 'planning.started') { status(`Gemini strategy review is running on snapshot #${p.run_id}. You can keep talking.`); window.dispatchEvent(new CustomEvent('live-planning',{detail:p})); }
      if (event.type === 'dashboard.focus') window.dispatchEvent(new CustomEvent('live-focus',{detail:p}));
      if (event.type === 'tool.started') { voiceState('working'); status(`Working: ${p.name.replaceAll('_',' ')}…`); }
      if (event.type === 'tool.finished') { voiceState('listening'); status(p.result?.error || 'Listening.'); if (p.result?.committed) { el('liveProposal').hidden = true; actionId = null; sessionStorage.removeItem('pendingLiveAction'); } }
    };
    socket.onerror = () => stop('Voice connection failed. Dashboard controls are available.');
    socket.onclose = () => { if (!stopping && socket) stop(); };
  } catch (error) { await stop(error.message); showPanel(true); }
};
el('liveStop').onclick = () => stop();
el('liveMute').onclick = () => {
  muted = !muted; capture.mute(muted); el('liveMute').textContent = muted ? 'Unmute microphone' : 'Mute microphone';
  voiceState(muted ? 'muted' : 'listening');
  if (muted && socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({type:'mic.mute'}));
};
for (const [id,operation] of [['liveConfirm','confirm'],['liveCancel','cancel']]) el(id).onclick = async () => {
  if (!actionId) return;
  el(id).disabled = true;
  try { const result = await post(`/api/live/actions/${actionId}/${operation}`); status(result.committed ? 'Action committed. No messages sent.' : 'Action canceled.'); el('liveProposal').hidden = true; actionId = null; sessionStorage.removeItem('pendingLiveAction'); }
  catch (error) { status(error.message); } finally { el(id).disabled = false; }
};
let eventSocket, retry;
function dashboard() {
  eventSocket = new WebSocket(wsURL('/ws/dashboard'));
  eventSocket.onopen = () => eventSocket.send(JSON.stringify({type:'dashboard.resume',cursor:Number(sessionStorage.getItem('dashboardCursor') || 0)}));
  eventSocket.onmessage = ({data}) => {
    const event = JSON.parse(data);
    if (event.type === 'demo.reset') window.dispatchEvent(new Event('demo-reset'));
    if (event.cursor) sessionStorage.setItem('dashboardCursor',String(event.cursor));
    if (event.type !== 'dashboard.heartbeat') window.dispatchEvent(new CustomEvent('dashboard-committed',{detail:event}));
  };
  eventSocket.onclose = () => { retry = setTimeout(dashboard,2000); };
}
dashboard();
window.addEventListener('demo-reset', () => {
  actionId = null; sessionStorage.removeItem('pendingLiveAction');
  el('liveProposal').hidden = true; el('liveTranscript').replaceChildren();
  clearTimeout(readbackTimer);
  stop('Demo reset. Week 4 is staged; select Analyse change or start voice.');
});
window.addEventListener('pagehide', () => { clearTimeout(retry); eventSocket.onclose = null; eventSocket.close(); stop(); });

if (actionId) {
  fetch(`/api/live/actions/${encodeURIComponent(actionId)}`).then(async response => {
    const receipt = await response.json();
    if (!response.ok) throw new Error(receipt.error);
    if (receipt.committed) { status('Recovered receipt: action committed. No messages sent.'); actionId = null; sessionStorage.removeItem('pendingLiveAction'); }
    else if (!receipt.canceled) { showPanel(true); el('liveReadback').textContent = receipt.summary; el('liveProposal').hidden = false; }
    else { actionId = null; sessionStorage.removeItem('pendingLiveAction'); }
  }).catch(error => status(error.message));
}
