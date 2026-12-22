/* Research views use the same data snapshot as the price chart. User input stays in browser memory. */
const driverState=new Map();
const fiscalNow=()=>FinanceEngine.annual(asset().book,asset().info.marketCap);
function sourceStrip(){
  const a=asset(), date=fiscalNow().date;
  const label=demo?'Synthetic workspace':a.stale?'Refresh failed':a.blocked?'Currency unverified':'Yahoo Finance';
  return '<section class="lens-source" aria-label="Data source"><span class="lens-label '+(demo||a.stale||a.blocked?'caution':'')+'">'+esc(label)+'</span>'+
    '<span>Close <strong>'+esc(datestr(last()?.d))+'</strong></span><span>Latest FY <strong>'+(date?esc(datestr(date)):'Unavailable')+'</strong></span>'+
    '<span class="lens-right">'+(demo?'Illustrative prices and statements':a.fetchedAt?'Retrieved '+esc(new Date(a.fetchedAt).toLocaleString('en-IN')):'Check provider coverage')+'</span>'+
    btn('source',demo?'Data sources':'Review feed','link sm')+'</section>';
}
function ratioView(){
  const f=fiscalNow();
  if(!f.date)return '';
  return '<article class="card stack"><div class="between wrap"><h2>Annual ratios</h2><span class="tag">FY ending '+esc(f.date)+'</span></div>'+
    '<div class="lens-grid">'+f.ratios.map(([label,x,u])=>stat(label,finite(x)?num(x,2)+u:'—')).join('')+'</div>'+
    '<details class="lens-note"><summary>Method and reconciliation</summary><p>ROE and ROA use two consecutive year-end balances. Market multiples use the latest available market cap and the stated annual period. CAGR spans the first and last available fiscal dates. Quick assets include cash, short-term investments and receivables. Missing components are never filled with zero.</p><p>Balance check · '+
    (f.reconciled===null?'Incomplete fields':f.reconciled?'Within 0.5% of total assets':'Review the balance sheet')+'</p></details></article>';
}
const driverLabels={growth:['Revenue growth',-30,60],margin:['EBIT margin',-30,80],tax:['Tax rate',0,60],dep:['D&A / sales',0,40],capex:['Capex / sales',0,60],nwc:['Working capital / sales',-30,60],wacc:['WACC',1,40],terminal:['Terminal growth',-10,15]};
function valuation(){
  const gate=FinanceEngine.eligible(asset(),demo);
  if(gate)return '<article class="card stack"><h2>Valuation unavailable</h2><p>'+esc(gate)+'</p>'+link('tab:Financials','Inspect financials')+'</article>';
  const f=fiscalNow(),r=asset().book[f.date]||{};
  const a=driverState.get((demo?'demo':'feed')+symbol)||{...FinanceEngine.defaults,margin:r.rev>0&&finite(r.ebit)?clamp(round(100*r.ebit/r.rev),-30,80):15};
  return '<article class="card stack"><div class="between wrap"><h2>Cash flow to the firm</h2>'+btn('resetDriver','Reset assumptions','link')+'</div>'+
    '<p class="small">Annual inputs · '+esc(f.date||'Unavailable')+' · INR. Change any percentage to recalculate all three scenarios.</p>'+
    '<div class="lens-grid lens-inputs">'+Object.entries(driverLabels).map(([k,[name,min,max]])=>'<label class="field">'+name+' (%)<input data-driver="'+k+'" type="number" step="any" min="'+min+'" max="'+max+'" value="'+a[k]+'" required></label>').join('')+'</div>'+
    '<div id="waterfall" class="stack" aria-live="polite"></div></article>'+simpleValue();
}
function calculateDrivers(){
  const box=$('#waterfall');
  if(!box)return;
  const fields=Array.from(document.querySelectorAll('[data-driver]'));
  if(!fields.every(e=>e.checkValidity()&&finite(e.valueAsNumber))){
    box.textContent='Complete all percentage inputs within the indicated limits.';return;
  }
  const a=Object.fromEntries(fields.map(e=>[e.dataset.driver,e.valueAsNumber]));
  driverState.set((demo?'demo':'feed')+symbol,a);
  const f=fiscalNow(),r=asset().book[f.date]||{};
  const sims=FinanceEngine.scenarios(r,a);
  const m=sims[1].result;
  if(!m){
    box.textContent=a.wacc<=a.terminal?'WACC must exceed terminal growth.':'Needs annual revenue, cash, debt, positive shares and positive final-year free cash flow.';return;
  }
  box.innerHTML='<div class="lens-cases">'+sims.map(({name,result,inputs},j)=>'<div class="'+(j===1?'main-case':'')+'"><small>'+name+' · per share</small><strong>'+rs(result?.price)+'</strong><small>'+num(inputs.growth,1)+'% growth · '+num(inputs.wacc,1)+'% WACC</small></div>').join('')+'</div>'+
    '<div class="three">'+stat('Enterprise value',cr(m.enterprise))+stat('Equity value',cr(m.equity))+stat('Terminal PV / EV',percent(m.enterprise>0?100*m.terminalPV/m.enterprise:null))+'</div>'+
    '<details class="lens-note"><summary>Five-year calculation and assumptions</summary><p>Amounts in ₹ crore. FCFF equals operating income after tax plus depreciation less capex and the increase in working capital. No tax credit is assumed for losses. The terminal value uses year 5 cash flow grown by the terminal rate. Equity adds cash and subtracts debt. Share count uses reported ordinary shares.</p>'+
    table(['Year','Revenue','EBIT','Tax','D&A','Capex','Δ NWC','FCFF','PV'],m.years.map(y=>[y.year,...Object.values(y).slice(1).map(v=>num(v/1e7,1))]))+
    '<p>Bear and bull cases adjust annual growth by ±3 points, margin by ±2 and WACC by ∓1. The initial margin uses reported EBIT when available. Other inputs are illustrative. These scenarios do not assess suitability.</p></details>'+
    '<div class="between wrap"><h3>FCFF sensitivity · ₹ per share</h3>'+btn('exportDriver','Export model','sm')+'</div>'+
    table(['WACC / g',...[-1,0,1].map(j=>percent(a.terminal+j,1))],[-1,0,1].map(i=>[percent(a.wacc+i,1),...[-1,0,1].map(j=>rs(FinanceEngine.project(r,{...a,wacc:a.wacc+i,terminal:a.terminal+j})?.price))]));
}
function researchChecks(){
  const a=asset(),f=fiscalNow(),gate=FinanceEngine.eligible(a,demo),book=a.book[f.date]||{};
  const flags=[['Reporting currency',demo?'INR · simulated':a.financialCurrency||'Unavailable'],['Fiscal period',f.date||'Unavailable'],['Balance check',f.reconciled===null?'Incomplete':f.reconciled?'Within tolerance':'Review required'],['Ratios present',f.ratios.filter(r=>finite(r[1])).length+' / '+f.ratios.length],['Daily closes',String(a.bars.length)]];
  return '<article class="card stack alignstart"><div class="between"><h2>Evidence checks</h2><span class="tag">Local rules</span></div>'+
    flags.map(([k,v])=>'<div class="between"><span>'+esc(k)+'</span><strong>'+esc(v)+'</strong></div>').join('')+
    '<p class="small">'+esc(gate||'Review the assumptions and source periods before interpreting a model.')+'</p>'+
    btn('inspectFiscal','Inspect annual ratios','soft')+'<p class="small">This brief combines the current snapshot and your notes. Generative analysis is disabled.</p></article>';
}
document.addEventListener('input',e=>{if(e.target.matches('[data-driver]'))calculateDrivers()});
document.addEventListener('click',e=>{
  const id=e.target.closest('[data-a]')?.dataset.a;
  if(id==='resetDriver'){driverState.delete((demo?'demo':'feed')+symbol);render()}
  if(id==='inspectFiscal'){page='terminal';tab='Financials';statement='Income';render();scrollTo(0,0)}
  if(id==='exportDriver'){
    const f=fiscalNow(),r=asset().book[f.date],a=driverState.get((demo?'demo':'feed')+symbol);
    if(!r||!a||FinanceEngine.eligible(asset(),demo))return;
    const m=FinanceEngine.project(r,a); if(!m)return;
    csv(code(symbol)+'-fcff',[['Symbol',symbol],['Source',demo?'Synthetic':'Yahoo Finance'],['Period',f.date],['Unit','INR'],['Base revenue',r.rev],['Cash',r.cash],['Debt',r.debt],['Shares',r.shares],...Object.entries(a).map(([k,v])=>[driverLabels[k][0]+' (%)',v]),Object.keys(m.years[0]),...m.years.map(y=>Object.values(y)),['Terminal PV',m.terminalPV],['Enterprise',m.enterprise],['Equity',m.equity],['Price per share',m.price]]);
  }
});
