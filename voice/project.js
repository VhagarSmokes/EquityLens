const profile={name:'EquityLens',accent:'#bea4ff',bottom:79,
 intro:'Ask about the selected company’s ratios, valuation scenarios, risk or evidence quality.',
 scope:'Only the synthetic workspace can share computed figures with Vapi. Provider results, holdings, notes and filings stay on screen. No trades or personalised recommendations.',
 examples:['Company overview','Operating margin','Valuation scenarios','Maximum drawdown','Evidence checks','Portfolio concentration'],
 usage:'Use only the currently selected company. Ask the user to switch companies on screen first. Never recommend a trade.',
 topics:{overview:'Selected company and quote',margin:'Profitability and growth',valuation:'Five-year FCFF scenarios',risk:'Historical price volatility and maximum drawdown',checks:'Source and balance sheet checks',portfolio:'Concentration summary shown privately'},fields:{}}
function parse(q){
 return {topic:/buy|sell|order|recommend|price target/.test(q)?'':/concentration|portfolio|holding/.test(q)?'portfolio':/drawdown|risk|volatil/.test(q)?'risk':/valuat|dcf|cash flow|bull|bear/.test(q)?'valuation':/margin|profit|growth|ratio/.test(q)?'margin':/source|evidence|reconcil|fresh/.test(q)?'checks':/overview|company|quote|price|close/.test(q)?'overview':''}
}
function execute({topic}){
 const x=snapshot(),a=asset(),f=fiscalNow(),prefix=(demo?'Simulated ':'')+code(symbol)+'. '
 const wrap=(text,where,share=demo)=>({text:prefix+text,share,source:x.source+' · '+(x.date||'No close date'),open:()=>{if(where==='portfolio'||where==='research')go(where);else{tab=where;go('terminal')}}})
 if(topic==='portfolio'){
  const total=portfolioTotals()
  if(!total.market)throw Error('Add a priced position to the portfolio first.')
  const largest=Math.max(...total.covered.map(r=>r.value))
  return {text:'Largest quoted holding is '+(largest*100/total.market).toFixed(1)+' percent of priced holdings. '+total.covered.length+' positions have quotes.',share:false,source:'Private portfolio · quoted subset',open:()=>go('portfolio')}
 }
 const reason=FinanceEngine.eligible(a,demo)
 if(topic==='checks')return wrap('Fiscal period '+(f.date||'unavailable')+'. Reconciliation '+(f.reconciled===true?'passed':f.reconciled===false?'failed':'incomplete')+'. '+(reason||'Check the assumptions before interpreting the result.'),'research')
 if(!demo&&(a.stale||a.blocked||a.currency!=='INR'))throw Error('A current, verified INR snapshot is required.')
 if(topic==='overview'){
  if(!Number.isFinite(x.closeINR))throw Error('No dated price is available.')
  return wrap('Close on '+x.date+' was '+x.closeINR.toFixed(2)+' rupees. Sector '+x.sector+'.','Overview')
 }
 if(topic==='risk'){
  if(![x.annualVolatilityPct,x.maxDrawdownPct].every(Number.isFinite))throw Error('Insufficient price history.')
  return wrap('Historical annualized volatility '+x.annualVolatilityPct.toFixed(2)+' percent, maximum drawdown '+x.maxDrawdownPct.toFixed(2)+' percent over '+a.bars.length+' closes.','Risk')
 }
 if(topic==='margin'){
  const ratios=Object.fromEntries(f.ratios)
  const detail=['Operating margin','Net margin','Revenue YoY'].filter(k=>Number.isFinite(ratios[k])).map(k=>k+' '+ratios[k].toFixed(2)+' percent')
  if(!detail.length)throw Error('No annual data is available.')
  return wrap('Fiscal year ending '+f.date+'. '+detail.join('. ')+'.','Financials')
 }
 if(reason)return wrap(reason,'Financials')
 const result=window.researchPack().valuation
 if(!result||result.some(c=>!Number.isFinite(c.price)))throw Error('The cash flow scenarios need complete, valid assumptions.')
 return wrap('Illustrative cash flow values per share. '+result.map(c=>c.name+' '+c.price.toFixed(2)+' rupees').join(', ')+'. These are conditional estimates.','Valuation')
}
module.exports={profile,parse,execute}
