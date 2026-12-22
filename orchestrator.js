/* Explicit research plan with bounded, independently verified evidence producers. */
(function(){
 const local=()=>window.selfHostedLens===true&&['localhost','127.0.0.1'].includes(location.hostname)
 const day=()=>new Date().toISOString().slice(0,10)
 const tasks={
  fundamentals:/dividend|stock split|corporate action|margin|growth|profit|return on|leverage|liquidity|debt|earnings|balance|fundamental|ratios/,
  valuation:/dcf|value|valuation|peer|multiple|discount|wacc|cash flow|fair price/,
  risk:/risk|volatil|drawdown|exposure|portfolio|loss|sharpe|concentration/,
  filings:/document|report|filing|passage|quote|cite|evidence|disclos|annual report/
 }
 const names={fundamentals:'Financial statements',valuation:'Valuation & peers',risk:'Market & portfolio risk',filings:'Filing evidence',verify:'Verification'}
 function plan(question){
  const q=question.toLowerCase()
  if(/\b(buy|sell|trade|guarantee|recommend|target price)\b/.test(q))throw Error('Only research questions are supported. No trade or recommendation is available.')
  return /full review|research brief|complete review/.test(q)?Object.keys(tasks):Object.keys(tasks).filter(k=>tasks[k].test(q))
 }
 function comparable(){
  const f=fiscalNow(),r=asset().book?.[f.date],seen=new Set(),rows=[]
  if(!f.date||!(r?.eps>0)||FinanceEngine.eligible(asset(),demo))return {peers:[],reason:'Positive annual EPS and an eligible company are required.'}
  for(const s of peerSet()){
   if(s===symbol||seen.has(s))continue
   seen.add(s)
   const a=asset(s),p=FinanceEngine.annual(a.book,a.info.marketCap),multiple=Object.fromEntries(p.ratios)['P/E · FY']
   if(p.date!==f.date||!finite(multiple)||multiple<=0||FinanceEngine.eligible(a,demo))continue
   rows.push({symbol:s,sector:a.sector,multiple,closeDate:a.bars.at(-1)?.d,period:p.date})
  }
  const list=rows.map(x=>x.multiple).sort((a,b)=>a-b)
  if(list.length<2)return {peers:rows,reason:'Select at least two peers with positive annual P/E in the same fiscal year.'}
  const mid=(list[Math.floor(list.length/2)]+list[Math.floor((list.length-1)/2)])/2
  return {peers:rows,medianPE:mid,annualEPS:r.eps,impliedINR:r.eps*mid,warning:'User-selected peers can span sectors. Differences in growth or leverage limit comparability.'}
 }
 function trailing(){
  const book=asset().q||{},dates=Object.keys(book).filter(d=>Number.isFinite(Date.parse(d))).sort().slice(-4)
  if(dates.length!==4||dates.some((d,i)=>i&&Math.abs((Date.parse(d)-Date.parse(dates[i-1]))/86400000-91)>15))return {reason:'Four consecutive quarters are required.'}
  const field=k=>dates.every(d=>finite(book[d][k]))?dates.reduce((v,d)=>v+book[d][k],0):null
  return {dates,revenue:field('rev'),netProfit:field('ni'),operatingProfit:field('ebit'),method:'Only four quarterly flows. Balance sheet stocks excluded.'}
 }
 function actions(){
  if(demo)return {reason:'Corporate actions are unavailable for synthetic quotes.'}
  const bars=asset().bars||[],available=bars.filter(x=>finite(x.dividend)&&finite(x.split))
  if(!available.length)return {reason:'The provider omitted corporate action fields.'}
  return {start:available[0].d,end:available.at(-1).d,reportedDays:available.length,quoteDays:bars.length,
    rows:available.filter(x=>x.dividend!==0||x.split>0).map(x=>({date:x.d,dividend:x.dividend,split:x.split,providerAdjustedClose:x.adjustedClose??null}))}
 }
 function portfolioRisk(){
  const h=portfolioTotals()
  if(!h.market)return {reason:'No priced portfolio positions.'}
  const weights=h.covered.map(r=>({symbol:r.s,weight:r.value/h.market,sector:asset(r.s).sector}))
  return {weights,pricedValueINR:h.market,largest:Math.max(...weights.map(r=>r.weight)),hhi:weights.reduce((s,r)=>s+r.weight*r.weight,0)}
 }
 function verification(report,pack){
  const warnings=[...pack.warnings]
  const f=fiscalNow(),r=asset().book?.[f.date]||{}
  if(!demo&&(asset().stale||asset().blocked||asset().foreignStatements))warnings.push('Provider snapshot cannot be relied upon.')
  if(report.fundamentals){
   const t=report.fundamentals.trailing
   if(t.dates?.at(-1)===f.date&&finite(t.revenue)&&finite(r.rev)&&Math.abs(r.rev-t.revenue)>Math.max(1,Math.abs(r.rev)*.01))warnings.push('Annual and four-quarter revenue differ by more than 1%. Check restatements.')
   if(finite(r.ni)&&finite(r.eps)&&r.shares>0&&Math.abs(r.eps*r.shares-r.ni)>Math.max(1,Math.abs(r.ni)*.05))warnings.push('EPS times shares differs from net income. Inspect weighted shares and dilution.')
  }
  if(report.valuation?.cases){
   const base=report.valuation.cases[1],calc=FinanceEngine.project(r,base.inputs)
   if(!calc||Math.abs(calc.price-base.price)>.0001||Math.abs(calc.equity-calc.price*r.shares)>Math.max(1,Math.abs(calc.equity)*1e-8))throw Error('Equity bridge check failed.')
   if(report.valuation.relative.warning)warnings.push(report.valuation.relative.warning)
  }
  if(report.filings){
   if(!report.filings.length)warnings.push('No cited passage was available before the filing cutoff.')
   if(report.filings.some(x=>!x.version||!x.quote||x.page<1||x.filed>report.cutoff||x.period>report.cutoff))throw Error('Invalid citation. Review the dates and rerun.')
  }
  return [...new Set(warnings)]
 }
 function api(op,params={}){
  const key=$('#archiveKey')?.value.trim()
  if(!local()||!key)throw Error('Enter an operator-issued access key in Research archive.')
  return fetch('/api/v1/research',{method:'POST',headers:{'Content-Type':'application/json','X-Research-Key':key},body:JSON.stringify({op,ticker:symbol,mode:demo?'demo':'provider',...params})}).then(async r=>{const j=await r.json();if(!r.ok)throw Error(j.error||'Service unavailable.');return j})
 }
 let active=null,serial=0
 async function research(question,cutoff,semantic=false){
  if(!question||question.length>400||!cutoff||cutoff>day())throw Error('Enter a research question and valid filing cutoff.')
  const company=symbol,mode=demo?'demo':'provider',trace=[],start=performance.now()
  let todo=plan(question)
  const current=()=>company===symbol&&mode===(demo?'demo':'provider')
  const report={symbol:company,mode,question,cutoff,trace,generatedAt:new Date().toISOString(),limitations:['The cutoff applies to filings only. Quotes and statements have their own dates.','Illustrative research only. No price targets or orders.']}
  if(semantic){
   try{
    const decision=await api('plan',{question})
    report.semantic=decision
    todo=[...new Set([...todo,...decision.tasks.filter(x=>Object.hasOwn(tasks,x))])]
    trace.push({step:'CPU routing',status:'complete',ms:decision.elapsed_ms})
   }catch(err){trace.push({step:'CPU routing',status:'fallback',reason:err.message})}
  }
  if(!todo.length)throw Error('Try a question about profitability, valuation, volatility or an attached filing.')
  if(!current())throw Error('The selected company changed. Run again.')
  const pack=researchPack()
  Object.assign(report,{overview:pack.overview,period:pack.period,source:pack.source,plan:todo})
  const workers={
   fundamentals:()=>({annual:pack.ratios,trailing:trailing(),actions:actions(),reconciled:fiscalNow().reconciled}),
   valuation:()=>({cases:pack.valuation,assumptions:pack.inputs,relative:comparable()}),
   risk:()=>({company:{annualVolatilityPct:pack.overview.annualVolatilityPct,maxDrawdownPct:pack.overview.maxDrawdownPct,observations:pack.priceObservations},portfolio:portfolioRisk()}),
   filings:async()=>{
    const passages=window.citedPassages(question,cutoff)
    if(semantic&&!demo){
     const selected=await api('search',{question,asof:cutoff})
     return [...(selected.citations||[]),...passages].slice(0,6)
    }
    return passages
   }
  }
  for(const key of todo){
   const t=performance.now()
   try{
    if(!current())throw Error('Workspace changed.')
    const out=await workers[key]()
    report[key]=out
    const incomplete=key==='filings'&&!out.length||key==='valuation'&&!out.cases||key==='risk'&&!finite(out.company.maxDrawdownPct)||key==='fundamentals'&&!pack.period
    trace.push({step:key,status:incomplete?'incomplete':'complete',ms:round(performance.now()-t,2)})
   }catch(err){
    if(key==='filings'&&current())report.filings=window.citedPassages(question,cutoff)
    trace.push({step:key,status:'partial',reason:err.message})
   }
  }
  if(!current())throw Error('Workspace changed. Run the question again.')
  report.warnings=verification(report,pack)
  trace.push({step:'verify',status:report.warnings.length?'review':'complete'})
  report.elapsedMs=round(performance.now()-start,2)
  const f=report.fundamentals,v=report.valuation,r=report.risk
  const findings=[]
  if(f) findings.push('FY '+(report.period||'unavailable')+' · operating margin '+percent(f.annual['Operating margin'])+' · current ratio '+num(f.annual['Current ratio'],2)+' · debt/equity '+num(f.annual['Debt / equity'],2)+'.')
  if(f?.trailing.dates)findings.push('Trailing four quarters through '+f.trailing.dates.at(-1)+' · revenue '+cr(f.trailing.revenue)+' · profit '+cr(f.trailing.netProfit)+'.')
  if(f?.actions){
   const a=f.actions
   findings.push(a.reason||('Provider reported '+a.rows.length+' dividend or split dates across '+a.reportedDays+' of '+a.quoteDays+' closes. Price returns exclude dividends.'))
  }
  if(v)findings.push('Base FCFF per share '+rs(v.cases?.[1]?.price)+'. '+(v.relative.reason||'Peer median P/E '+num(v.relative.medianPE,2)+'× implies '+rs(v.relative.impliedINR)+' per share.'))
  if(r)findings.push('Over '+r.company.observations+' closes · annualized volatility '+percent(r.company.annualVolatilityPct)+' · maximum drawdown '+percent(r.company.maxDrawdownPct)+'. '+(r.portfolio.reason||'Largest priced position '+percent(r.portfolio.largest*100)+'.'))
  if(report.filings) findings.push(report.filings.length+' matching passages through '+cutoff+'.')
  report.findings=findings
  return report
 }
 window.runResearchPlan=research
 window.researchConsole=()=>'<article class="card stack" id="researchConsole"><div class="between wrap"><h2>Research desk</h2><span class="tag">Verified calculations</span></div><p class="small">Choose the questions to investigate. The desk uses the current company, annual statements and attached filings. A full review includes priced portfolio exposure.</p><div class="flex wrap">'+['Full review','Profitability and debt','Valuation and peers','Portfolio risk'].map(x=>'<button type="button" data-topic="'+x+'">'+x+'</button>').join('')+'</div><label class="field">Research question<input id="researchQuestion" maxlength="400" value="Full review"></label><div class="flex wrap"><label class="field">Filing cutoff<input type="date" id="researchCutoff" max="'+day()+'" value="'+day()+'"></label><button id="runDesk" class="primary">Run research</button><button id="exportDesk" disabled>Export brief</button></div><div class="stack" id="deskAnswer" role="status"></div>'+
 (local()?'<details><summary>Research archive</summary><p class="small">Your local account limits saved reports to this user, company and data mode. Reports may include portfolio weights. Signing out clears the key.</p><label class="field">Access key<input id="archiveKey" type="password" autocomplete="off"></label><label><input type="checkbox" id="semanticPlan"> Use local MiniLM routing and the curated filing index in provider mode</label><div class="flex wrap"><button id="saveDesk" disabled>Save current brief</button><button id="listDesk">My briefs</button><button id="exitDesk">Sign out</button></div><div id="deskHistory" class="stack"></div></details>':'')+'</article>'
 function clearResult(){
  serial++;active=null
  if($('#exportDesk'))$('#exportDesk').disabled=true
  if($('#saveDesk'))$('#saveDesk').disabled=true
  if($('#deskAnswer'))$('#deskAnswer').replaceChildren()
 }
 document.addEventListener('input',e=>{
  if(['researchQuestion','researchCutoff','semanticPlan','filingQuery','asOf'].includes(e.target.id))clearResult()
  if(e.target.id==='archiveKey'){$('#deskHistory').replaceChildren();if($('#semanticPlan').checked)clearResult()}
 })
 document.addEventListener('click',async e=>{
  const b=e.target.closest('button')
  if(!b||!b.closest('#researchConsole'))return
  const target=$('#deskAnswer'),archive=$('#deskHistory')
  if(b.dataset.topic){clearResult();$('#researchQuestion').value=b.dataset.topic;return}
  try{
   if(b.id==='runDesk'){
    clearResult();const id=serial
    target.textContent='Running checks…'
    const r=await research($('#researchQuestion').value.trim(),$('#researchCutoff').value,!!$('#semanticPlan')?.checked)
    if(id!==serial||!target.isConnected)return
    active=r
    target.innerHTML='<div class="small">'+esc(r.source)+' · '+esc(r.symbol)+' · close '+esc(r.overview.date||'unavailable')+'</div>'+r.findings.map(x=>'<p>'+esc(x)+'</p>').join('')+
    (r.fundamentals?.actions?.rows?.length?'<details><summary>Reported corporate actions</summary>'+table(['Date','Dividend per share','Split ratio','Adjusted close'],r.fundamentals.actions.rows.map(a=>[esc(a.date),a.dividend?num(a.dividend,3):'—',a.split?num(a.split,4):'—',num(a.providerAdjustedClose,2)]))+'</details>':'')+
    (r.filings||[]).map(x=>'<blockquote class="filingQuote"><b>'+esc(x.source)+' · page '+x.page+'</b><p>'+esc(x.quote)+'</p><small>'+esc(x.filed)+' · '+esc(x.version.slice(0,12))+'</small></blockquote>').join('')+
    r.warnings.map(x=>'<p class="small">'+esc(x)+'</p>').join('')+
    '<details><summary>Execution trace · '+num(r.elapsedMs,1)+' ms</summary>'+r.trace.map(x=>'<p>'+esc(names[x.step]||x.step)+' · '+esc(x.status)+' '+esc(x.reason||'')+'</p>').join('')+'</details>'
    $('#exportDesk').disabled=false;if($('#saveDesk'))$('#saveDesk').disabled=false
    return
   }
   if(b.id==='exportDesk'&&active){save('brief.json',JSON.stringify(active,null,2),'application/json');return}
   if(!archive)return
   if(b.id==='exitDesk'){$('#archiveKey').value='';archive.replaceChildren();clearResult();return}
   if(b.id==='saveDesk'&&active)await api('save',{report:active})
   if(b.dataset.read){const a=await api('read',{id:+b.dataset.read});save('saved-brief.json',JSON.stringify(a.report,null,2),'application/json');return}
   if(b.dataset.remove){if(!confirm('Remove this saved brief?'))return;await api('delete',{id:+b.dataset.remove})}
   const a=await api('list')
   archive.innerHTML='<p>'+esc(a.account)+' · '+esc(a.plan)+' · '+a.rows.length+' saved</p>'+a.rows.map(x=>'<div class="flex wrap"><span>'+esc(x.saved)+' UTC</span><button data-read="'+x.id+'">Download</button><button data-remove="'+x.id+'">Remove</button></div>').join('')
  }catch(err){(b.id==='runDesk'?target:archive||target).textContent=err.message}
 })
 window.marketComparison=function(bars){
  if(bars.length<2)return ''
  const ref=indices[0],m=new Map(asset(ref).bars.filter(x=>x.c>0).map(x=>[x.d,x.c]))
  const shared=bars.filter(x=>m.has(x.d)&&x.c>0)
  if(shared.length<2)return '<p class="small">Benchmark comparison needs two shared dates with '+esc(code(ref))+'.</p>'
  const a=shared[0],b=shared.at(-1),portfolio=100*(b.c/a.c-1),benchmark=100*(m.get(b.d)/m.get(a.d)-1)
  return '<h3>Benchmark · '+esc(code(ref))+'</h3><div class="three">'+stat('Portfolio',percent(portfolio))+stat('Benchmark',percent(benchmark))+stat('Difference · pp',num(portfolio-benchmark,2))+'</div><p class="small">'+shared.length+' matched closes · '+esc(a.d)+' to '+esc(b.d)+' · price returns, excluding dividends.</p>'
 }
})()

