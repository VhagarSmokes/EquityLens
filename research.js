/* Independent modules for point-in-time filings, verified model reports and position risk. */
(function(){
 const evidence=new Map()
 const scope=()=> (demo?'demo:':'provider:')+symbol
 const latest=()=>evidence.get(scope())||[]
 const dayOK=x=>/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x
 const today=()=>new Date().toISOString().slice(0,10)
 let searchSerial=0
 function fundamentals(){
  const f=fiscalNow()
  return {year:f.date||null,reconciled:f.reconciled,ratios:Object.fromEntries(f.ratios),fields:asset().book?.[f.date]||{}}
 }
 function assumptions(r){
  return driverState.get((demo?'demo':'feed')+symbol)||{...FinanceEngine.defaults,margin:r.rev>0&&finite(r.ebit)?clamp(round(100*r.ebit/r.rev),-30,80):15}
 }
 function valuationWorker(r,a){
  const reason=FinanceEngine.eligible(asset(),demo)
  if(reason)return {reason,valuation:null}
  const rows=FinanceEngine.scenarios(r,a).map(t=>({name:t.name,price:t.result?.price??null,inputs:t.inputs,bridge:t.result?{enterprise:t.result.enterprise,equity:t.result.equity}:null}))
  if(!finite(rows[1].price))return {reason:'Base case inputs are incomplete or invalid.',valuation:null}
  return {reason:'',valuation:rows}
 }
 function check(f,v){
  const issues=[]
  if(f.reconciled!==true)issues.push('Balance sheet check '+(f.reconciled===false?'failed':'incomplete')+'.')
  if(v.reason)issues.push(v.reason)
  const n=Object.values(f.ratios).filter(finite).length
  if(n<20)issues.push((20-n)+' annual measures lack sufficient data.')
  if(v.valuation){
   for(const t of v.valuation){
    if(!finite(t.price)){issues.push(t.name+' scenario is unavailable.');continue}
    const r=f.fields
    if(t.inputs.wacc<=t.inputs.terminal||Math.abs(t.bridge.enterprise+r.cash-r.debt-t.price*r.shares)>Math.max(1,Math.abs(t.bridge.equity)*1e-8))throw Error('Valuation bridge did not reconcile.')
   }
  }
  if(!last()?.d||!dayOK(last().d))issues.push('No dated close.')
  return issues
 }
 window.researchPack=function(){
  const overview=snapshot(),f=fundamentals(),inputs=assumptions(f.fields),v=valuationWorker(f.fields,inputs),warnings=check(f,v)
  if(demo)warnings.unshift('Synthetic prices and statements. Educational estimates only.')
  const filings=latest().filter(r=>r.date<=today()).map(({name,date,version,period,pages})=>({name,date,version,period,pages:pages.length}))
  return {generatedAt:new Date().toISOString(),source:overview.source,overview,period:f.year,currency:demo?'INR':asset().financialCurrency||null,ratios:f.ratios,inputs,valuation:v.valuation,priceObservations:asset().bars.length,warnings,filings,
   limitations:['Annual accounting data and latest market prices have separate dates.','FCFF excludes other capital claims. Price returns exclude dividends.','Filing text is separate from the valuation and has not been audited.']}
 }
 window.filingPanel=function(){
  const p=window.researchPack()
  const tile=(k,t)=>stat(k,t)
  return '<article class="card stack" style="margin-top:16px" id="briefTools"><div class="between wrap"><h2>Research worksheet</h2>'+btn('packJSON','Export report','soft')+'</div><p class="small">Fundamentals, risk and cash-flow estimates for '+esc(code(symbol))+' · '+esc(p.source)+' · '+esc(p.period||'Fiscal period unavailable')+'</p><div class="three">'+tile('Revenue growth',percent(p.ratios['Revenue YoY']))+tile('Base FCFF per share',rs(p.valuation?.[1].price))+tile('Max drawdown',percent(p.overview.maxDrawdownPct))+'</div><p class="small">'+esc(p.warnings.join(' ')||'Balance and model checks passed.')+'</p><details><summary>Review calculations</summary><p class="small">The exported JSON includes 20 annual measures, price dates, scenario inputs and the equity bridge. An attached filing supplies searchable evidence and never overwrites a balance sheet.</p></details></article>'+
   '<article id="filings" class="card stack" style="margin-top:16px"><div class="between wrap"><h2>Search company filings</h2><span class="tag">Local · '+esc(code(symbol))+'</span></div><p class="small">Attach an authorized text PDF or TXT file. The document stays in this tab and is cleared on reload. Stocks and workspaces are isolated. Text search quotes the matched page verbatim.</p>'+
   '<div class="lens-grid"><label class="field">Fiscal year end<input type="date" id="fyEnd" value="'+esc(p.period||'')+'"></label><label class="field">Filed on<input type="date" id="filedOn" max="'+today()+'"></label><label class="field">As of<input type="date" id="asOf" max="'+today()+'" value="'+today()+'"></label></div><label class="field">Annual report · 12 MB maximum<input type="file" id="filingFile" accept=".txt,.pdf"></label>'+
   '<div class="flex wrap">'+btn('attachFiling','Index filing','soft')+btn('removeFiling','Clear files','link')+'</div><div id="fileList" class="small">'+esc(latest().map(x=>x.name+' · '+x.date).join(' / ')||'No documents indexed.')+'</div>'+
   '<label class="field">Question or phrase<input id="filingQuery" maxlength="300" placeholder="What changed in capital expenditure?"></label><div class="flex wrap">'+btn('findFiling','Find evidence','primary')+btn('saveCites','Export excerpts','soft')+'</div><div id="fileResults" role="status" class="stack"></div></article>'
 }
 async function readPages(file){
  if(!file||!file.size||file.size>12000000)throw Error('Choose a nonempty TXT or PDF file under 12 MB.')
  const raw=await file.arrayBuffer()
  const version=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',raw))).map(x=>x.toString(16).padStart(2,'0')).join('')
  const pages=[]
  if(/\.txt$/i.test(file.name))pages.push(...new TextDecoder('utf-8',{fatal:true}).decode(raw).split('\f'))
  else if(/\.pdf$/i.test(file.name)){
   if(location.protocol==='file:')throw Error('Use the HTTPS demo or python serve.py for PDF support. TXT also works offline.')
   const pdf=await import('./pdf.min.mjs')
   pdf.GlobalWorkerOptions.workerSrc=new URL('pdf.worker.min.mjs',location.href).href
   const task=pdf.getDocument({data:new Uint8Array(raw),isEvalSupported:false,disableFontFace:true,useSystemFonts:false})
   try{
    const doc=await task.promise
    if(doc.numPages>400)throw Error('Use up to 400 pages per file.')
    for(let n=1;n<=doc.numPages;n++){
     const page=await doc.getPage(n),text=await page.getTextContent()
     pages.push(text.items.map(t=>t.str||'').join(' '));page.cleanup()
    }
   }finally{await task.destroy()}
  }else throw Error('Use PDF or UTF-8 TXT.')
  if(pages.length>400||pages.join('').length>2000000)throw Error('Use a smaller filing or a selection of pages.')
  if(!pages.some(t=>t.trim()))throw Error('No readable text. Scans need OCR before import.')
  return {version,pages:pages.map(t=>t.replace(/\s+/g,' ').trim())}
 }
 const words=s=>(s.toLowerCase().match(/[a-z0-9]{2,}/g)||[]).filter(t=>!['what','which','changed','the','how','did','are','was','its','in','of','when','who','and','about','is','does','were','for','this','has','with'].includes(t))
 function findMatches(files,until,q){
  const target=[...new Set(words(q))]
  if(!target.length)return []
  const chunks=[]
  for(const doc of files.filter(f=>f.date<=until&&f.period<=until)){
   doc.pages.forEach((page,i)=>{
    const tokens=page.split(' ')
    for(let start=0;start<tokens.length;start+=92){
     const text=tokens.slice(start,start+112).join(' ')
     const terms=words(text),freq=new Map()
     for(const t of terms)freq.set(t,(freq.get(t)||0)+1)
     const hits=target.filter(t=>freq.has(t))
     if(hits.length>=Math.max(1,Math.ceil(.4*target.length)))chunks.push({name:doc.name,page:i+1,date:doc.date,period:doc.period,version:doc.version,text,score:hits.length*4+hits.reduce((s,t)=>s+Math.log1p(freq.get(t)),0)+(text.toLowerCase().includes(target.join(' '))?6:0)})
     if(start+112>=tokens.length)break
    }
   })
  }
  return chunks.sort((a,b)=>b.score-a.score||b.date.localeCompare(a.date)).slice(0,4)
 }
 window.citedPassages=(question,until)=>findMatches(latest(),until,question).map(x=>({source:x.name,page:x.page,version:x.version,filed:x.date,period:x.period,quote:x.text}))
 let citations=[],stamp=''
 const stampNow=()=>[scope(),$('#asOf')?.value,$('#filingQuery')?.value,latest().map(r=>r.version).join(',')].join('|')
 document.addEventListener('click',async e=>{
  const action=e.target.closest('[data-a]')?.dataset.a
  if(action==='packJSON'){save(code(symbol)+'-research.json',JSON.stringify(window.researchPack(),null,2),'application/json');return}
  if(action==='auditCSV'){csv('position_changelog',[['Saved at','Action','Symbol','Input quantity','Input price','Result quantity','Average cost'],...(session.positionEvents||[]).map(x=>[x.when,x.action,x.symbol,x.qty,x.price,x.after,x.cost])]);return}
  if(!['attachFiling','findFiling','removeFiling','saveCites'].includes(action))return
  const out=$('#fileResults')
  if(!out)return
  const seq=++searchSerial,key=scope(),els=latest()
  if(action!=='saveCites')out.textContent=''
  try{
   if(action==='saveCites'){
    if(!citations.length||stamp!==stampNow())throw Error('Run the current search first.')
    csv('filing-evidence',[['Issuer','Question','As of','Document','SHA-256','Filed','FY end','Page','Excerpt'],...citations.map(r=>[symbol,$('#filingQuery').value,$('#asOf').value,r.name,r.version,r.date,r.period,r.page,r.text])]);return
   }
   citations=[]
   if(action==='removeFiling'){evidence.delete(key);render();return}
   if(action==='attachFiling'){
    const file=$('#filingFile').files[0],date=$('#filedOn').value,period=$('#fyEnd').value
    if(!dayOK(date)||date>today()||!dayOK(period)||period>date)throw Error('Choose a fiscal end and a filing date between that date and today.')
    out.textContent='Reading pages in this browser…'
    const row=await readPages(file)
    if(key!==scope()||seq!==searchSerial||!out.isConnected)return
    if(els.some(x=>x.version===row.version))throw Error('This file is already indexed.')
    if(els.length>=6)throw Error('Limit of six filings for this issuer. Clear files before adding more.')
    evidence.set(key,[...els,{name:file.name,period,date,...row}])
    render();$('#fileResults').textContent='Indexed '+row.pages.length+' pages. Search by keyword or phrase.';return
   }
   const until=$('#asOf').value
   if(!dayOK(until)||until>today())throw Error('Choose a valid historical cutoff.')
   const q=$('#filingQuery').value.trim()
   if(q.length<2)throw Error('Enter a more specific search phrase.')
   citations=findMatches(els,until,q);stamp=stampNow()
   out.innerHTML=citations.map(r=>'<blockquote class="filingQuote"><b>'+esc(r.name)+' · page '+r.page+'</b><p>'+esc(r.text)+'</p><small>Filed '+esc(r.date)+' · FY '+esc(r.period)+' · '+r.version.slice(0,12)+'</small></blockquote>').join('')||'<p>Insufficient evidence in filings available by this date.</p>'
  }catch(err){out.textContent=err.message||'File could not be read.'}
 })
 document.addEventListener('input',e=>{if(['asOf','filingQuery'].includes(e.target.id)){citations=[];$('#fileResults').replaceChildren()}})
 window.recordPosition=(action,s,qty,price)=>{
  const r=session.holdings.find(h=>h.s===s)
  session.positionEvents=[{when:new Date().toISOString(),action,symbol:s,qty,price,after:r?.qty||0,cost:r?.cost||0},...(session.positionEvents||[])].slice(0,250)
 }
 window.positionJournal=()=>{
  const events=session.positionEvents||[]
  return !events.length?'':'<article class="card stack" style="margin-top:16px"><div class="between wrap"><h2>Position history</h2>'+btn('auditCSV','Export history','soft')+'</div><p class="small">Latest 250 local edits. Removes and corrections are bookkeeping events. No trade is sent.</p>'+table(['Date','Action','Stock','New quantity','Avg cost'],events.map(r=>[esc(new Date(r.when).toLocaleDateString('en-IN')),esc(r.action),esc(r.symbol),num(r.after,0),rs(r.cost)]))+'</article>'
 }
 window.riskDashboard=(rows,total)=>{
  if(!(total>0))return ''
  const segments=new Map()
  for(const r of rows){
   const sector=asset(r.s).sector||'Unknown'
   segments.set(sector,(segments.get(sector)||0)+r.value/total)
  }
  const hhi=rows.reduce((v,r)=>v+(r.value/total)**2,0)
  const data=rows.map(r=>new Map(asset(r.s).bars.filter(b=>finite(b.c)&&b.c>0).map(b=>[b.d,b.c])))
  const days=Array.from(data[0].keys()).filter(k=>data.every(t=>t.has(k))).sort().slice(-253)
  const bars=days.map(d=>({d,c:rows.reduce((acc,r,i)=>acc+r.qty*data[i].get(d),0)}))
  const result=stats(bars)
  const change=bars.length>=2?100*(bars.at(-1).c/bars[0].c-1):null
  return '<article class="card stack"><h2>Concentration and historical risk</h2><div class="three">'+stat('HHI · 0 to 1',num(hhi,3))+stat('Effective positions',num(1/hhi,2))+stat('Price return',percent(change))+'</div>'+
   '<div class="three">'+stat('Annualized volatility',percent(result.vol))+stat('Maximum drawdown',percent(result.maxdd))+stat('Sharpe ratio',num(result.sharpe,2))+'</div>'+
   '<p class="small">Hypothetical constant quantities on '+days.length+' common closes'+(days.length?' from '+days[0]+' to '+days.at(-1):'')+'. Uses priced holdings only. Annualization uses 252 observations and '+percent(rate)+' risk-free. Dividends, fees, cash flows and rebalancing are omitted. HHI sums squared current position weights.</p>'+
   window.marketComparison(bars)+table(['Sector','Exposure','Value after a 10% sector fall'],[...segments].sort((a,b)=>b[1]-a[1]).map(([sector,w])=>[esc(sector),percent(100*w),rs(total*(1-.1*w),0)]))+'</article>'
 }
})()
