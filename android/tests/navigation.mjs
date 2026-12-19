// Deterministic DOM adapter contract checks, not emulator or phone acceptance.
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';

const script = readFileSync(new URL('../assets/watchtower-client.js', import.meta.url), 'utf8');
function navigate(target, {modern=true, allowed=true}={}) {
  const calls=[];
  const controls=new Map();
  const node=(name,extra={})=>({click(){calls.push(name);},scrollIntoView(){calls.push(`scroll:${name}`);},...extra});
  const mode=target==='talk'?'visitor':'observer';
  const panel=target==='talk'?'talk':target==='history'?'events':'resident';
  controls.set(`[data-mode="${mode}"]`,node(mode,{getAttribute(){return 'page';}}));
  controls.set(`[data-tab="${panel}"]`,node(panel));
  controls.set('.page-top',node('top'));
  controls.set('.details',node('details'));
  if(modern){
    controls.set('[data-feed="events"]',node('feed-events',{disabled:!allowed}));
    controls.set('[data-mobile-view="activity"]',node('mobile-activity'));
    controls.set('[data-mobile-view="workspace"]',node('mobile-workspace'));
    controls.set('[data-inspector="resident"]',node('inspector-resident'));
    controls.set('.activity-feed',node('feed'));
  }
  const window={addEventListener(){}};window.top=window;window.window=window;
  const document={addEventListener(){},querySelector:s=>controls.get(s)};
  vm.runInNewContext(`(${script})("disposable-message-token")`,{
    window,document,location:{origin:'https://synthetic.example'},
    URL:{createObjectURL(){},revokeObjectURL(){}},Blob,Date,Map,Set,
    setTimeout(){throw new Error('Unexpected retry for an available control');},
  });
  window.__watchtowerAndroid(target);
  return calls;
}
assert.deepEqual(navigate('history'),['mobile-activity','feed-events','scroll:feed']);
assert.deepEqual(navigate('history',{allowed:false}),[]);
assert.deepEqual(navigate('history',{modern:false}),['events','scroll:details']);
assert.deepEqual(navigate('world'),['mobile-workspace','inspector-resident','resident','scroll:top']);
assert.deepEqual(navigate('world',{modern:false}),['resident','scroll:top']);
assert.deepEqual(navigate('talk'),['talk','scroll:details']);
console.log('6 Android navigation adapter cases passed (synthetic DOM; no phone or model).');
