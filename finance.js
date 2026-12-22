/* Fiscal dates are annual period ends. All statement amounts are in INR, before display scaling. */
const FinanceEngine = (() => {
  const valid=Number.isFinite;
  const div=(n,d,scale=1)=>valid(n)&&valid(d)&&d>0&&valid(n/d*scale)?n/d*scale:null;
  const sum=(...a)=>a.every(valid)?a.reduce((x,y)=>x+y,0):null;
  const diff=(x,y)=>[x,y].every(valid)?x-y:null;
  const growth=(x,y)=>valid(x)&&valid(y)&&y>0?100*(x/y-1):null;
  function annual(book={},marketCap) {
    const periods=Object.keys(book).filter(k=>/^\d{4}-\d{2}-\d{2}$/.test(k)&&valid(Date.parse(k))).sort();
    const date=periods.at(-1), prior=periods.at(-2), first=periods[0];
    const consecutive=(a,b)=>Math.abs((Date.parse(a)-Date.parse(b))/86400000-365.25)<14;
    const r=book[date]||{},p=consecutive(date,prior)?book[prior]:{};
    const mean=(k)=>[r[k],p[k]].every(valid)?(r[k]+p[k])/2:null;
    const years=(Date.parse(date)-Date.parse(first))/31557600000;
    const ev=diff(sum(marketCap,r.debt),r.cash);
    const quick=sum(r.cash,r.receivables,r.investments);
    const ratios=[
      ['Gross margin',div(r.gp,r.rev,100),'%'],['Operating margin',div(r.ebit,r.rev,100),'%'],
      ['Net margin',div(r.ni,r.rev,100),'%'],['ROE',div(r.ni,mean('equity'),100),'%'],
      ['ROA',div(r.ni,mean('assets'),100),'%'],['ROCE',div(r.ebit,diff(r.assets,r.cl),100),'%'],
      ['Current ratio',div(r.ca,r.cl),'×'],['Quick ratio',div(quick,r.cl),'×'],['Cash ratio',div(r.cash,r.cl),'×'],
      ['Debt / equity',div(r.debt,r.equity),'×'],['Interest cover',div(r.ebit,r.interest),'×'],
      ['Debt / assets',div(r.debt,r.assets,100),'%'],['Revenue YoY',growth(r.rev,p.rev),'%'],
      ['Profit YoY',growth(r.ni,p.ni),'%'],['EPS YoY',growth(r.eps,p.eps),'%'],
      ['Revenue CAGR',years>.95&&book[first]?.rev>0&&r.rev>0?100*((r.rev/book[first].rev)**(1/years)-1):null,'%'],
      ['P/E · FY',div(marketCap,r.ni),'×'],['P/B · FY',div(marketCap,r.equity),'×'],
      ['EV / EBITDA',div(ev,sum(r.ebit,r.dep)),'×'],['EV / sales',div(ev,r.rev),'×']
    ];
    const imbalance=diff(r.assets,sum(r.liab,r.equity));
    return {date,ratios,imbalance,reconciled:valid(imbalance)?Math.abs(imbalance)<=Math.max(1,Math.abs(r.assets)*.005):null};
  }
  const defaults={growth:8,margin:15,tax:25,dep:3,capex:5,nwc:8,wacc:12,terminal:3};
  function project(r,assumptions){
    const a={...assumptions};
    if(!Object.keys(defaults).every(k=>valid(a[k]))||![r.rev,r.cash,r.debt,r.shares].every(valid)||
      r.rev<=0||r.shares<=0||r.debt<0||r.cash<0||a.growth<=-100||a.wacc<=0||a.terminal>=a.wacc||
      a.terminal<=-100||a.tax<0||a.tax>100||a.dep<0||a.capex<0||Math.abs(a.margin)>100)return null;
    const years=[];let revenue=r.rev,pv=0;
    for(let year=1;year<=5;year++){
      const prev=revenue;
      revenue*=1+a.growth/100;
      const ebit=revenue*a.margin/100, tax=Math.max(0,ebit)*a.tax/100;
      const dep=revenue*a.dep/100,capex=revenue*a.capex/100,delta=(revenue-prev)*a.nwc/100;
      const fcff=ebit-tax+dep-capex-delta;
      const present=fcff/(1+a.wacc/100)**year;
      pv+=present;
      years.push({year,revenue,ebit,tax,dep,capex,delta,fcff,present});
    }
    if(!(years[4].fcff>0))return null;
    const terminal=years[4].fcff*(100+a.terminal)/(a.wacc-a.terminal);
    const terminalPV=terminal/(1+a.wacc/100)**5;
    const enterprise=pv+terminalPV,equity=enterprise+r.cash-r.debt;
    const price=equity/r.shares;
    return valid(price)?{years,terminal,terminalPV,enterprise,equity,price}:null;
  }
  function scenarios(r,a) {
    return [-1,0,1].map((i,j)=>{
      const inputs={...a,growth:a.growth+3*i,margin:a.margin+2*i,wacc:a.wacc-i};
      return {name:['Bear','Base','Bull'][j],inputs,result:project(r,inputs)};
    });
  }
  function eligible(asset,demo=false,now=Date.now()){
    if(/bank|financial|finance|insurance|lender|credit services/i.test([asset.name,asset.sector,asset.industry].join(' ')))
      return 'This operating model excludes banks, insurers and financial firms.';
    const fiscal=annual(asset.book);
    if(!demo){
      if(asset.stale || asset.blocked || asset.foreignStatements || asset.currency!=='INR'||asset.financialCurrency!=='INR')
        return 'Valuation paused. Confirm the price and reporting currency in a fresh INR snapshot.';
      const days=day=>(now-Date.parse(day))/86400000;
      const age=days(asset.bars?.at(-1)?.d), report=days(fiscal.date);
      if(!(age>=0&&age<=7&&report>=0&&report<=550))return 'Valuation paused. A dated close within seven days and a fiscal period within 550 days are required.';
    }
    if(fiscal.reconciled===false)return 'Valuation paused. Total assets do not reconcile to liabilities and equity within 0.5%.';
    return '';
  }
  return {annual,project,defaults,scenarios,eligible};
})();
if(typeof module==='object' && module.exports)module.exports=FinanceEngine;
