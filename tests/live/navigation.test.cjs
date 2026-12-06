const test = require('node:test');
const assert = require('node:assert/strict');
const navigation = require('../../static/dashboard-navigation.js');
function element() {
  return {open:false, attributes:{}, scrolled:0, focused:0,
    scrollIntoView(options) { assert.equal(options.block,'start'); this.scrolled++; },
    focus(options) { assert.equal(options.preventScroll,true); this.focused++; },
    hasAttribute(key) { return key in this.attributes; },
    setAttribute(key,value) { this.attributes[key]=value; }};
}
function fixture() {
  const nodes = Object.fromEntries(['metrics','campaigns','agent-trace','analysis-bulletin'].map(id=>[id,element()]));
  const summary = element(), campaign = element();
  nodes['agent-trace'].querySelector = () => summary;
  return {nodes,summary,campaign,document:{getElementById:id=>nodes[id],querySelector:selector=>selector==='[data-id="7"]'?{closest:()=>campaign}:null}};
}
test('business summary scrolls and focuses the metric strip',()=>{
  const f=fixture(); assert.equal(navigation.focus(f.document,{section:'summary'}),true);
  assert.equal(f.nodes.metrics.scrolled,1); assert.equal(f.nodes.metrics.focused,1);
  assert.equal(f.nodes.campaigns.scrolled,0);
});
test('campaign completion targets campaign section and campaign selection targets its card',()=>{
  const f=fixture(); navigation.focus(f.document,{section:'campaigns'});
  assert.equal(f.nodes.campaigns.focused,1);
  navigation.focus(f.document,{campaign_id:7});
  assert.equal(f.campaign.focused,1); assert.equal(f.campaign.attributes.tabindex,'-1');
});
test('explanation expands both disclosures and focuses their heading',()=>{
  const f=fixture(); navigation.focus(f.document,{section:'steps'});
  assert.equal(f.nodes['agent-trace'].open,true); assert.equal(f.nodes['analysis-bulletin'].open,true);
  assert.equal(f.summary.focused,1);
});
test('unknown destinations and invalid campaign IDs do not navigate',()=>{
  const f=fixture();
  for (const request of [{section:'unknown'},{campaign_id:'7'},{campaign_id:-1},{campaign_id:999}]) assert.equal(navigation.focus(f.document,request),false);
  assert.equal(f.nodes.metrics.scrolled,0);
});
test('only fresh completed analysis or planning events navigate, never reconnect history or failures',()=>{
  for(const type of ['analysis.completed','planning.completed']) {
    assert.equal(navigation.completed({type,replayed:false}),true);
    assert.equal(navigation.completed({type,replayed:true}),false);
  }
  for(const type of ['planning.failed','campaign.changed','dashboard.resync','demo.reset']) assert.equal(navigation.completed({type}),false);
  assert.equal(navigation.completed(undefined),false);
});

test('planning trace navigation opens and focuses only the requested disclosure',()=>{
  const f=fixture();
  assert.equal(navigation.focus(f.document,{section:'planning_trace'}),true);
  assert.equal(f.nodes['agent-trace'].open,true);
  assert.equal(f.nodes['analysis-bulletin'].open,false);
  assert.equal(f.summary.focused,1);
});
