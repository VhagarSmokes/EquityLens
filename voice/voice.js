/* Project voice console. Constructing the SDK is deferred until an explicit call. */
const {profile,execute,parse}=require('./project.js')
const topicKeys=Object.keys(profile.topics)
const config={
  name:profile.name+' voice',
  firstMessage:'Hi, this is '+profile.name+'. '+profile.intro,
  maxDurationSeconds:300,
  voice:{provider:'vapi',voiceId:'Clara'},
  transcriber:{provider:'deepgram',model:'nova-2',language:'en'},
  clientMessages:['tool-calls','transcript','speech-update','status-update','user-interrupted'],
  artifactPlan:{recordingEnabled:false,loggingEnabled:false,transcriptPlan:{enabled:false}},
  model:{provider:'openai',model:'gpt-4o-mini',temperature:0,
    messages:[{role:'system',content:'You are a concise voice interface for '+profile.name+'. Speak in English. '+profile.intro+' Use inspectDashboard for every data question. The client speaks its own verified result. Do not invent figures, imply success, speak over the client or assume a result. After calling the tool, wait. Explain concepts briefly if requested. If unsupported, say it is unavailable. No external actions, account access, safety recommendations, trading or investment advice. Do not request credentials or sensitive personal data. Topic mapping '+JSON.stringify(profile.topics)}],
    tools:[{type:'function',async:true,function:{name:'inspectDashboard',
       description:'Read one supported view. Never write or edit data. '+profile.usage,
       parameters:{type:'object',properties:{topic:{type:'string',enum:topicKeys},...profile.fields},required:['topic'],additionalProperties:false}}}]}
}
function validate(a){
 if(!a||typeof a!=='object'||Array.isArray(a)||!topicKeys.includes(a.topic))throw Error('Choose one of the supported questions below.')
 for(const k of Object.keys(a)){
  if(k==='topic')continue
  const rule=Object.hasOwn(profile.fields,k)?profile.fields[k]:null
  if(!rule||rule.type==='integer'&&(!Number.isInteger(a[k])||a[k]<rule.minimum||a[k]>rule.maximum)||rule.type==='boolean'&&typeof a[k]!=='boolean')throw Error('Check the question and input ranges.')
 }
 return a
}
function mount(factory){
 const launch=document.createElement('button')
 launch.id='voiceLaunch'
 launch.type='button'
 launch.setAttribute('aria-label','Open Vapi voice assistant')
 launch.title='Voice assistant · Alt + V'
 launch.innerHTML='<svg width="18" height="18" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-width="2"><path d="M2 10v4m5-9v14m5-17v20m5-16v12m5-8v4"/></svg> Voice'
 const css=document.createElement('style')
 css.textContent='#voiceLaunch{position:fixed;z-index:49;right:20px;bottom:20px;display:flex;align-items:center;gap:8px;background:#111a27;color:'+profile.accent+';border:1px solid '+profile.accent+'88;border-radius:28px;font:600 14px/1.3 Inter,system-ui,sans-serif;box-shadow:0 6px 30px #050a1666;padding:12px 17px;cursor:pointer}#voiceLaunch:focus-visible{outline:3px solid '+profile.accent+'}#voiceLaunch:hover{filter:brightness(1.2)}@media(max-width:900px){#voiceLaunch{right:12px;bottom:calc('+profile.bottom+'px + env(safe-area-inset-bottom));padding:10px 13px}}@media print{#voiceLaunch,#voiceHost{display:none}}'
 document.head.append(css)
 const host=document.createElement('div');host.id='voiceHost'
 document.body.append(launch,host)
 const root=host.attachShadow({mode:'open'})
 root.innerHTML='<style>'+require('./voice.css')+'</style>'+require('./voice.html')
 host.style.setProperty('--voice-accent',profile.accent)
 const el=id=>root.getElementById('vv-'+id)
 const modal=el('panel'), status=el('status'), answer=el('answer'), key=el('key'), id=el('assistant'), view=el('view')
 root.addEventListener('keydown',e=>e.stopPropagation());root.addEventListener('click',e=>e.stopPropagation())
 el('heading').textContent=profile.name+' voice'
 el('intro').textContent=profile.intro
 el('scope').textContent=profile.scope
 let call=null,active=false,muted=false,sequence=0,queryId=0,begin=0,tick=0,timeout=0,last='',log=[],seen=new Set()
 const synth=window.speechSynthesis
 let reading=false
 function silence(){if(reading&&synth)synth.cancel();reading=false}
 function sync(){
  el('start').hidden=!!call
  el('controls').hidden=!call
  el('mute').disabled=!active
  el('mute').textContent=muted?'Unmute':'Mute'
  for(const item of [id,key,el('consent')])item.disabled=!!call
  el('orb').classList.toggle('live',active&&!muted)
  el('read').disabled=!last||!!call||!synth
  el('read').textContent=reading?'Stop reading':'Read aloud'
  el('details').hidden=!!call
  el('state').textContent=active?(muted?'Muted':'In call'):call?'Connecting':'Ready'
 }
 function stamp(){const t=Math.floor((Date.now()-begin)/1000);el('clock').textContent=Math.floor(t/60)+':'+String(t%60).padStart(2,'0')}
 function history(who,txt){
  const clean=String(txt||'').trim().slice(0,900)
  if(!clean)return
  log.push([who,clean]);log=log.slice(-12)
  const p=document.createElement('p'),b=document.createElement('b')
  b.textContent=who+'  ';p.append(b,document.createTextNode(clean));el('log').append(p)
  while(el('log').childElementCount>12)el('log').firstChild.remove()
  el('log').scrollTop=el('log').scrollHeight
 }
 function end(note='Call ended.',remote=false){
  const old=call
  call=null;active=false;muted=false;sequence++;queryId++
  clearInterval(tick);clearTimeout(timeout);silence()
  el('partial').textContent='';el('clock').textContent='';el('consent').checked=false
  if(old&&!remote){try{if(typeof old.end==='function')old.end();else Promise.resolve(old.stop()).catch(()=>{})}catch{try{Promise.resolve(old.stop()).catch(()=>{})}catch{}}}
  status.textContent=note;sync()
 }
 function clear(){
  queryId++;log=[];last='';el('origin').textContent='';view.onclick=null;el('log').replaceChildren();el('partial').textContent='';answer.textContent='';el('text').value='';view.hidden=true;silence();sync()
 }
 function close(){
  end('Call stopped.');key.value='';id.value='';clear()
  if(modal.open)modal.close()
 }
 function open(){
  if(modal.open)return
  modal.showModal();sync();status.textContent='Try a local question or connect Vapi.'
  el('text').focus({preventScroll:true})
 }
 launch.addEventListener('click',open)
 window.addEventListener('keydown',ev=>{if(ev.altKey&&ev.key.toLowerCase()==='v'&&!ev.repeat){ev.preventDefault();open()}})
 window.addEventListener('pagehide',close)
 el('close').onclick=close
 modal.oncancel=e=>{e.preventDefault();close()}
 el('clear').onclick=clear
 el('stop').onclick=()=>end()
 el('mute').onclick=()=>{if(active){try{call.setMuted(!muted);muted=!muted;sync();status.textContent=muted?'Microphone muted.':'Microphone on.'}catch{end('Unable to change microphone state. Call stopped.')}}}
 el('read').onclick=()=>{
  if(reading){silence();sync();return}
  if(!last||!synth||call)return
  const u=new SpeechSynthesisUtterance(last);u.lang='en-IN';u.rate=1
  u.onend=u.onerror=()=>{reading=false;sync()};reading=true;sync();synth.speak(u)
 }
 el('save').onclick=()=>{
  const url=URL.createObjectURL(new Blob([JSON.stringify(config,null,2)],{type:'application/json'})),a=document.createElement('a')
  a.href=url;a.download=profile.name+'-vapi.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)
 }
 async function inspect(input,fromCall=false){
  const token=++queryId
  silence();last='';el('origin').textContent='';sync();view.hidden=true;answer.textContent='Checking the dashboard…'
  try{
   const result=await execute(validate(input))
   if(token!==queryId)return
   if(!result?.text)throw Error('No evidence found for this request.')
   last=result.text;answer.textContent=last;el('origin').textContent=result.source||'Local calculation'
   view.hidden=!result.open;view.onclick=()=>{close();result.open?.()}
   history('Dashboard',last);sync()
   if(fromCall&&active&&call){
    try{call.say(result.share===false?'The result is available privately on your screen.':last.slice(0,550),false,true)}catch{status.textContent='Result is available on screen.'}
   }
  }catch(err){
   if(token!==queryId)return
   answer.textContent=err?.message||'The request was unavailable.'
   el('origin').textContent='No result';sync()
   if(fromCall&&call&&active)try{call.say('I could not verify that. Try a sample question.')}catch{}
  }
 }
 el('form').onsubmit=e=>{
  e.preventDefault()
  const q=el('text').value.trim()
  if(!q)return
  history('You',q)
  inspect(parse(q.toLowerCase()))
 }
 for(const text of profile.examples){
  const b=document.createElement('button');b.type='button';b.textContent=text
  b.onclick=()=>{el('text').value=text;el('form').requestSubmit()}
  el('examples').append(b)
 }
 async function connect(){
  if(call)return
  if(!key.value.trim()||!el('consent').checked){el('details').open=true;status.textContent='Enter a Vapi public key and confirm audio processing first.';return}
  if(!window.isSecureContext||!navigator.mediaDevices?.getUserMedia||location.protocol==='file:'){status.textContent='Use the HTTPS demo or run the app on localhost for microphone access.';return}
  const serial=++sequence
  let client
  const current=()=>serial===sequence&&call===client
  const problem=()=>{if(current())end('Connection failed. Check microphone permission, key restrictions, assistant settings and credits.') }
  try{
   client=factory(key.value.trim());call=client;seen=new Set();silence();sync()
   status.textContent='Connecting to Vapi. Allow your microphone if prompted.'
   client.on('call-start',()=>{if(!current()){try{client.stop()}catch{};return}clearTimeout(timeout);active=true;begin=Date.now();stamp();tick=setInterval(stamp,1000);status.textContent='Connected. Speak now or mute your microphone.';sync()})
   client.on('call-end',()=>{if(current())end('Call ended.',true)})
   client.on('call-start-failed',problem);client.on('error',problem)
   client.on('message',m=>{
    if(!current()||!active||!m)return
    if(m.type==='transcript'&&typeof m.transcript==='string'){
     const t=m.transcript.slice(0,900)
     if(m.transcriptType==='final'){
      el('partial').textContent='';history(m.role==='user'?'You':'Vapi',t)
      if(m.role==='user')el('text').value=t.slice(0,300)
     }else el('partial').textContent=t
    }
    if(m.type==='tool-calls'&&Array.isArray(m.toolCallList)){
     for(const tool of m.toolCallList.slice(0,4)){
      if(tool?.function?.name!=='inspectDashboard'||typeof tool.id!=='string'||!tool.id||seen.has(tool.id))continue
      if(seen.size>=60){end('Call limit reached.');return}
      seen.add(tool.id)
      try{
       let args=tool.function.arguments
       if(typeof args==='string')args=JSON.parse(args)
       inspect(args,true)
      }catch{status.textContent='The assistant sent an invalid question.'}
     }
    }
   })
   timeout=setTimeout(problem,45000)
   const result=await client.start(id.value.trim()||JSON.parse(JSON.stringify(config)))
   if(!current()){try{await client.stop()}catch{};return}
   if(result===null)problem()
  }catch{if(serial===sequence)end('Voice unavailable. Verify the public key, call permissions and assistant configuration.')}
 }
 el('start').onclick=connect
 sync()
}
if(typeof window!=='undefined')mount(key=>new (require('@vapi-ai/web').default)(key))
if(typeof module!=='undefined')module.exports={config,validate,mount}

