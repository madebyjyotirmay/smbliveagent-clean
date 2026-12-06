const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
test('worklet resamples 48kHz mono into bounded 16kHz signed PCM', () => {
  const frames = [];
  let Processor;
  const context = {sampleRate:48000,Int16Array,AudioWorkletProcessor:class {constructor(){this.port={postMessage:data=>frames.push(new Int16Array(data))};}},registerProcessor:(name,p)=>{Processor=p;}};
  vm.runInNewContext(fs.readFileSync('static/pcm-worklet.js','utf8'),context);
  const processor = new Processor();
  for(let i=0;i<375;i++) processor.process([[new Float32Array(128).fill(.5)]]);
  const count = frames.reduce((sum,f)=>sum+f.length,0);
  assert.ok(count>=15998 && count<=16000);
  assert.ok(frames.every(f=>Array.from(f).every(v=>v===16384)));
  assert.ok(processor.samples.length<4);
});
test('playback interruption clears every scheduled source and resets time', async () => {
  let Playback;
  vm.runInNewContext(fs.readFileSync('static/audio-playback.js','utf8').replace('export class','class')+'\nglobalThis.Playback=AudioPlayback;', {globalThis:{}});
  const scope={};vm.createContext(scope);
  vm.runInContext(fs.readFileSync('static/audio-playback.js','utf8').replace('export class','class')+'\nglobalThis.Playback=AudioPlayback;',scope);
  Playback=scope.Playback;
  let stopped=0;
  const playback=new Playback();playback.next=5;
  playback.nodes.add({stop(){stopped++;}});playback.nodes.add({stop(){stopped++;}});
  playback.clear();assert.equal(stopped,2);assert.equal(playback.nodes.size,0);assert.equal(playback.next,0);
});
