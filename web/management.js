const $=id=>document.getElementById(id);
const base=new URL('./',location.href.endsWith('/watchtower')?location.href+'/':location.href);
const pendingKey=`watchtower-management-operation:${base.origin}${base.pathname}`;
let session=null,view='overview',selected='',overview=null,record=null,period='since_visit',digest=null,digestScope='world',customFrom='',customTo='';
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
  for(const item of document.querySelectorAll('[data-view]')){
    item.hidden=(item.dataset.view==='testlab'&&!permitted('lab'))||(item.dataset.view==='resources'&&!permitted('control'));
  }
  if(view==='testlab'&&!permitted('lab'))view='overview';
  if(view==='resources'&&!permitted('control'))view='overview';
  document.querySelectorAll('[data-view]').forEach(n=>n.setAttribute('aria-current',n.dataset.view===view?'page':'false'));
  if(view==='overview'){heading('While you were away','Select a world for source-linked activity, resident records and controls.');const grid=el('div',undefined,'grid');for(const w of overview?.worlds||[]){const card=el('article',undefined,'card');card.dataset.worldCard=w.world;const queue=w.runtime.inference_queue;const resources=w.runtime.resources;card.append(el('h2',w.name),stateLabel(w.runtime,w.world),el('p',w.resident?.name||'No awakened resident'),el('p',`Resident location: ${w.location||'Unavailable'}`),el('p',w.last_successful_decision?.display||'No accepted decision recorded.'),el('p',time(w.last_successful_decision?.utc),'meta'),el('p',queue?`Shared inference queue: ${queue.queued} queued · ${queue.in_flight?'in flight':'idle'} · oldest wait ${Number(queue.oldest_wait_seconds||0).toFixed(1)} s`:'Shared inference queue unavailable','meta'),...(resources?[el('p',`Worker ${w.runtime.pid||'PID unavailable'} · ${(resources.rss_bytes/1048576).toFixed(0)} MiB · ${Number(resources.cpu_percent||0).toFixed(1)}% CPU`,'meta')]:[]),button('Observe world',()=>openWorld(w.world)),el('p',w.world,'meta'));grid.append(card);}$('content').append(grid);if(!overview?.worlds.length)$('content').append(el('p',permitted('observe')?'No worlds registered. Create one explicitly in World Manager.':'Observation permission is required.'));}
  else if(view==='inbox'){await renderInbox(mine);}
  else if(view==='resources'){await renderResources();}
  else if(view==='testlab'){await renderRemoteLab();}
  else if(view==='notifications'){await renderNotifications();}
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
async function renderActivity(mine){
  const all=digestScope==='all';heading('Activity review',`${all?'All authorized worlds':`${record.name} · ${record.world}`} · recorded event timestamps are separate from simulated world time.`);
  const controls=el('section',undefined,'activity-filters');
  const scopeLabel=el('label','World scope'),scope=el('select');for(const [value,label] of [['world','Selected world'],['all','All authorized worlds']]){const option=el('option',label);option.value=value;scope.append(option);}scope.value=digestScope;scope.onchange=()=>run(async()=>{digestScope=scope.value;await refresh();});scopeLabel.append(scope);
  const filter=el('label','Review period'),select=el('select');for(const [key,label] of Object.entries({since_visit:'Since last reviewed visit',hour:'Last hour',four_hours:'Last four hours',overnight:'Overnight · last 12 hours',day:'Last 24 hours',custom:'Custom time range'})){const o=el('option',label);o.value=key;select.append(o);}select.value=period;select.onchange=()=>run(async()=>{period=select.value;await refresh();});filter.append(select);controls.append(scopeLabel,filter);
  if(period==='custom'){const fromLabel=el('label',`From · ${Intl.DateTimeFormat().resolvedOptions().timeZone}`),from=el('input'),toLabel=el('label',`To · ${Intl.DateTimeFormat().resolvedOptions().timeZone}`),to=el('input');from.type=to.type='datetime-local';from.value=customFrom;to.value=customTo;from.onchange=()=>customFrom=from.value;to.onchange=()=>customTo=to.value;fromLabel.append(from);toLabel.append(to);controls.append(fromLabel,toLabel,button('Apply range',()=>refresh()));}
  $('content').append(controls);
  const query=new URLSearchParams({world:all?'all':selected,period});if(period==='custom'){if(!customFrom||!customTo)throw Error('Choose both ends of the custom range; local timezone is included explicitly.');query.set('from',new Date(customFrom).toISOString());query.set('to',new Date(customTo).toISOString());}
  digest=await api(`digest?${query}`);if(mine!==generation)return;const grid=el('div',undefined,'grid');for(const [key,value] of Object.entries(digest.groups)){const card=el('details',undefined,'card');card.append(el('summary',`${pretty(key)}: ${value.count} recorded events`));for(const source of value.event_ids){if(all){card.append(button(`View source · ${source.world} · event ${source.id}`,async()=>{await openWorld(source.world,'activity');await showEvent(source.id);}));}else card.append(button(`View source event ${source}`,()=>showEvent(source)));}if(value.more)card.append(el('p','Additional source events are available in each world’s paginated history.'));grid.append(card);}
  $('content').append(grid,el('p',all?'Waiting streaks remain per world; combined event counts do not imply one continuous sequence.':`Longest consecutive resident waiting sequence: ${digest.longest_consecutive_waiting_actions} recorded actions.`,'meta'),el('p',digest.note,'meta'));
  if(all){$('content').append(button('Mark these world positions reviewed',async()=>{await api('review',{worlds:digest.through_events});$('notice').textContent='Review positions saved for Matthew.';}),el('h2','Source records'),el('p','Choose a source link above to open that world’s original event history.','meta'));return;}
  $('content').append(button('Mark through this event as reviewed',async()=>{await api('review',{world:selected,through_event:digest.through_event});$('notice').textContent='Review position saved for Matthew.';}),el('h2','Source event history'));const list=el('div');list.id='events';for(const e of record.events)list.append(eventRow(e));$('content').append(list);if(record.before){const more=button('Older events',async()=>{const r=await api(`world?world=${selected}&before=${record.before}`);for(const e of r.events)list.append(eventRow(e));record.events.push(...r.events);record.before=r.before;more.hidden=!r.before;});$('content').append(more);}
}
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
async function renderResources(){
  heading('Host resource governance','Admission caps are enforced at world start. RSS and CPU are measured, not OS-hard-limited.');
  const info=await api('resources');$('content').append(el('p',info.world_workers.running_or_reserved+' of '+info.world_workers.limit+' worlds · '+info.pressure+' resource pressure'),details('Host measurements and effective policy',info));
  if(!permitted('control'))return;const p=info.requested_policy,form=el('form',undefined,'card');form.append(el('h2','Admission limits'));const fields={};
  for(const [key,label,factor,min,max,step] of [['max_running_worlds','Maximum running worlds',1,1,32,1],['world_memory_budget_bytes','World-worker budget (GiB)',1/1073741824,.5,256,.5],['reservation_per_world_bytes','Reservation per world (GiB)',1/1073741824,.125,32,.125],['minimum_available_bytes','Free RAM floor (GiB)',1/1073741824,1,96,.5],['inference_queue_limit','Inference queue limit',1,1,256,1],['aging_seconds','Priority aging (seconds)',1,1,3600,1]]){const w=el('label',label),i=el('input');i.type='number';i.min=min;i.max=max;i.step=step;i.value=p[key]*factor;w.append(i);form.append(w);fields[key]=[i,factor];}
  const cls={};for(const name of ['permanent','test','test_lab']){const w=el('label','Default priority · '+name),i=el('input');i.type='number';i.min=-1000;i.max=1000;i.value=p.class_priorities[name];w.append(i);form.append(w);cls[name]=i;}
  form.append(el('p','Inference concurrency is fixed at one active Ollama request. Scheduler priority is bounded by an oldest-request turn after three admissions.','meta'),button('Save policy',async()=>{const next={...p,class_priorities:{}};for(const [key,[i,factor]] of Object.entries(fields))next[key]=Math.round(Number(i.value)/factor);for(const name of Object.keys(cls))next.class_priorities[name]=Number(cls[name].value);await api('resources/policy',{request_id:crypto.randomUUID(),policy:next});$('notice').textContent='Resource policy saved.';await renderResources();}));$('content').append(form);
  const w=selectedWorld();if(w){const panel=el('section',undefined,'card'),i=el('input');i.type='number';i.min=-1000;i.max=1000;panel.append(el('h2','Priority override · '+w.name),i,button('Apply priority',async()=>{await api('resources/priority',{request_id:crypto.randomUUID(),world:w.world,priority:i.value===''?null:Number(i.value)});await renderResources();}));$('content').append(panel);}
}
function mockConfig(caps){return{name:'Remote mock experiment',device:'mock',model:'mock:fixture',cpu_threads:4,context:4096,tokens:640,temperature:.65,thinking:false,decisions:20,fixture:caps.fixtures[0]||'fresh',speed:'fast',arms:[{name:'Arm 1',opportunities:true,cognitive:{memory:false,working:false,procedural:false,curiosity:false,interests:false,intentions:false,learning:false},habituation:false,journal_limit:null,correspondence:'home_terminal'},{name:'Arm 2',opportunities:true,cognitive:{memory:true,working:true,procedural:true,curiosity:true,interests:true,intentions:true,learning:true},habituation:false,journal_limit:10,correspondence:'home_terminal'}]};}
async function renderRemoteLab(){
  heading('WATCHTOWER Test Lab','Run isolated disposable experiments with mock inference or an installed local CPU model. GPU experiments remain local-only.');
  const caps=await api('test-lab/capabilities'),saved=(await api('test-lab/configs')).configs,runs=(await api('test-lab/runs')).runs,box=el('section',undefined,'card');
  box.append(el('h2','Saved configurations'));const pick=el('select');pick.append(new Option('New configuration',''));for(const c of saved)pick.append(new Option(c.name+' · '+c.device+' · '+c.id.slice(0,8),c.id));box.append(pick);
  let cfg=mockConfig(caps),id=null;const editor=el('section',undefined,'card');box.append(editor);
  function field(label,value,type){const w=el('label',label),i=el('input');i.value=value;i.type=type||'text';w.append(i);editor.append(w);return i;}
  const name=field('Experiment name',cfg.name),dec=field('Accepted decisions per arm (1–1,000)',cfg.decisions,'number');
  const device=el('select');device.append(new Option('Synthetic mock','mock'));const cpuOption=new Option('Installed local model · CPU','cpu');cpuOption.disabled=!(caps.models||[]).length;device.append(cpuOption);device.value=cfg.device;const deviceLabel=el('label','Execution mode');deviceLabel.append(device);editor.append(deviceLabel);
  const model=el('select');if(!(caps.models||[]).length)model.append(new Option('No installed permitted model',''));for(const item of caps.models||[])model.append(new Option(item,item));model.value=cfg.device==='cpu'?cfg.model:(caps.models||[])[0]||'';const modelLabel=el('label','Installed model');modelLabel.append(model);editor.append(modelLabel);
  const fixture=el('select');for(const item of caps.fixtures)fixture.append(new Option(item,item));fixture.value=cfg.fixture;const fixtureLabel=el('label','Fixture');fixtureLabel.append(fixture);editor.append(fixtureLabel);
  const pace=el('select');pace.append(new Option('Fastest valid','fast'),new Option('Normal activity pace','normal'));pace.value=cfg.speed;const paceLabel=el('label','Execution pace');paceLabel.append(pace);editor.append(paceLabel);
  const count=el('select');for(let i=1;i<=4;i++)count.append(new Option(String(i),String(i)));count.value=String(cfg.arms.length);const countLabel=el('label','Arm count');countLabel.append(count);editor.append(countLabel);
  const area=el('div');area.className='grid';editor.append(area);
  function draw(){while(cfg.arms.length<Number(count.value)){const a=cfg.arms.at(-1);cfg.arms.push({...a,name:'Arm '+(cfg.arms.length+1),cognitive:{...a.cognitive}});}cfg.arms=cfg.arms.slice(0,Number(count.value));area.replaceChildren();cfg.arms.forEach((arm,n)=>{const card=el('section',undefined,'card');card.append(el('h3','Arm '+(n+1)));const title=el('input');title.value=arm.name;title.oninput=()=>arm.name=title.value;const tw=el('label','Arm name');tw.append(title);card.append(tw);for(const key of ['opportunities','memory','working','procedural','curiosity','interests','intentions','learning']){const w=el('label',key),c=el('input');c.type='checkbox';c.checked=key==='opportunities'?arm.opportunities:arm.cognitive[key];c.onchange=()=>key==='opportunities'?arm.opportunities=c.checked:arm.cognitive[key]=c.checked;w.prepend(c);card.append(w);}const q=el('select');q.append(new Option('Unlimited','unlimited'));for(const x of [0,1,5,10,20,50,100,1000])q.append(new Option(String(x),String(x)));q.value=arm.journal_limit===null?'unlimited':String(arm.journal_limit);q.onchange=()=>arm.journal_limit=q.value==='unlimited'?null:Number(q.value);const qw=el('label','Journal allowance per rolling 60 world minutes');qw.append(q);card.append(qw);const m=el('select');for(const x of ['disabled','home_terminal','portable'])m.append(new Option(x.replace('_',' '),x));m.value=arm.correspondence||'home_terminal';m.onchange=()=>arm.correspondence=m.value;const mw=el('label','Correspondence');mw.append(m);card.append(mw,el('p','Habituation unavailable.','meta'));area.append(card);});}
  count.onchange=draw;draw();const advanced=el('details');advanced.append(el('summary','Advanced settings'));const advancedFields={};for(const [label,key] of [['CPU threads','cpu_threads'],['Context','context'],['Output tokens','tokens'],['Temperature','temperature']]){const w=el('label',label),i=el('input');i.type='number';i.value=cfg[key];w.append(i);advanced.append(w);advancedFields[key]=i;}advanced.append(el('p','CPU execution uses the host Ollama service and shared resource admission. GPU execution is unavailable through paired mobile grants.','meta'));editor.append(advanced);
  const readConfig=()=>({...cfg,name:name.value,decisions:Number(dec.value),fixture:fixture.value,speed:pace.value,device:device.value,model:device.value==='mock'?'mock:fixture':model.value,arms:cfg.arms,cpu_threads:Number(advancedFields.cpu_threads.value),context:Number(advancedFields.context.value),tokens:Number(advancedFields.tokens.value),temperature:Number(advancedFields.temperature.value)});
  const modelVisibility=()=>{modelLabel.hidden=device.value!=='cpu';};device.onchange=modelVisibility;modelVisibility();
  editor.append(button('Save configuration',async()=>{const r=await api('test-lab/config/save',{id:id,config:readConfig()});id=r.id;cfg=r.config;$('notice').textContent='Configuration saved.';await renderRemoteLab();}),button('Check readiness',async()=>{const r=await api('test-lab/readiness',{config:readConfig()});$('notice').textContent='Readiness '+r.state+': '+r.summary;await renderRemoteLab();}),button('Start experiment',async()=>{const savedResult=await api('test-lab/config/save',{id:id,config:readConfig()});id=savedResult.id;cfg=savedResult.config;const r=await api('test-lab/readiness',{config:cfg});if(r.state!=='READY')throw Error(r.summary);await api('test-lab/run/start',{config_id:id,request_id:crypto.randomUUID().replaceAll('-','')});await renderRemoteLab();}));
  pick.onchange=()=>run(async()=>{id=pick.value||null;cfg=id?Object.fromEntries(Object.entries(saved.find(x=>x.id===id)).filter(([k])=>k!=='id')):mockConfig(caps);await renderRemoteLab();});editor.append(button('Duplicate selected',async()=>{if(!id)throw Error('Select a saved configuration.');await api('test-lab/config/duplicate',{id});await renderRemoteLab();}),button('Delete selected configuration',async()=>{if(!id||!await confirmOperation('Delete this saved configuration? Run snapshots remain.'))return;await api('test-lab/config/delete',{id});await renderRemoteLab();}));$('content').append(box);
  const history=el('section',undefined,'card');history.append(el('h2','Recorded runs'));for(const run of runs){const s=run.status||{},row=el('article',undefined,'record');row.append(el('strong',run.id+' · '+pretty(s.state||run.state)),el('p',(s.completed??'Unavailable')+' / '+(s.requested??'Unavailable')+' accepted decisions','meta'));if(['starting','running','paused'].includes(s.state)){for(const action of s.state==='paused'?['resume','cancel']:['pause','cancel'])row.append(button(action,async()=>{await api('test-lab/run/'+run.id+'/control',{command:action});await renderRemoteLab();}));}else row.append(button('Delete run',async()=>{if(await confirmOperation('Permanently delete this eligible disposable run and exports?')){await api('test-lab/run/delete',{id:run.id});await renderRemoteLab();}}));for(const artifact of s.exports_available||[])row.append(button('Download '+artifact,()=>{const a=el('a');a.href=new URL('api/test-lab/export?run='+run.id+'&artifact='+encodeURIComponent(artifact),base);a.download='';a.click();}));history.append(row);}if(!runs.length)history.append(el('p','No runs recorded.'));$('content').append(history);
}
async function renderNotifications(){
  heading('Notifications','Persistent internal notifications are available while the app is connected. No Android background push transport is configured.');const data=await api('notifications'),box=el('section',undefined,'card');box.append(el('h2','Recent'));
  const worldLabel=id=>overview?.worlds.find(world=>world.world===id)?.name||id;
  const renderItem=n=>{const row=el('article',undefined,'record');row.append(el('strong',n.title+' · '+(n.unread?'Unread':'Read')),el('p',n.summary),el('p',`${n.category} · ${worldLabel(n.world)} · ${time(n.created_utc)} · delivery: ${n.delivery}`,'meta'));if(n.unread)row.append(button('Mark read',async()=>{await api('notifications/read',{ids:[n.id]});await renderNotifications();}));return row;};
  const groups=[];for(const n of data.items){const stamp=Date.parse(n.created_utc),key=`${n.world}\u0000${n.category}`;let group=groups.at(-1);if(!group||group.key!==key||!Number.isFinite(stamp)||!Number.isFinite(group.latest)||Math.abs(group.latest-stamp)>10*60*1000){group={key,world:n.world,category:n.category,latest:stamp,items:[]};groups.push(group);}group.latest=stamp;group.items.push(n);}
  for(const group of groups){if(group.items.length<2){box.append(renderItem(group.items[0]));continue;}const cluster=el('details',undefined,'notification-group');cluster.append(el('summary',`${pretty(group.category)} · ${group.items.length} recorded notifications · ${worldLabel(group.world)}`));for(const item of group.items)cluster.append(renderItem(item));box.append(cluster);}if(!data.items.length)box.append(el('p','No notifications.'));$('content').append(box);
  if(permitted('control')){const prefs=el('section',undefined,'card');prefs.append(el('h2','Selected-world notification preferences'));
    for(const p of data.preferences.filter(x=>x.world===selected)){const row=el('fieldset',undefined,'notification-preference');row.append(el('legend',`${p.resident?`Resident ${p.resident}`:'World default'} · ${pretty(p.category)}`));const enabled=el('input'),privateContent=el('input'),priority=el('select'),quietStart=el('input'),quietEnd=el('input');
      enabled.type=privateContent.type='checkbox';enabled.checked=p.enabled;privateContent.checked=!!p.private_content;for(const value of ['low','normal','high']){const option=el('option',pretty(value));option.value=value;priority.append(option);}priority.value=p.priority||'normal';quietStart.type=quietEnd.type='time';quietStart.value=p.quiet_start||'';quietEnd.value=p.quiet_end||'';
      const pair=(text,input)=>{const label=el('label',text);label.append(input);row.append(label);};pair('Enabled',enabled);pair('Include private event text',privateContent);pair('Priority',priority);pair('Quiet hours begin · Windows host local time',quietStart);pair('Quiet hours end · Windows host local time',quietEnd);
      row.append(button('Save preference',async()=>{await api('notifications/preferences',{...p,resident:p.resident||null,enabled:enabled.checked,private_content:privateContent.checked,priority:priority.value,quiet_start:quietStart.value||null,quiet_end:quietEnd.value||null});$('notice').textContent='Notification preference saved.';}));prefs.append(row);
    }
    prefs.append(el('p','Quiet hours and priority are stored with the subscription. The internal center remains available at all times; external delivery is not enabled. Generic content is used unless private event text is explicitly enabled.','meta'));$('content').append(prefs);
  }
}
run(init);
