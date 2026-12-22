/* Browser-local preferences only; never write forecasts or grading records. */
(function(root){
  'use strict';
  const prefix='fd-fan-v1:';
  const read=(key,fallback)=>{try{return JSON.parse(root.localStorage.getItem(prefix+key))??fallback;}catch{return fallback;}};
  const write=(key,value)=>{try{root.localStorage.setItem(prefix+key,JSON.stringify(value));return true;}catch{return false;}};
  const clean=x=>typeof x==='string'?x.trim().slice(0,100):'';
  const favorites=sport=> {
    const value=read(sport+':favorites',[]);
    return Array.isArray(value)?[...new Set(value.map(clean).filter(Boolean))].slice(0,100):[];
  };
  function mount(host,sport,onChange){
    if(!host)return null;
    let saved=favorites(sport),only=read(sport+':only',false)===true&&saved.length>0;
    const doc=host.ownerDocument||document;
    const el=(tag,txt)=>{const e=doc.createElement(tag);if(txt!==undefined)e.textContent=txt;return e;};
    const panel=el('details'),summary=el('summary','Favorite teams'),body=el('div');
    panel.className='fd-favorites-panel';body.className='fd-favorites-controls';
    const label=el('label','Choose a team'),select=el('select'),toggle=el('button','Add favorite'),filter=el('button'),message=el('small');
    select.setAttribute('aria-label','Choose a favorite team');
    toggle.type=filter.type='button';filter.setAttribute('aria-pressed',String(only));
    message.setAttribute('role','status');label.append(select);body.append(label,toggle,filter,message);panel.append(summary,body);host.append(panel);
    let teams=[];
    function sync(){
      const current=select.value;
      const names=[...new Set([...teams,...saved])].sort((a,b)=>a.localeCompare(b));
      const options=names.map(name=>{const opt=el('option',name);opt.value=name;return opt;});
      const placeholder=el('option','Choose a team');placeholder.value='';
      select.replaceChildren(placeholder,...options);
      select.value=names.includes(current)?current:'';
      toggle.disabled=!select.value;
      toggle.textContent=saved.includes(select.value)?'Remove favorite':'Add favorite';
      filter.disabled=!saved.length;filter.textContent=only?'Show all teams':'Show favorites only';
      filter.setAttribute('aria-pressed',String(only));
      summary.textContent='Favorite teams ('+saved.length+')'+(only?' · Filtered':'');
      message.textContent=saved.length?saved.join(', '):'Save teams to find their games faster.';
    }
    function update(){
      const storedList=write(sport+':favorites',saved),storedOnly=write(sport+':only',only);
      sync();if(!storedList||!storedOnly)message.textContent+=' · Changes last until you leave this page.';
      onChange();
    }
    select.addEventListener('change',()=>{toggle.disabled=!select.value;toggle.textContent=saved.includes(select.value)?'Remove favorite':'Add favorite';});
    toggle.addEventListener('click',()=>{const name=clean(select.value);if(!name)return;
      if(saved.includes(name))saved=saved.filter(x=>x!==name);else if(saved.length<100)saved.push(name);
      if(!saved.length)only=false;update();});
    filter.addEventListener('click',()=>{only=!only&&saved.length>0;update();});
    sync();
    return {setTeams(list){const next=[...new Set(list.map(clean).filter(Boolean))].sort();if(JSON.stringify(next)!==JSON.stringify(teams)){teams=next;sync();}}, 
      matches(away,home){return !only||saved.includes(away)||saved.includes(home);},
      isFiltered(){return only;},clearFilter(){only=false;write(sport+':only',false);sync();}};
  }
  root.fdFanPreferences={read,write,favorites,mount};
  if(typeof module==='object'&&module.exports)module.exports=root.fdFanPreferences;
})(typeof globalThis==='undefined'?this:globalThis);
