const $=id=>document.getElementById(id);
const base=new URL('./',location.href.endsWith('/watchtower')?location.href+'/':location.href);
const pendingKey=`watchtower-management-operation:${base.origin}${base.pathname}`;
let session=null,view='overview',selected='',overview=null,record=null,period='since_visit',digest=null;
let pending=JSON.parse(localStorage.getItem(pendingKey)||'null');
let generation=0,lastFetch=0,reply=null;
const mailDraft={body:'',kind:'note'};
const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const button=(text,fn)=>{const n=el('button',text);n.type='button';n.onclick=()=>run(fn);return n;};
const time=value=>value&&/(Z|[+-]\d\d:\d\d)$/.test(value)?new Date(value).toLocaleString(undefined,{timeZoneName:'short'}):value?`${value} (timezone unavailable)`:'Unavailable';
const pretty=value=>String(value??'Unavailable').replaceAll('_',' ');
const permitted=role=>session?.roles?.includes(role);
function lifecycleEnabled(action,health){const state=health?.state;const stale=!health?.expires_at||health.expires_at*1000<Date.now();if(stale||!selected||pending||['unknown','disconnected','starting','stopping'].includes(state))return false;if(state==='failure')return ['restart','stop'].includes(action);if(action==='start')return state==='stopped';if(action==='pause')return ['running','inference_in_progress','waiting'].includes(state);if(action==='resume')return state==='paused';if(action==='restart'||action==='stop')return !['stopped'].includes(state);return false;}
function confirmOperation(message){return new Promise(resolve=>{const dialog=$('confirmation');$('confirmation-description').textContent=message;const finish=value=>{dialog.close();resolve(value);};$('confirm-cancel').onclick=()=>finish(false);$('confirm-apply').onclick=()=>finish(true);dialog.oncancel=event=>{event.preventDefault();finish(false);};dialog.showModal();$('confirm-cancel').focus();});}
function error(err){$('error').textContent=err.message||String(err);}
async function run(fn){$('error').textContent='';try{await fn();}catch(err){error(err);}}
async function api(path,data){const response=await fetch(new URL(`api/${path}`,base),{method:data===undefined?'GET':'POST',credentials:'same-origin',headers:data===undefined?{}:{'Content-Type':'application/json','X-Yggdrasil-CSRF':session?.csrf||''},body:data===undefined?undefined:JSON.stringify(data)});const result=await response.json();if(!response.ok){if(response.status===401){session=null;$('workspace').hidden=true;$('pairing').hidden=false;}throw Error(result.error||`Request failed (${response.status})`);}lastFetch=Date.now();$('connection').textContent='Management connected · private session';return result;}
function details(title,value){const n=el('details');n.append(el('summary',title),el('pre',JSON.stringify(value,null,2)));return n;}
function stateLabel(runtime,world=selected){const stale=runtime?.expires_at*1000<Date.now();const n=el('span',stale?'Stale health sample':pretty(runtime?.state||'unknown'),`state ${runtime?.state||''}`);if(runtime?.expires_at)n.dataset.expires=runtime.expires_at;if(world)n.dataset.runtimeWorld=world;return n;}
function heading(title,note){$('content').replaceChildren(el('h1',title));if(note)$('content').append(el('p',note,'meta'));}
function openWorld(id,target='worlds'){selected=id;$('world-select').value=id;view=target;return refresh();}
function eventRow(event){const row=el('article',undefined,'record');row.id=`event-${event.id}`;row.append(el('strong',event.display||event.summary),el('p',`${time(event.utc)} · ${event.origin} · ${event.kind} · Event ${event.id}`,'meta'),details('Original event',event));return row;}
function selectedWorld(){return overview?.worlds.find(item=>item.world===selected);}
async function init(){session=await api('session');$('pairing').hidden=session.paired;$('workspace').hidden=!session.paired;if(!session.paired){$('pair-status').textContent=session.confirmation?`Confirm ${session.confirmation} on the host.`:'Pairing approval is required.';return;}await refresh();if(pending)await recover();}
$('pair-form').onsubmit=e=>{e.preventDefault();run(async()=>{const data=Object.fromEntries(new FormData(e.target));data.label=data.label.replace('’',"'");const r=await api('pair',data);$('pair-status').textContent=`Confirm ${r.confirmation} on the Windows host, then check approval.`;});};
$('activate').onclick=()=>run(async()=>{await api('activate',{});await init();});
$('world-select').onchange=()=>{document.querySelectorAll('[data-lifecycle-action]').forEach(control=>control.disabled=true);run(()=>openWorld($('world-select').value,view==='overview'?'worlds':view));};
$('refresh').onclick=()=>run(refresh);
document.querySelectorAll('[data-view]').forEach(n=>n.onclick=()=>run(async()=>{view=n.dataset.view;await refresh();}));
async function refresh(){const mine=++generation;reply=null;
  {const next=await api('overview');if(mine!==generation)return;overview=next;
    if(!selected||!next.worlds.some(w=>w.world===selected))selected=next.selected||next.worlds[0]?.world||'';
    const options=next.worlds.map(w=>{const n=el('option',`${w.name} · ${w.resident?.name||'Unawakened'} · ${pretty(w.runtime.state)}`);n.value=w.world;return n;});
    $('world-select').replaceChildren(...options);$('world-select').value=selected;
  }
  document.querySelectorAll('[data-view]').forEach(n=>n.setAttribute('aria-current',n.dataset.view===view?'page':'false'));
  if(view==='overview'){heading('While you were away','Select a world for source-linked activity, resident records and controls.');const grid=el('div',undefined,'grid');for(const w of overview?.worlds||[]){const card=el('article',undefined,'card');card.dataset.worldCard=w.world;const queue=w.runtime.inference_queue;const resources=w.runtime.resources;card.append(el('h2',w.name),stateLabel(w.runtime,w.world),el('p',w.resident?.name||'No awakened resident'),el('p',`Resident location: ${w.location||'Unavailable'}`),el('p',w.last_successful_decision?.display||'No accepted decision recorded.'),el('p',time(w.last_successful_decision?.utc),'meta'),el('p',queue?`Shared inference queue: ${queue.queued} queued · ${queue.in_flight?'in flight':'idle'} · oldest wait ${Number(queue.oldest_wait_seconds||0).toFixed(1)} s`:'Shared inference queue unavailable','meta'),...(resources?[el('p',`Worker ${w.runtime.pid||'PID unavailable'} · ${(resources.rss_bytes/1048576).toFixed(0)} MiB · ${Number(resources.cpu_percent||0).toFixed(1)}% CPU`,'meta')]:[]),button('Observe world',()=>openWorld(w.world)),el('p',w.world,'meta'));grid.append(card);}$('content').append(grid);if(!overview?.worlds.length)$('content').append(el('p',permitted('observe')?'No worlds registered. Create one explicitly in World Manager.':'Observation permission is required.'));}
  else if(view==='inbox'){await renderInbox(mine);}
  else if(view==='administration'){await renderAdmin();}
  else if(selected&&permitted('observe')){const next=await api(`world?world=${selected}`);if(mine!==generation)return;record=next;if(view==='activity')await renderActivity(mine);else renderWorld();}
  else heading('No world selected','Observation permission and a registered world are required.');
  $('notice').textContent='';
}
function renderWorld() {
  heading(record.name,`World ${record.world} · Resident ${record.resident_id}`);
  $('content').append(stateLabel(record.runtime),el('h2',record.resident?.name||'Awaiting awakening'));
  const live=record.runtime.world===record.world&&!['stopped','disconnected','unknown','failure','paused'].includes(record.runtime.state);
  const location=el('p',`Resident location: ${live?record.runtime.location||record.location:record.location}${live?'':' (last saved)'}`);
  location.dataset.locationWorld=record.world;
  const activity=el('p',`${live?'Current activity':record.runtime.status?.paused?'Activity suspended (autonomy paused)':'Last recorded activity'}: ${(live?record.runtime.activity:record.recorded_activity)?.label||'Unavailable'}`);
  activity.dataset.activityWorld=record.world;
  const decision=el('p',`Latest successful decision: ${record.last_successful_decision?.display||'None recorded'}`);
  decision.dataset.decisionWorld=record.world;
  $('content').append(location,activity,decision,
    el('p',`${time(record.last_successful_decision?.utc)} · ${record.seconds_since_decision===null?'Elapsed time unavailable':Math.floor(record.seconds_since_decision)+' wall seconds since accepted decision'} (at snapshot)`,'meta'));
  if(record.runtime?.inference_queue){const q=record.runtime.inference_queue;$('content').append(el('p',`Shared inference admission: ${q.queued} queued · ${q.in_flight?'one request in flight':'no request in flight'} · ${Number(q.oldest_wait_seconds||0).toFixed(1)} s oldest wait · ${q.completed} completed · ${q.cancelled} cancelled`,'meta'));}
  if(record.runtime?.configuration)$('content').append(details('Effective world runtime configuration',record.runtime.configuration));
  const progress=record.runtime.activity_progress||record.activity_progress,elapsed=progress?.elapsed_world_seconds;
  $('content').append(el('p',`Time since activity began: ${elapsed===null||elapsed===undefined?'Unavailable':elapsed+' world seconds'} (at snapshot)`,'meta'));
  if(progress?.duration_elapsed)$('content').append(el('p','The recorded activity duration has elapsed; this is not proof that inference is running.','meta'));
  if(record.current_reading){const read=record.current_reading;$('content').append(el('h2','Current reading selection'),el('p',`${read.title||'Title unavailable'} · Passage ${read.passage??'unavailable'} of ${read.total_passages??'unknown'} · ${read.percent_encountered??'Unknown'}% encountered · ${read.new_material===true?'New material':read.new_material===false?'Previously encountered material':'Novelty unavailable'}`),el('p',read.source+' · snapshot, not an inferred completion','meta'));}
  if(record.last_reading) $('content').append(el('h2','Last recorded reading'),eventRow(record.last_reading));
  const actions=el('div',undefined,'actions');
  actions.append(button('Review activity',()=>{view='activity';return refresh();}),
    button('Open correspondence',()=>{view='inbox';return refresh();}));
  $('content').append(actions);
  for(const [title,kinds] of [['Journal',['reflect']],['Writings and creations',null]]) {
    const collection=el('section');collection.append(el('h2',title));
    const entries=record.artifacts.filter(a=>kinds?kinds.includes(a.kind):a.kind!=='reflect');
    if(!entries.length)collection.append(el('p','No recorded items.'));
    for(const a of entries) {
      const d=el('details');d.append(el('summary',`${a.title} · ${a.kind}`),el('p',time(a.utc),'meta'),el('article',a.body,'reader'));
      collection.append(d);
    }
    $('content').append(collection);
  }
  $('content').append(details('Resident-authored intentions and project records',record.intentions),details('Archive discoveries',record.discoveries));
  for(const note of record.reading_notes||[]){const n=el('details');n.append(el('summary',note.title),el('p',time(note.utc),'meta'),el('article',note.body,'reader'));$('content').append(n);}
}
async function renderActivity(mine){heading('Activity review',`${record.name} · ${record.world} · Recorded world time is separate from event timestamps.`);const filter=el('label','Review period');const select=el('select');for(const [key,label] of Object.entries({since_visit:'Since last reviewed visit',hour:'Last hour',four_hours:'Last four hours',overnight:'Overnight · last 12 hours',day:'Last 24 hours'})){const o=el('option',label);o.value=key;select.append(o);}select.value=period;select.onchange=()=>run(async()=>{period=select.value;await refresh();});filter.append(select);$('content').append(filter);digest=await api(`digest?world=${selected}&period=${period}`);if(mine!==generation)return;const grid=el('div',undefined,'grid');for(const [key,value] of Object.entries(digest.groups)){const card=el('details',undefined,'card');card.append(el('summary',`${pretty(key)}: ${value.count} recorded events`));for(const id of value.event_ids){card.append(button(`View source event ${id}`,()=>showEvent(id)));}if(value.more)card.append(el('p','More source events are available through the paginated event history.'));grid.append(card);}$('content').append(grid,el('p','Longest consecutive resident waiting sequence: '+digest.longest_consecutive_waiting_actions+' recorded actions.','meta'),el('p',digest.note,'meta'),button('Mark through this event as reviewed',async()=>{await api('review',{world:selected,through_event:digest.through_event});$('notice').textContent='Review position saved for Matthew.';}),el('h2','Source event history'));const list=el('div');list.id='events';for(const e of record.events)list.append(eventRow(e));$('content').append(list);if(record.before){const more=button('Older events',async()=>{const r=await api(`world?world=${selected}&before=${record.before}`);for(const e of r.events)list.append(eventRow(e));record.events.push(...r.events);record.before=r.before;more.hidden=!r.before;});$('content').append(more);}}
async function showEvent(id){let e=record.events.find(e=>e.id===id);while(!e&&record.before){const page=await api(`world?world=${selected}&before=${record.before}`);record.events.push(...page.events);record.before=page.before;e=page.events.find(e=>e.id===id);}if(!e)throw Error('Source event unavailable in this world.');const existing=$(`event-${id}`);if(existing){existing.scrollIntoView({block:'center'});existing.querySelector('details').open=true;}else{const row=eventRow(e);$('events').prepend(row);row.querySelector('details').open=true;row.scrollIntoView({block:'center'});}}
async function renderInbox(mine) {
  heading('Matthew’s inbox','Messages retain their world and resident identity. Replies never switch the running world.');
  if(!permitted('mail')) {$('content').append(el('p','Correspondence permission is required.'));return;}
  const result=await api('inbox');
  if(mine!==generation)return;
  function letterRow(world,letter) {
    const row=el('article',undefined,'record');
    row.append(el('strong',`${letter.sender==='rigr'?'Matthew':'Resident'} · ${letter.kind}`),
      el('p',letter.body),el('p',`${time(letter.sent)} · Letter ${letter.id} · ${letter.received?'Read':'Not marked read'}`,'meta'));
    row.append(button('Reply',()=>{selected=world.world;$('world-select').value=selected;reply=letter.id;
      $('reply-target').textContent=`Reply to letter ${letter.id} in ${world.world_name}`;$('message').focus();}));
    if(letter.recipient==='rigr'&&!letter.received) row.append(button('Mark read',async()=>{
      selected=world.world;
      const fresh=await api('inbox');
      if(fresh.runtime.world!==selected)throw Error('Start this world before marking its mailbox records read.');
      await command('mail-read',fresh.runtime.instance,{id:letter.id});await refresh();
    }));
    return row;
  }
  for(const world of result.worlds) {
    const section=el('section',undefined,'card');
    section.append(el('h2',world.world_name),el('p',`${world.world} · ${world.correspondence} · ${world.unread} unread`,'meta'));
    const letters=el('div');
    for(const letter of world.items)letters.append(letterRow(world,letter));
    section.append(letters);
    if(world.before) {
      let before=world.before;
      const older=button('Older letters',async()=>{
        const page=(await api(`inbox?world=${world.world}&before=${before}`)).worlds[0];
        for(const letter of page.items)letters.prepend(letterRow(world,letter));
        before=page.before;older.hidden=!before;
      });
      section.append(older);
    }
    $('content').append(section);
  }
  const form=el('form');form.id='mail-compose';
  const target=el('p','New letter to the selected world','meta');target.id='reply-target';
  const category=el('label','Category'),select=el('select');select.name='kind';
  for(const kind of ['note','question','share','request','suggestion','invitation']) {
    const option=el('option',kind);option.value=kind;select.append(option);
  }
  category.append(select);
  select.value=mailDraft.kind;select.onchange=()=>{mailDraft.kind=select.value;};
  const label=el('label','Letter'),textarea=el('textarea');
  textarea.id='message';textarea.name='body';textarea.maxLength=1800;textarea.required=true;label.append(textarea);
  textarea.value=mailDraft.body;textarea.oninput=()=>{mailDraft.body=textarea.value;};
  const submit=el('button','Send letter');submit.type='submit';
  form.append(target,category,label,submit,button('Clear reply target',()=>{reply=null;target.textContent='New letter to the selected world';}));
  form.onsubmit=e=>{e.preventDefault();run(async()=>{
    const health=await api('inbox');
    if(health.runtime.world!==selected)throw Error('Start the selected world before sending its letter.');
    const data={...Object.fromEntries(new FormData(form)),request_id:crypto.randomUUID(),...(reply?{reply_to:reply}:{})};
    await command('mail-send',health.runtime.instance,data);textarea.value='';mailDraft.body='';reply=null;await refresh();
  });};
  $('content').append(form,el('p','Sending and marking letters read require the target runtime online. Stopped-world letters remain readable.','meta'));
}
async function renderAdmin(){heading('World administration','Lifecycle commands affect only the selected registered world. Management remains online when it stops.');if(!permitted('control')){$('content').append(el('p','Lifecycle control permission is required.'));return;}const resources=await api('resources');const world=selectedWorld();const health=world?.runtime||resources.runtime;$('content').append(el('h2',world?.name||'No selected world'),stateLabel(health,selected),el('p',resources.runtime.concurrency));const actions=el('div',undefined,'actions');for(const action of ['start','pause','resume','restart','stop']){const b=button(`${pretty(action)} world`,async()=>{if(['stop','restart'].includes(action)&&!await confirmOperation(`${pretty(action)} ${world.name}? Resident records will be preserved.`))return;await command(action,action==='start'?null:world?.runtime?.instance,{});await refresh();});b.dataset.lifecycleAction=action;b.disabled=!lifecycleEnabled(action,health);actions.append(b);}$('content').append(actions,el('p','Unavailable controls require current, unexpired health for this world and no unresolved operation.','meta'),details('Host resources and runtime diagnostics',resources));}
async function command(action,instance,data){if(pending)throw Error('Recover the pending operation before sending another.');pending={action,payload:{world:selected,instance,request_id:crypto.randomUUID(),data}};localStorage.setItem(pendingKey,JSON.stringify(pending));showPending('Sending…');try{const result=await api(`command/${action}`,pending.payload);finish(result);}catch(err){showPending('Response unavailable or operation refused. Recover its receipt before retrying.');throw err;}}
function showPending(text){$('receipt').hidden=false;$('receipt-state').textContent=`${text} ${pending?.payload?.request_id||''}`;}
function finish(result){localStorage.removeItem(pendingKey);pending=null;$('receipt').hidden=true;$('retry').hidden=true;$('notice').textContent=`${pretty(result.operation)} completed. Receipt retained on host.`;}
async function recover(){if(!pending)return;const result=await api(`requests/${pending.payload.request_id}`);if(result.receipt==='completed'){finish(result.result);return;}showPending(result.receipt==='unconfirmed'?'Host recorded an attempt without a confirmed result. Inspect the world; do not repeat.':'Host has no receipt for this request. You may resend the same request safely.');$('retry').hidden=result.receipt!=='unknown';}
$('recover').onclick=()=>run(recover);$('retry').onclick=()=>run(async()=>finish(await api(`command/${pending.action}`,pending.payload)));
setInterval(()=>{document.querySelectorAll('[data-expires]').forEach(n=>{if(Number(n.dataset.expires)*1000<Date.now())n.textContent='Stale health sample · refresh';});if(lastFetch&&Date.now()-lastFetch>15000)$('connection').textContent='Health sample stale · refresh to reconnect';},2000);
// Refresh health without remounting navigation, open records, editors or scroll positions.
let polling=false;
setInterval(()=>{
  if(!session?.paired||polling)return;
  polling=true;
  run(async()=>{
    const latest=await api('session');
    if(!latest.paired){session=null;$('workspace').hidden=true;$('pairing').hidden=false;return;}
    session=latest;
    const next=await api('overview');
    overview=next;
    for(const world of next.worlds) {
      document.querySelectorAll('[data-runtime-world]').forEach(node=>{
        if(node.dataset.runtimeWorld===world.world){node.textContent=pretty(world.runtime.state);node.dataset.expires=world.runtime.expires_at;}
      });
      document.querySelectorAll('[data-location-world]').forEach(node=>{if(node.dataset.locationWorld===world.world)node.textContent=`Resident location: ${world.runtime.location||world.location||'Unavailable'}`;});
      document.querySelectorAll('[data-activity-world]').forEach(node=>{
        if(node.dataset.activityWorld===world.world){
          const runtime=world.runtime;
          node.textContent=runtime.activity?`${runtime.status?.paused?'Activity suspended (autonomy paused)':runtime.state==='failure'?'Last recorded activity':'Current activity'}: ${runtime.activity.label}`:
            'Runtime '+pretty(runtime.state)+' · historical activity remains in the recorded snapshot.';
        }
      });
      document.querySelectorAll('[data-decision-world]').forEach(node=>{if(node.dataset.decisionWorld===world.world)node.textContent=`Latest successful decision: ${world.last_successful_decision?.display||'None recorded'}`;});
      const option=Array.from($('world-select').options).find(option=>option.value===world.world);
      if(option)option.textContent=`${world.name} · ${world.resident?.name||'Unawakened'} · ${pretty(world.runtime.state)}`;
      document.querySelectorAll('[data-world-card]').forEach(card=>{
        if(card.dataset.worldCard!==world.world)return;
        const paragraphs=card.querySelectorAll('p');
        if(paragraphs.length>=4){paragraphs[0].textContent=world.resident?.name||'No awakened resident';
          paragraphs[1].textContent=`Resident location: ${world.location||'Unavailable'}`;
          paragraphs[2].textContent=world.last_successful_decision?.display||'No accepted decision recorded.';
          paragraphs[3].textContent=time(world.last_successful_decision?.utc);}
      });
    }
    document.querySelectorAll('[data-lifecycle-action]').forEach(node=>{const action=node.dataset.lifecycleAction,health=next.worlds.find(world=>world.world===selected)?.runtime||next.health;node.disabled=!lifecycleEnabled(action,health);});
    if(record&&next.worlds.some(world=>world.world===selected&&world.latest_event!==record.latest_event))
      $('notice').textContent='New activity available. Refresh when ready; your open records and drafts are preserved.';
  }).finally(()=>{polling=false;});
},5000);
run(init);
